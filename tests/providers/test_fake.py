import io
from pathlib import Path
import unittest
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from unittest.mock import patch

from yoke.app.cli import main
from yoke.context.builder import ContextBuilder
from yoke.providers.factory import create_provider
from yoke.provider import ModelError, ModelRequest, ModelResponse, TokenUsage
from yoke.providers.fake import FakeProvider
from yoke.observability.usage import UsageTracker, UsageTrackingProvider


class FakeProviderTests(unittest.TestCase):
    def test_scripted_replies_and_recorded_requests(self):
        first = ModelResponse("one", model="fake", provider="fake")
        second = ModelResponse("two", model="fake", provider="fake")
        provider = FakeProvider([first, second])
        request = ModelRequest.from_prompt("hello")
        self.assertIs(provider.complete(request), first)
        snapshot = provider.requests
        self.assertIs(provider.complete(request), second)
        self.assertEqual(snapshot, (request,))
        self.assertEqual(provider.requests, (request, request))

    def test_failure_propagates_without_usage(self):
        tracker = UsageTracker()
        provider = FakeProvider([ModelError("Gateway unavailable.")])
        with self.assertRaisesRegex(ModelError, "Gateway unavailable"):
            UsageTrackingProvider(provider, tracker).complete(ModelRequest.from_prompt("hello"))
        self.assertEqual(tracker.totals.responses, 0)

    def test_exhausted_script_has_a_clear_error(self):
        with self.assertRaisesRegex(ModelError, "no scripted responses"):
            FakeProvider([]).complete(ModelRequest.from_prompt("hello"))

    def test_real_cli_with_fake_provider_and_usage(self):
        provider = FakeProvider(
            [ModelResponse("Offline reply", model="fake", provider="fake", usage=TokenUsage(4, 2))]
        )
        with (
            patch.dict(
                "os.environ",
                {
                    "MODEL_PROVIDER": "fake",
                    "MODEL_NAME": "fake",
                    "YOKE_POLICY_FILE": str(
                        Path(__file__).resolve().parents[1] / "fixtures/tutorial-policy.json"
                    ),
                },
                clear=True,
            ),
            patch("yoke.providers.transport.HTTPConnection") as connection,
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            factory = partial(create_provider, providers={"fake": lambda _: provider})
            status = main(["--usage", "hello"], provider_factory=factory)
        self.assertEqual(status, 0)
        self.assertEqual(output.getvalue(), "Offline reply\n")
        self.assertIn("input=4 output=2", error.getvalue())
        self.assertEqual(
            provider.requests, (ContextBuilder().build(ModelRequest.from_prompt("hello")).request,)
        )
        connection.assert_not_called()
