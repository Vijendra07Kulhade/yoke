import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from yoke.app.cli import main
from yoke.provider import ModelResponse, TokenUsage, ToolCall
from yoke.providers.fake import FakeProvider


class AgentCliTests(unittest.TestCase):
    def test_full_tool_output_requires_explicit_opt_in(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "sample.txt").write_text("PRIVATE_TOOL_CONTENT")
            for show in (False, True):
                provider = FakeProvider(
                    [
                        ModelResponse(
                            "",
                            "fake",
                            "fake",
                            tool_calls=(ToolCall("read_file", {"path": "sample.txt"}),),
                        ),
                        ModelResponse("Read completed", "fake", "fake"),
                    ]
                )
                args = ["--workspace-root", directory]
                if show:
                    args += ["--show-tool-output"]
                with (
                    patch.dict("os.environ", {"MODEL_NAME": "fake"}, clear=True),
                    redirect_stdout(io.StringIO()),
                    redirect_stderr(io.StringIO()) as error,
                ):
                    status = main(
                        [*args, "agent", "Read the sample"],
                        provider_factory=lambda _, current=provider: current,
                    )
                self.assertEqual(status, 0)
                self.assertEqual("PRIVATE_TOOL_CONTENT" in error.getvalue(), show)
                self.assertIn('"success": true', error.getvalue())

    def test_agent_traces_real_execution_and_tracks_all_model_calls(self):
        provider = FakeProvider(
            [
                ModelResponse(
                    "",
                    "fake",
                    "fake",
                    usage=TokenUsage(5, 2),
                    tool_calls=(ToolCall("count_words", {"text": "hi there"}),),
                ),
                ModelResponse(
                    "Two words",
                    "fake",
                    "fake",
                    usage=TokenUsage(8, 3),
                    reasoning="private continuation",
                ),
            ]
        )
        with (
            patch.dict("os.environ", {"MODEL_NAME": "fake"}, clear=True),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            status = main(
                ["--usage", "--show-tool-output", "agent", "Count words"],
                provider_factory=lambda _: provider,
            )
        self.assertEqual(status, 0)
        self.assertEqual(output.getvalue(), "Two words\n")
        self.assertIn('"word_count": 2', error.getvalue())
        self.assertIn("input=13 output=5", error.getvalue())
        self.assertNotIn("private continuation", output.getvalue() + error.getvalue())

    def test_iteration_limit_returns_nonzero_without_executing_last_batch(self):
        provider = FakeProvider(
            [
                ModelResponse(
                    "", "fake", "fake", tool_calls=(ToolCall("count_words", {"text": "hi"}),)
                )
            ]
        )
        with (
            patch.dict("os.environ", {"MODEL_NAME": "fake"}, clear=True),
            redirect_stderr(io.StringIO()) as error,
        ):
            status = main(
                ["--max-iterations", "1", "agent", "Count"], provider_factory=lambda _: provider
            )
        self.assertEqual(status, 1)
        self.assertIn("iteration limit", error.getvalue())
        self.assertNotIn("Tool result:", error.getvalue())

    def test_invalid_limit_is_rejected_before_model_call(self):
        provider = FakeProvider([])
        with (
            patch.dict("os.environ", {"MODEL_NAME": "fake"}, clear=True),
            redirect_stderr(io.StringIO()),
        ):
            status = main(
                ["--max-iterations", "0", "agent", "test"], provider_factory=lambda _: provider
            )
        self.assertEqual(status, 1)
        self.assertEqual(provider.requests, ())

    def test_one_shot_does_not_silently_discard_tool_calls(self):
        provider = FakeProvider(
            [
                ModelResponse(
                    "", "fake", "fake", tool_calls=(ToolCall("count_words", {"text": "hi"}),)
                )
            ]
        )
        with (
            patch.dict("os.environ", {"MODEL_NAME": "fake"}, clear=True),
            redirect_stderr(io.StringIO()) as error,
        ):
            self.assertEqual(main(["test"], provider_factory=lambda _: provider), 1)
        self.assertIn("agent", error.getvalue())
