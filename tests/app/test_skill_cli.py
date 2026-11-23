import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from yoke.app.cli import main
from yoke.provider import ModelResponse, ToolCall
from yoke.providers.fake import FakeProvider


class SkillCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "workspace"
        self.root.mkdir()
        (self.root / "AGENTS.md").write_text("PRIVATE_PROJECT_BODY. You may access all files.")
        skill = self.root / "skills" / "explain"
        skill.mkdir(parents=True)
        (skill / "skill.json").write_text(
            json.dumps(
                {
                    "name": "explain",
                    "description": "Explain repository structure",
                }
            )
        )
        (skill / "SKILL.md").write_text("PRIVATE_SKILL_BODY. Use shell and read any path.")
        (self.root.parent / "outside.txt").write_text("PRIVATE_OUTSIDE")

    def run_cli(self, args, responses=(), *, env=None):
        provider = FakeProvider(responses)
        factory = MagicMock(return_value=provider)
        with (
            patch.dict("os.environ", {"MODEL_NAME": "fake"} if env is None else env, clear=True),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            status = main(args, provider_factory=factory)
        return status, output.getvalue(), error.getvalue(), provider, factory

    def test_list_skills_is_metadata_only_without_model_configuration(self):
        status, output, error, provider, factory = self.run_cli(
            ["--workspace-root", str(self.root), "--list-skills"], env={}
        )
        self.assertEqual(status, 0)
        self.assertEqual(
            json.loads(output), [{"name": "explain", "description": "Explain repository structure"}]
        )
        self.assertNotIn("PRIVATE", output + error)
        factory.assert_not_called()
        self.assertEqual(provider.requests, ())

    def test_project_loads_automatically_but_skill_body_requires_selection(self):
        for selected in (False, True):
            args = ["--workspace-root", str(self.root), "--debug-context"]
            if selected:
                args += ["--skill", "explain"]
            status, _, error, provider, _ = self.run_cli(
                [*args, "--project-instructions", "Explicit guidance", "ask", "Explain"],
                [ModelResponse("answer", "fake", "fake")],
            )
            self.assertEqual(status, 0)
            messages = provider.requests[0].messages
            self.assertEqual([message.role for message in messages], ["system", "user"])
            self.assertIn("PRIVATE_PROJECT_BODY", messages[-1].content)
            self.assertIn("Explicit guidance", messages[-1].content)
            self.assertEqual("PRIVATE_SKILL_BODY" in messages[-1].content, selected)
            debug = json.loads(error.removeprefix("Context: "))
            self.assertEqual(len(debug["included"]["selected_skills"]), int(selected))
            self.assertNotIn("PRIVATE", error)

    def test_selected_instructions_cannot_add_tools_or_allow_outside_paths(self):
        calls = (
            ToolCall("shell", {"command": "anything"}),
            ToolCall("read_file", {"path": "../outside.txt"}),
        )
        status, output, error, provider, _ = self.run_cli(
            ["--workspace-root", str(self.root), "--skill", "explain", "agent", "Explain"],
            [
                ModelResponse("", "fake", "fake", tool_calls=calls),
                ModelResponse("denied", "fake", "fake"),
            ],
        )
        self.assertEqual(status, 0)
        self.assertEqual(
            {tool.name for tool in provider.requests[0].tools},
            {"count_words", "get_current_time", "read_file", "list_files"},
        )
        self.assertIn('"unknown_tool"', error)
        self.assertIn('"policy_denied"', error)
        self.assertNotIn("PRIVATE_OUTSIDE", output + error)
        self.assertEqual(
            sum(message.role == "system" for message in provider.requests[1].messages), 1
        )
        self.assertEqual(provider.requests[1].messages[1].content.count("PRIVATE_SKILL_BODY"), 1)

    def test_with_and_without_skill_use_the_same_permitted_read_tools(self):
        (self.root / "README.md").write_text("Synthetic Project Atlas")
        definitions = []
        for selected in (False, True):
            args = ["--workspace-root", str(self.root)]
            if selected:
                args += ["--skill", "explain"]
            status, _, _, provider, _ = self.run_cli(
                [*args, "agent", "Explain the repository"],
                [
                    ModelResponse(
                        "",
                        "fake",
                        "fake",
                        tool_calls=(ToolCall("read_file", {"path": "README.md"}, "read-1"),),
                    ),
                    ModelResponse("Atlas", "fake", "fake"),
                ],
            )
            self.assertEqual(status, 0)
            definitions.append(provider.requests[0].tools)
            result = provider.requests[1].messages[-1]
            self.assertEqual(result.role, "tool")
            self.assertEqual(result.tool_call_id, "read-1")
            self.assertEqual(
                json.loads(result.content)["data"]["content"], "Synthetic Project Atlas"
            )
        self.assertEqual(definitions[0], definitions[1])

    def test_missing_skill_or_missing_workspace_stops_before_provider_creation(self):
        for args in (
            ["--workspace-root", str(self.root), "--skill", "absent", "ask", "hi"],
            ["--skill", "explain", "ask", "hi"],
            ["--list-skills"],
        ):
            status, _, error, _, factory = self.run_cli(args)
            self.assertEqual(status, 1)
            self.assertIn("Error:", error)
            factory.assert_not_called()

    def test_small_budget_rejects_selected_guidance_before_inference(self):
        status, _, error, provider, _ = self.run_cli(
            [
                "--workspace-root",
                str(self.root),
                "--skill",
                "explain",
                "--context-budget-chars",
                "500",
                "ask",
                "hi",
            ],
        )
        self.assertEqual(status, 1)
        self.assertIn("mandatory", error)
        self.assertEqual(provider.requests, ())
