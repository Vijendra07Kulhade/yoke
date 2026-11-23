import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from examples.gateway_demo import main
from yoke.storage.event_store import JsonEventStore


class GatewayDemoTests(unittest.TestCase):
    def test_success_uses_real_tool_and_writes_private_metadata_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch("yoke.providers.transport.HTTPSConnection") as network,
                redirect_stdout(io.StringIO()) as output,
            ):
                status = main(["--event-dir", directory, "--show-redacted-headers"])
            self.assertEqual(status, 0)
            network.assert_not_called()
            report = json.loads(output.getvalue())
            self.assertEqual(report["answer"], "3 words.")
            self.assertEqual(report["model_calls"], 2)
            self.assertEqual(report["tool_calls"], 1)
            self.assertEqual(report["credential_requests"], 2)
            self.assertEqual(set(report["headers"].values()), {"[REDACTED]"})
            self.assertIn("Authorization", report["headers"])
            self.assertIn("X-Tutorial-Tenant", report["headers"])
            self.assertNotIn("synthetic-demo-token", output.getvalue())
            self.assertNotIn("synthetic-tenant", output.getvalue())
            events = JsonEventStore(Path(directory)).read(report["trace_id"])
            self.assertEqual(events[-1].event_type, "session_finished")
            self.assertTrue(any(event.event_type == "tool_completed" for event in events))
            self.assertNotIn(
                "synthetic-demo-token", Path(directory, report["trace_id"] + ".jsonl").read_text()
            )

    def test_failure_scenarios_are_classified_and_not_retried(self):
        for scenario, code in (
            ("unauthorized", "gateway_unauthorized"),
            ("forbidden", "gateway_forbidden"),
            ("expired", "gateway_credentials"),
            ("rate-limit", "gateway_rate_limited"),
            ("malformed", "gateway_response"),
            ("timeout", "request_timeout"),
        ):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as directory:
                with redirect_stdout(io.StringIO()) as output:
                    status = main(["--scenario", scenario, "--event-dir", directory])
                report = json.loads(output.getvalue())
                self.assertEqual(status, 1)
                self.assertEqual(report["error_code"], code)
                self.assertEqual(report["model_calls"], 1)
                self.assertEqual(report["http_attempts"], 0 if scenario == "expired" else 1)
                self.assertEqual(
                    JsonEventStore(Path(directory)).read(report["trace_id"])[-1].event_type,
                    "session_failed",
                )
