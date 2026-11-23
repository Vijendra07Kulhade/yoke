import io
from pathlib import Path
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from unittest.mock import MagicMock, patch

from yoke.app.cli import main
from yoke.context.builder import ContextBuilder
from yoke.runtime.limits import RunBudget
from yoke.providers.factory import create_provider
from yoke.provider import ModelError, ModelRequest, ModelResponse, ResponseSource, TokenUsage


class CliTests(unittest.TestCase):
    def test_context_debug_omits_private_input_and_project_text(self):
        fake = MagicMock()
        fake.complete.return_value = ModelResponse("answer", "model", "fake")
        with (
            patch.dict("os.environ", {"MODEL_NAME": "model"}, clear=True),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()) as error,
        ):
            status = main(
                [
                    "--debug-context",
                    "--project-instructions",
                    "PRIVATE_PROJECT",
                    "ask",
                    "PRIVATE_REQUEST",
                ],
                provider_factory=lambda _: fake,
            )
        self.assertEqual(status, 0)
        report = json.loads(error.getvalue().removeprefix("Context: "))
        self.assertTrue(report["included"]["project_instructions"])
        self.assertNotIn("PRIVATE", error.getvalue())
        self.assertEqual(fake.complete.call_args.args[0].messages[-1].role, "user")

    def test_mandatory_context_failure_prevents_model_call(self):
        fake = MagicMock()
        with (
            patch.dict("os.environ", {"MODEL_NAME": "model"}, clear=True),
            redirect_stderr(io.StringIO()) as error,
        ):
            status = main(["--context-budget-chars", "1", "hello"], provider_factory=lambda _: fake)
        self.assertEqual(status, 1)
        self.assertIn("mandatory", error.getvalue())
        fake.complete.assert_not_called()

    def test_unknown_provider_exits_with_available_choices(self):
        with (
            patch.dict(
                "os.environ", {"MODEL_PROVIDER": "unknown", "MODEL_NAME": "model"}, clear=True
            ),
            redirect_stderr(io.StringIO()) as error,
        ):
            self.assertEqual(main(["hello"]), 1)
        self.assertIn("Unsupported MODEL_PROVIDER", error.getvalue())
        self.assertIn("Available providers: gateway, ollama", error.getvalue())
        self.assertNotIn("Traceback", error.getvalue())

    def test_usage_flag_marks_cached_response_without_recounting(self):
        fake = MagicMock()
        fake.complete.return_value = ModelResponse(
            content="cached answer",
            provider="fake",
            model="model",
            usage=TokenUsage(10, 2),
            response_source=ResponseSource.CACHE,
        )
        with (
            patch.dict("os.environ", {"MODEL_NAME": "model"}, clear=True),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            self.assertEqual(main(["--usage", "hello"], provider_factory=lambda _: fake), 0)
        self.assertEqual(output.getvalue(), "cached answer\n")
        self.assertIn("input=0 output=0", error.getvalue())
        self.assertIn("cache_hits=1", error.getvalue())
        self.assertIn("missing_input=0 missing_output=0", error.getvalue())

    def test_usage_flag_displays_reported_counts_on_stderr(self):
        fake = MagicMock()
        fake.complete.return_value = ModelResponse(
            content="answer", provider="fake", model="model", usage=TokenUsage(10, 2)
        )
        with (
            patch.dict("os.environ", {"MODEL_NAME": "model"}, clear=True),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            self.assertEqual(main(["--usage", "hello"], provider_factory=lambda _: fake), 0)
        self.assertEqual(output.getvalue(), "answer\n")
        self.assertIn("input=10 output=2", error.getvalue())
        self.assertIn("missing_input=0 missing_output=0", error.getvalue())

    def test_usage_flag_marks_unreported_counts(self):
        fake = MagicMock()
        fake.complete.return_value = ModelResponse(content="answer", provider="fake", model="m")
        with (
            patch.dict("os.environ", {"MODEL_NAME": "model"}, clear=True),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()) as error,
        ):
            self.assertEqual(main(["--usage", "hello"], provider_factory=lambda _: fake), 0)
        self.assertIn("missing_input=1 missing_output=1", error.getvalue())

    def test_cli_with_fake_provider(self):
        fake = MagicMock()
        fake.complete.return_value = ModelResponse(
            content="Fake answer", model="fake-model", provider="fake"
        )
        with (
            patch.dict("os.environ", {"OLLAMA_MODEL": "installed"}, clear=True),
            patch("yoke.app.cli.create_provider", return_value=fake),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(main(["hello"]), 0)
        self.assertEqual(output.getvalue(), "Fake answer\n")
        fake.complete.assert_called_once()
        self.assertEqual(
            fake.complete.call_args.args,
            (ContextBuilder().build(ModelRequest.from_prompt("hello")).request,),
        )
        budget = fake.complete.call_args.kwargs["context"]
        self.assertIsInstance(budget, RunBudget)
        self.assertGreater(budget.remaining(), 0)

    def test_missing_configuration_exits_cleanly(self):
        with patch.dict("os.environ", {}, clear=True), redirect_stderr(io.StringIO()) as error:
            self.assertEqual(main(["hello"]), 1)
        self.assertIn("OLLAMA_MODEL", error.getvalue())
        self.assertNotIn("Traceback", error.getvalue())

    def test_model_error_exits_cleanly(self):
        with (
            patch.dict("os.environ", {"OLLAMA_MODEL": "installed"}, clear=True),
            patch("yoke.app.cli.create_provider") as provider,
            redirect_stderr(io.StringIO()) as error,
        ):
            provider.return_value.complete.side_effect = ModelError("Ollama timed out.")
            self.assertEqual(main(["hello"]), 1)
        self.assertIn("timed out", error.getvalue())

    def test_cli_selects_another_provider_without_ollama_settings(self):
        class AlternativeProvider:
            def __init__(self, settings):
                self.model = settings.model

            def complete(self, request: ModelRequest, *, context=None) -> ModelResponse:
                return ModelResponse(
                    content=f"{self.model}: {request.messages[-1].content}",
                    model=self.model,
                    provider="alternative",
                )

        with (
            patch.dict(
                "os.environ",
                {
                    "MODEL_PROVIDER": "alternative",
                    "MODEL_NAME": "other",
                    "YOKE_POLICY_FILE": str(
                        Path(__file__).resolve().parents[1] / "fixtures/tutorial-policy.json"
                    ),
                },
                clear=True,
            ),
            patch("yoke.providers.transport.HTTPConnection") as connection,
            redirect_stdout(io.StringIO()) as output,
        ):
            factory = partial(create_provider, providers={"alternative": AlternativeProvider})
            self.assertEqual(main(["hello"], provider_factory=factory), 0)
        self.assertEqual(output.getvalue(), "other: hello\n")
        connection.assert_not_called()
