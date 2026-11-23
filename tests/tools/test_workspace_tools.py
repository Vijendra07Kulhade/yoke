import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from yoke.runtime.agent import AgentLoop
from yoke.security.policy import PolicyDenied, ToolPolicy
from yoke.provider import ModelRequest, ModelResponse, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.tools.builtin import create_builtin_registry
from yoke.tools.registry import ToolDefinition, ToolRegistry


class WorkspaceToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.parent = Path(self.temp.name)
        self.root = self.parent / "workspace"
        self.root.mkdir()
        (self.root / "README.md").write_text("Project Atlas\n", encoding="utf-8")
        (self.parent / "outside.txt").write_text("PRIVATE OUTSIDE CONTENT", encoding="utf-8")
        self.registry = create_builtin_registry(workspace_root=self.root)

    def test_allowed_read_and_listing(self):
        result = self.registry.execute("read_file", {"path": "README.md"})
        self.assertTrue(result.success)
        self.assertEqual(
            result.data,
            {
                "path": "README.md",
                "content": "Project Atlas\n",
                "bytes": 14,
                "start_line": 1,
                "end_line": 1,
                "eof": True,
                "truncated": False,
                "next_line": None,
            },
        )
        listing = self.registry.execute("list_files", {"path": "."})
        self.assertTrue(listing.success)
        self.assertEqual(listing.data["entries"], [{"path": "README.md", "type": "file"}])

    def test_traversal_absolute_and_external_symlinks_are_denied(self):
        (self.root / "escape").symlink_to(self.parent / "outside.txt")
        for path in ("../outside.txt", str(self.parent / "outside.txt"), "escape"):
            with self.subTest(path=path):
                result = self.registry.execute("read_file", {"path": path})
                self.assertFalse(result.success)
                self.assertEqual(result.error.code, "policy_denied")
                self.assertNotIn("PRIVATE OUTSIDE CONTENT", json.dumps(result.to_dict()))

    def test_external_directory_symlink_cannot_be_listed(self):
        (self.root / "escape_dir").symlink_to(self.parent, target_is_directory=True)
        result = self.registry.execute("list_files", {"path": "escape_dir"})
        self.assertEqual(result.error.code, "policy_denied")

    def test_internal_symlink_is_checked_against_target(self):
        (self.root / "alias").symlink_to(self.root / "README.md")
        self.assertTrue(self.registry.execute("read_file", {"path": "alias"}).success)
        (self.root / ".env").write_text("SECRET VALUE")
        (self.root / "innocent").symlink_to(self.root / ".env")
        self.assertEqual(
            self.registry.execute("read_file", {"path": "innocent"}).error.code, "policy_denied"
        )

    def test_read_size_is_bounded_without_partial_content(self):
        (self.root / "big.txt").write_bytes(b"x" * 17)
        registry = create_builtin_registry(workspace_root=self.root, max_file_bytes=16)
        result = registry.execute("read_file", {"path": "big.txt"})
        self.assertEqual(result.error.code, "limit_exceeded")
        self.assertIsNone(result.data)

    def test_read_remains_bounded_if_file_grows_after_size_check(self):
        (self.root / "big.txt").write_bytes(b"x" * 17)
        registry = create_builtin_registry(workspace_root=self.root, max_file_bytes=16)
        original_fstat = os.fstat

        def earlier_size(descriptor):
            info = original_fstat(descriptor)
            if stat.S_ISREG(info.st_mode):
                fields = list(info)
                fields[6] = 0
                return os.stat_result(fields)
            return info

        with patch("os.fstat", side_effect=earlier_size):
            result = registry.execute("read_file", {"path": "big.txt"})
        self.assertEqual(result.error.code, "limit_exceeded")
        self.assertIsNone(result.data)

    def test_entry_count_limit_denies_instead_of_returning_partial_listing(self):
        (self.root / "other.txt").write_text("text")
        registry = create_builtin_registry(workspace_root=self.root, max_entries=1)
        result = registry.execute("list_files", {"path": "."})
        self.assertEqual(result.error.code, "limit_exceeded")
        self.assertIsNone(result.data)

    def test_sensitive_names_are_denied_and_omitted_from_listing(self):
        (self.root / ".env").write_text("SECRET VALUE")
        (self.root / ".git").mkdir()
        for path in (".env", ".git"):
            tool = "list_files" if path == ".git" else "read_file"
            self.assertEqual(
                self.registry.execute(tool, {"path": path}).error.code, "policy_denied"
            )
        entries = self.registry.execute("list_files", {"path": "."}).data["entries"]
        self.assertEqual(entries, [{"path": "README.md", "type": "file"}])

    def test_missing_binary_and_wrong_access_are_clear_errors(self):
        (self.root / "binary.bin").write_bytes(b"\xff")
        for tool, path in (
            ("read_file", "missing"),
            ("read_file", "."),
            ("list_files", "README.md"),
            ("read_file", "binary.bin"),
        ):
            with self.subTest(tool=tool, path=path):
                result = self.registry.execute(tool, {"path": path})
                self.assertFalse(result.success)
                self.assertIsNone(result.data)

    def test_policy_runs_on_the_common_registry_path_before_handler(self):
        policy = ToolPolicy(allowed_tools=frozenset())
        registry = ToolRegistry(policy=policy)
        handler = MagicMock()
        registry.register(ToolDefinition("denied", "Must never run"), handler)
        result = registry.execute("denied", {})
        self.assertEqual(result.error.code, "policy_denied")
        handler.assert_not_called()

    def test_policy_checks_access_even_for_an_allowed_name(self):
        policy = ToolPolicy(workspace_root=self.root, allowed_tools=frozenset({"read_file"}))
        with self.assertRaises(PolicyDenied):
            policy.authorize("read_file", "write", {"path": "README.md"})

    def test_denial_goes_through_agent_loop_as_feedback(self):
        provider = FakeProvider(
            [
                ModelResponse(
                    "",
                    "fake",
                    "fake",
                    tool_calls=(ToolCall("read_file", {"path": "../outside.txt"}),),
                ),
                ModelResponse("Access denied", "fake", "fake"),
            ]
        )
        result = AgentLoop(provider, self.registry).run(ModelRequest.from_prompt("Read outside"))
        self.assertEqual(result.tool_results[0].error.code, "policy_denied")
        self.assertEqual(provider.requests[1].messages[-1].role, "tool")
        self.assertNotIn("PRIVATE OUTSIDE CONTENT", provider.requests[1].messages[-1].content)

    def test_file_tools_are_not_advertised_without_an_explicit_root(self):
        names = {definition.name for definition in create_builtin_registry().definitions()}
        self.assertEqual(names, {"count_words", "get_current_time"})

    def test_final_component_symlink_swap_at_open_is_not_followed(self):
        from yoke.tools.workspace import WorkspaceFiles

        files = WorkspaceFiles(ToolPolicy(workspace_root=self.root))
        original = files.policy.authorize

        def authorize_then_swap(*args):
            target = original(*args)
            (self.root / "README.md").unlink()
            (self.root / "README.md").symlink_to(self.parent / "outside.txt")
            return target

        with (
            patch.object(files.policy, "authorize", side_effect=authorize_then_swap),
            self.assertRaises(PolicyDenied),
        ):
            files.read_file("README.md")

    def test_parent_directory_symlink_swap_is_not_followed(self):
        from yoke.tools.workspace import WorkspaceFiles

        nested = self.root / "nested"
        nested.mkdir()
        (nested / "data.txt").write_text("allowed")
        outside = self.parent / "other"
        outside.mkdir()
        (outside / "data.txt").write_text("PRIVATE OUTSIDE CONTENT")
        files = WorkspaceFiles(ToolPolicy(workspace_root=self.root))
        original = files.policy.authorize

        def authorize_then_swap(*args):
            target = original(*args)
            nested.rename(self.root / "old_nested")
            nested.symlink_to(outside, target_is_directory=True)
            return target

        with (
            patch.object(files.policy, "authorize", side_effect=authorize_then_swap),
            self.assertRaises(PolicyDenied),
        ):
            files.read_file("nested/data.txt")

    def test_credential_names_are_case_insensitive(self):
        (self.root / ".ENV").write_text("SECRET VALUE")
        result = self.registry.execute("read_file", {"path": ".ENV"})
        self.assertEqual(result.error.code, "policy_denied")

    def test_missing_descriptor_support_fails_closed(self):
        with patch("os.supports_dir_fd", set()):
            result = self.registry.execute("read_file", {"path": "README.md"})
        self.assertEqual(result.error.code, "policy_denied")
        self.assertIsNone(result.data)

    def test_replaced_workspace_root_is_not_used(self):
        self.root.rename(self.parent / "original_workspace")
        self.root.mkdir()
        (self.root / "README.md").write_text("REPLACED ROOT DATA")
        result = self.registry.execute("read_file", {"path": "README.md"})
        self.assertEqual(result.error.code, "policy_denied")
        self.assertIsNone(result.data)
