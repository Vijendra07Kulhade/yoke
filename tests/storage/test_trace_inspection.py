import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from yoke.app.cli import main
from yoke.storage.event_store import EventStoreError, JsonEventStore
from yoke.observability.events import EventRecorder, MemoryEventSink


class TraceInspectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = JsonEventStore(self.root)
        self.session_id = "a" * 32
        with EventRecorder(self.store, session_id=self.session_id) as trace:
            pass
        self.trace_id = trace.trace_id

    def test_corrupt_candidate_cannot_hide_healthy_session(self):
        (self.root / ("b" * 32 + ".jsonl")).write_text('{"PRIVATE":')
        report = self.store.inspect(self.session_id)
        self.assertTrue(report.incomplete)
        self.assertEqual(len(report.events), 2)
        self.assertEqual(report.events[0].trace_id, self.trace_id)
        self.assertEqual(report.diagnostics[0].trace_id, "b" * 32)
        self.assertNotIn("PRIVATE", str(report.diagnostics))
        with self.assertRaises(EventStoreError):
            self.store.inspect("b" * 32)
        with self.assertRaises(EventStoreError):
            self.store.read(self.session_id)

    def test_unterminated_valid_trace_is_incomplete(self):
        sink = MemoryEventSink()
        trace = EventRecorder(sink, session_id="c" * 32)
        trace.__enter__()
        self.store.append(sink.events[0])
        report = self.store.inspect(trace.trace_id)
        self.assertTrue(report.incomplete)
        self.assertEqual(report.diagnostics[0].code, "unterminated_trace")

    def test_symlink_candidate_is_reported_without_exposing_target(self):
        (self.root / ("d" * 32 + ".jsonl")).symlink_to(self.root / "PRIVATE")
        report = self.store.inspect(self.session_id)
        self.assertTrue(report.incomplete)
        self.assertNotIn("PRIVATE", str(report.diagnostics))

    def test_cli_partial_status_and_stdout_json(self):
        (self.root / ("b" * 32 + ".jsonl")).write_text("PRIVATE_INVALID")
        with redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()) as error:
            with patch("yoke.app.cli.create_provider") as provider:
                status = main(["events", self.session_id, "--event-dir", str(self.root)])
        self.assertEqual(status, 4)
        self.assertEqual(len([json.loads(line) for line in output.getvalue().splitlines()]), 2)
        self.assertIn("incomplete", error.getvalue().lower())
        self.assertNotIn("PRIVATE", error.getvalue())
        provider.assert_not_called()

    def test_no_match_with_corruption_is_indeterminate(self):
        (self.root / ("b" * 32 + ".jsonl")).write_text("bad")
        with self.assertRaisesRegex(EventStoreError, "indeterminate"):
            self.store.inspect("e" * 32)
