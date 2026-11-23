import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from yoke.app.cli import main
from yoke.storage.event_store import EventStoreError, JsonEventStore
from yoke.provider import ModelResponse, ModelUnavailableError, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.storage.sessions import JsonSessionStore


class EventCliTests(unittest.TestCase):
    def test_agent_cli_records_policy_denial_and_iteration_limit(self):
        workspace = self.root / "workspace"
        workspace.mkdir()
        for limit in (1, 2):
            provider = FakeProvider(
                [
                    ModelResponse(
                        "",
                        "m",
                        "p",
                        tool_calls=(ToolCall("read_file", {"path": "../outside.txt"}),),
                    ),
                    ModelResponse("Access denied", "m", "p"),
                ]
            )
            status, _, error, _ = self.run_cli(
                [
                    "--trace",
                    "--workspace-root",
                    str(workspace),
                    "--max-iterations",
                    str(limit),
                    "agent",
                    "Try a read",
                ],
                provider,
            )
            events = self.events.read(self.trace_id(error))
            types = [event.event_type for event in events]
            self.assertEqual(status, 1 if limit == 1 else 0)
            self.assertIn("iteration_limit" if limit == 1 else "policy_denied", types)
            self.assertEqual(
                events[-1].event_type, "session_failed" if limit == 1 else "session_finished"
            )

    def test_trace_write_failure_stops_before_provider_creation(self):
        with patch.object(
            JsonEventStore, "append", side_effect=EventStoreError("Cannot append event")
        ):
            status, _, error, factory = self.run_cli(["--trace", "ask", "hi"])
        self.assertEqual(status, 1)
        self.assertIn("Cannot append event", error)
        factory.assert_not_called()

    def test_mid_turn_trace_failure_stops_interactive_execution(self):
        original = JsonEventStore.append

        def fail_model_start(store, event):
            if event.event_type == "model_call_started":
                raise EventStoreError("Cannot append model event")
            original(store, event)

        provider = FakeProvider([ModelResponse("must not run", "m", "p")])
        with patch.object(JsonEventStore, "append", new=fail_model_start):
            status, _, _, _ = self.run_cli(
                ["--trace", "--session-dir", str(self.root / "sessions"), "start"],
                provider,
                ["first", "second", "/exit"],
            )
        self.assertEqual(status, 1)
        self.assertEqual(provider.requests, ())

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.events = JsonEventStore(self.root / "events")

    def run_cli(self, args, provider=None, inputs=(), env=None):
        factory = MagicMock(return_value=provider)
        with (
            patch.dict("os.environ", {"MODEL_NAME": "fake"} if env is None else env, clear=True),
            patch("builtins.input", side_effect=inputs),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            status = main(
                ["--event-dir", str(self.events.directory), *args], provider_factory=factory
            )
        return status, output.getvalue(), error.getvalue(), factory

    def trace_id(self, stderr):
        return next(
            line.removeprefix("Trace: ")
            for line in stderr.splitlines()
            if line.startswith("Trace: ")
        )

    def test_success_trace_and_inspection_do_not_expose_prompt_or_response(self):
        provider = FakeProvider([ModelResponse("PRIVATE_ANSWER", "m", "p")])
        status, output, error, _ = self.run_cli(["--trace", "ask", "PRIVATE_PROMPT"], provider)
        self.assertEqual(status, 0)
        self.assertEqual(output, "PRIVATE_ANSWER\n")
        identifier = self.trace_id(error)
        status, output, _, factory = self.run_cli(["events", identifier], env={})
        self.assertEqual(status, 0)
        events = [json.loads(line) for line in output.splitlines()]
        self.assertEqual(events[-1]["event_type"], "session_finished")
        self.assertNotIn("PRIVATE", output)
        factory.assert_not_called()

    def test_failed_model_trace_has_error_code_and_one_attempt(self):
        provider = FakeProvider([ModelUnavailableError("Cannot connect to Ollama.")])
        status, _, error, _ = self.run_cli(["--trace", "ask", "hi"], provider)
        self.assertEqual(status, 1)
        self.assertIn("Cannot connect", error)
        events = self.events.read(self.trace_id(error))
        self.assertEqual(events[-1].event_type, "session_failed")
        self.assertEqual(events[-1].error_code, "provider_unavailable")
        self.assertEqual(len(provider.requests), 1)

    def test_cli_interrupt_returns_130_and_writes_terminal_failure(self):
        provider = MagicMock()
        provider.complete.side_effect = KeyboardInterrupt
        status, _, error, _ = self.run_cli(["--trace", "ask", "hi"], provider)
        self.assertEqual(status, 130)
        self.assertEqual(self.events.read(self.trace_id(error))[-1].error_code, "cancelled")

    def test_start_resume_traces_are_inspectable_by_saved_session_id(self):
        sessions = self.root / "sessions"
        provider = FakeProvider([ModelResponse("answer", "m", "p")])
        status, _, _, _ = self.run_cli(
            ["--trace", "--session-dir", str(sessions), "start"], provider, ["hi", "/exit"]
        )
        self.assertEqual(status, 0)
        store = JsonSessionStore(sessions)
        identifier = store.list_ids()[0]
        status, _, _, _ = self.run_cli(
            ["--trace", "--session-dir", str(sessions), "resume", identifier],
            FakeProvider([]),
            ["/history", "/exit"],
        )
        self.assertEqual(status, 0)
        events = self.events.read(identifier)
        self.assertEqual(len([e for e in events if e.event_type == "session_started"]), 2)
        self.assertEqual({e.entry_point for e in events}, {"start", "resume"})
        self.assertEqual(len(store.load(identifier).messages), 2)

    def test_request_timeout_flag_overrides_environment(self):
        provider = FakeProvider([ModelResponse("answer", "m", "p")])
        status, _, _, factory = self.run_cli(
            ["--request-timeout", "2.5", "ask", "hi"],
            provider,
            env={"MODEL_NAME": "fake", "MODEL_REQUEST_TIMEOUT": "PRIVATE_INVALID"},
        )
        self.assertEqual(status, 0)
        self.assertEqual(factory.call_args.args[0].request_timeout, 2.5)
        self.assertFalse(self.events.directory.exists())

    def test_invalid_or_missing_trace_does_not_construct_provider(self):
        for identifier in ("../private", "a" * 32):
            status, _, error, factory = self.run_cli(["events", identifier], env={})
            self.assertEqual(status, 1)
            self.assertIn("Error:", error)
            factory.assert_not_called()
