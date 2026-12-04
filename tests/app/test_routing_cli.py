import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from yoke.app.cli import main
from yoke.core.contracts import ModelResponse
from yoke.core.errors import ModelUnavailableError
from yoke.providers.fake import FakeProvider
from yoke.storage.event_store import JsonEventStore


class RoutingCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "routes.json"
        self.routes = {
            "local": {
                "provider": "ollama",
                "model": "PRIVATE_LOCAL_MODEL",
                "supports_tools": True,
                "max_context_characters": 12000,
            },
            "enterprise": {
                "provider": "gateway",
                "model": "PRIVATE_REMOTE_MODEL",
                "base_url": "https://private.example.invalid/v1",
                "supports_tools": False,
                "max_context_characters": 8000,
            },
        }
        self.config.write_text(json.dumps(self.routes))
        self.policy = self.root / "policy.json"
        self.policy.write_text('{"label":"internal","remote_labels":["internal"]}')

    def run_cli(self, args, *, remote=False, responses=None, env=None):
        provider = FakeProvider(
            responses
            if responses is not None
            else [ModelResponse("Synthetic answer", "fake", "fake")]
        )
        factory = Mock(return_value=provider)
        flags = [
            "--routing-config",
            str(self.config),
            "--trace",
            "--event-dir",
            str(self.root / "events"),
        ]
        if remote:
            flags += ["--policy-file", str(self.policy)]
        with (
            patch.dict("os.environ", env or {}, clear=True),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            code = main([*flags, *args], provider_factory=factory)
        return code, output.getvalue(), error.getvalue(), provider, factory

    def test_configured_local_default_and_explicit_enterprise_without_global_model(self):
        for flags, expected in (([], "ollama"), (["--route", "enterprise"], "gateway")):
            code, output, error, _, factory = self.run_cli(
                [*flags, "ask", "PRIVATE_PROMPT"], remote=True
            )
            self.assertEqual(code, 0, error)
            self.assertIn("Synthetic answer", output)
            self.assertEqual(factory.call_args.args[0].provider, expected)
            self.assertNotIn("PRIVATE", error)

    def test_remote_denial_is_observable_and_never_constructs_provider(self):
        code, _, error, _, factory = self.run_cli(
            ["--route", "enterprise", "ask", "Synthetic task"]
        )
        self.assertEqual(code, 1)
        self.assertIn("remote_not_granted", error)
        factory.assert_not_called()
        events = JsonEventStore(self.root / "events")
        path = next(events.directory.glob("*.jsonl"))
        decisions = [
            event for event in events.read(path.stem) if event.event_type == "route_denied"
        ]
        self.assertEqual([event.route_name for event in decisions], ["enterprise"])

    def test_local_outage_and_enterprise_capability_denial_have_no_fallback(self):
        code, _, error, provider, factory = self.run_cli(
            ["ask", "task"], responses=[ModelUnavailableError("Local unavailable")]
        )
        self.assertEqual(code, 1, error)
        self.assertEqual(len(provider.requests), 1)
        self.assertEqual(factory.call_count, 1)
        self.assertEqual(factory.call_args.args[0].provider, "ollama")
        code, _, error, _, factory = self.run_cli(
            ["--route", "enterprise", "agent", "Count"], remote=True
        )
        self.assertEqual(code, 1)
        self.assertIn("tool capability", error)
        factory.assert_not_called()

    def test_resume_cannot_silently_change_saved_route_or_model(self):
        sessions = self.root / "sessions"
        with patch("builtins.input", side_effect=["Synthetic task", "/exit"]):
            code, _, error, _, _ = self.run_cli(["--session-dir", str(sessions), "start"])
        self.assertEqual(code, 0, error)
        session_id = next(sessions.glob("*.json")).stem
        code, _, error, _, factory = self.run_cli(
            ["--session-dir", str(sessions), "--route", "enterprise", "resume", session_id],
            remote=True,
        )
        self.assertEqual(code, 1)
        factory.assert_not_called()
        self.assertIn("saved provider/model", error)
        self.routes["local"]["model"] = "CHANGED_MODEL"
        self.config.write_text(json.dumps(self.routes))
        code, _, error, _, factory = self.run_cli(
            ["--session-dir", str(sessions), "resume", session_id]
        )
        self.assertEqual(code, 1)
        factory.assert_not_called()

    def test_route_context_cap_is_enforced_on_assembled_guidance(self):
        self.routes["local"]["max_context_characters"] = 700
        self.config.write_text(json.dumps(self.routes))
        code, _, error, provider, _ = self.run_cli(
            ["--project-instructions", "Synthetic guidance " * 100, "ask", "hello"]
        )
        self.assertEqual(code, 1)
        self.assertIn("budget", error)
        self.assertEqual(provider.requests, ())
