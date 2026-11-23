import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from yoke.app.cli import main as model_cli
from yoke.provider import ModelResponse, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.tools.cli import main as tool_cli


class WorkspaceCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "workspace"
        self.root.mkdir()
        (self.root / "README.md").write_text("Project Atlas")
        (self.root.parent / "outside.txt").write_text("PRIVATE OUTSIDE CONTENT")

    def test_direct_file_read_with_flag_and_outside_denial(self):
        for path, status, code in (("README.md", 0, None), ("../outside.txt", 1, "policy_denied")):
            with (
                patch.dict("os.environ", {}, clear=True),
                redirect_stdout(io.StringIO()) as output,
            ):
                result = tool_cli(
                    [
                        "--workspace-root",
                        str(self.root),
                        "run",
                        "read_file",
                        json.dumps({"path": path}),
                    ]
                )
            self.assertEqual(result, status)
            payload = json.loads(output.getvalue())
            if code:
                self.assertEqual(payload["error"]["code"], code)
                self.assertIsNone(payload["data"])
            else:
                self.assertEqual(payload["data"]["content"], "Project Atlas")

    def test_environment_root_and_flag_override(self):
        with (
            patch.dict("os.environ", {"VK_HARNESS_WORKSPACE_ROOT": "/missing"}, clear=True),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(tool_cli(["--workspace-root", str(self.root), "list"]), 0)
        self.assertEqual(len(json.loads(output.getvalue())), 4)
        with (
            patch.dict("os.environ", {"VK_HARNESS_WORKSPACE_ROOT": str(self.root)}, clear=True),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(tool_cli(["run", "list_files", '{"path":"."}']), 0)
        self.assertEqual(json.loads(output.getvalue())["data"]["entries"][0]["path"], "README.md")

    def test_invalid_root_and_limits_return_configuration_errors(self):
        for options in (
            ["--workspace-root", str(self.root / "missing")],
            ["--workspace-root", ""],
            ["--max-file-bytes", "0"],
        ):
            with patch.dict("os.environ", {}, clear=True), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(tool_cli([*options, "list"]), 1)
            self.assertEqual(
                json.loads(output.getvalue())["error"]["code"], "invalid_configuration"
            )

    def test_model_cli_uses_the_same_policy_gate(self):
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
        with (
            patch.dict("os.environ", {"MODEL_NAME": "fake"}, clear=True),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            status = model_cli(
                ["--workspace-root", str(self.root), "agent", "Read outside"],
                provider_factory=lambda _: provider,
            )
        self.assertEqual(status, 0)
        self.assertIn("policy_denied", error.getvalue())
        self.assertNotIn("PRIVATE OUTSIDE CONTENT", output.getvalue() + error.getvalue())
        self.assertEqual(len(provider.requests[0].tools), 4)
