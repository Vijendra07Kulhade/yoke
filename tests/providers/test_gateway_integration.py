import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from yoke.app.cli import main
from yoke.app.config import Settings
from yoke.observability.events import EventRecorder, MemoryEventSink, ObservedProvider
from yoke.providers.factory import create_provider
from yoke.provider import ModelRequest
from yoke.providers.gateway import GatewayProvider
from yoke.providers.gateway_config import GatewayConfig
from yoke.runtime.runner import RunStatus, TurnRunner
from yoke.storage.sessions import JsonSessionStore
from yoke.tools.builtin import create_builtin_registry
from yoke.observability.usage import UsageTracker, UsageTrackingProvider

from tests.support.gateway import ORIGIN, TOKEN, wire, wire_call


class GatewayIntegrationTests(unittest.TestCase):
    def test_factory_registers_gateway_without_changing_local_default(self):
        environment = {
            "MODEL_PROVIDER": "gateway",
            "MODEL_NAME": "m",
            "MODEL_BASE_URL": ORIGIN + "/v1",
            "GATEWAY_ALLOWED_ORIGINS": ORIGIN,
            "GATEWAY_API_KEY": TOKEN,
        }
        with patch.dict("os.environ", environment, clear=True):
            provider = create_provider(Settings.from_env())
        self.assertIsInstance(provider, GatewayProvider)
        self.assertEqual(Settings.from_env({"MODEL_NAME": "m"}).provider, "ollama")

    def test_real_runner_tools_usage_and_metadata_events(self):
        transport = MagicMock()
        transport.post.side_effect = [
            wire(None, reason="tool_calls", calls=[wire_call()]),
            wire("one word", usage={"prompt_tokens": 10, "completion_tokens": 2}),
        ]
        provider = GatewayProvider(
            Settings("m", ORIGIN + "/v1", "gateway"),
            config=GatewayConfig((ORIGIN,), TOKEN, True),
            transport=transport,
        )
        tracker = UsageTracker()
        sink = MemoryEventSink()
        with EventRecorder(sink) as trace:
            observed = ObservedProvider(UsageTrackingProvider(provider, tracker), trace)
            result = TurnRunner(observed, create_builtin_registry(), trace=trace).run(
                ModelRequest.from_prompt("count")
            )
        self.assertEqual(result.status, RunStatus.COMPLETED)
        self.assertEqual(result.tool_results[0].data, {"word_count": 1})
        self.assertEqual(tracker.totals.responses, 2)
        self.assertEqual(tracker.totals.missing_input_responses, 1)
        self.assertEqual(tracker.totals.input_tokens, 10)
        self.assertNotIn(TOKEN, json.dumps([event.to_dict() for event in sink.events]))
        self.assertEqual(transport.post.call_count, 2)

    def test_cli_text_session_persists_no_gateway_credential_or_endpoint(self):
        transport = MagicMock()
        transport.post.return_value = wire("hello")
        settings = Settings("m", ORIGIN + "/v1", "gateway")
        provider = GatewayProvider(
            settings, config=GatewayConfig((ORIGIN,), TOKEN), transport=transport
        )
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.dict(
                    "os.environ",
                    {
                        "MODEL_PROVIDER": "gateway",
                        "MODEL_NAME": "m",
                        "YOKE_POLICY_FILE": str(
                            Path(__file__).resolve().parents[1] / "fixtures/tutorial-policy.json"
                        ),
                    },
                    clear=True,
                ),
                patch("builtins.input", side_effect=["hi", "/exit"]),
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()),
            ):
                status = main(
                    ["start", "--session-dir", directory], provider_factory=lambda _: provider
                )
            self.assertEqual(status, 0)
            store = JsonSessionStore(Path(directory))
            session = store.load(store.list_ids()[0])
            self.assertEqual(session.provider, "gateway")
            contents = (store.directory / (session.id + ".json")).read_text()
            self.assertNotIn(TOKEN, contents)
            self.assertNotIn(ORIGIN, contents)

    def test_gateway_failure_never_falls_back_to_ollama(self):
        environment = {
            "MODEL_PROVIDER": "gateway",
            "MODEL_NAME": "m",
            "MODEL_BASE_URL": ORIGIN + "/v1",
        }
        ollama = MagicMock()
        with (
            patch.dict("os.environ", environment, clear=True),
            patch(
                "yoke.providers.factory._BUILTIN_PROVIDERS",
                {"gateway": GatewayProvider, "ollama": ollama},
            ),
            patch("yoke.providers.transport.HTTPSConnection") as network,
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(main(["ask", "hi"]), 1)
        ollama.assert_not_called()
        network.assert_not_called()
