import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from yoke.storage.event_store import EventStoreError, JsonEventStore
from yoke.observability.events import EventRecorder, MemoryEventSink, ObservedProvider
from yoke.provider import ModelError, ModelRequest, ModelResponse
from yoke.providers.fake import FakeProvider


class EventTests(unittest.TestCase):
    def test_model_success_has_order_ids_timing_and_no_content(self):
        sink = MemoryEventSink()
        times = iter([0.0, 0.1, 0.4, 0.5])
        with EventRecorder(sink, monotonic=lambda: next(times)) as trace:
            ObservedProvider(
                FakeProvider([ModelResponse("PRIVATE_ANSWER", "m", "p")]), trace
            ).complete(ModelRequest.from_prompt("PRIVATE_PROMPT"))
        events = sink.events
        self.assertEqual(
            [e.event_type for e in events],
            ["session_started", "model_call_started", "model_call_completed", "session_finished"],
        )
        self.assertEqual(events[1].model_call_id, events[2].model_call_id)
        self.assertAlmostEqual(events[2].duration_ms, 300)
        self.assertAlmostEqual(events[3].duration_ms, 500)
        self.assertEqual([e.sequence for e in events], [1, 2, 3, 4])
        self.assertTrue(all(e.timestamp.endswith("+00:00") for e in events))
        self.assertEqual(len({e.trace_id for e in events}), 1)
        self.assertEqual(events[-1].model_calls, 1)
        self.assertNotIn("PRIVATE", json.dumps([e.to_dict() for e in events]))

    def test_model_failure_omits_exception_text_and_is_not_retried(self):
        sink = MemoryEventSink()
        provider = FakeProvider([ModelError("PRIVATE_EXCEPTION")])
        with self.assertRaises(ModelError), EventRecorder(sink) as trace:
            ObservedProvider(provider, trace).complete(ModelRequest.from_prompt("PRIVATE_PROMPT"))
        self.assertEqual(
            [e.event_type for e in sink.events],
            ["session_started", "model_call_started", "model_call_failed", "session_failed"],
        )
        self.assertEqual(len(provider.requests), 1)
        self.assertEqual(sink.events[-1].error_code, "model_error")
        self.assertNotIn("PRIVATE", json.dumps([e.to_dict() for e in sink.events]))

    def test_interrupt_closes_model_and_session_as_cancelled(self):
        class InterruptedProvider:
            def complete(self, request, *, context=None):
                raise KeyboardInterrupt

        sink = MemoryEventSink()
        with self.assertRaises(KeyboardInterrupt), EventRecorder(sink) as trace:
            ObservedProvider(InterruptedProvider(), trace).complete(ModelRequest.from_prompt("hi"))
        self.assertEqual(sink.events[-2].error_code, "cancelled")
        self.assertEqual(sink.events[-1].event_type, "session_failed")
        self.assertEqual(sink.events[-1].error_code, "cancelled")

    def test_event_store_roundtrip_and_session_inspection_across_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            store = JsonEventStore(Path(directory))
            for _ in range(2):
                with EventRecorder(store, session_id="a" * 32, entry_point="resume") as trace:
                    pass
            events = store.read("a" * 32)
            self.assertEqual(len(events), 4)
            self.assertEqual(len({event.trace_id for event in events}), 2)
            self.assertEqual(len(store.read(trace.trace_id)), 2)
            self.assertEqual(
                (Path(directory) / f"{trace.trace_id}.jsonl").stat().st_mode & 0o777, 0o600
            )

    def test_store_rejects_bad_ids_symlinks_and_unrecognized_payload_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = JsonEventStore(root)
            for identifier in ("../outside", "missing"):
                with self.assertRaises(EventStoreError):
                    store.read(identifier)
            sink = MemoryEventSink()
            with EventRecorder(sink):
                pass
            event = sink.events[0]
            target = root / "private.txt"
            target.write_text("PRIVATE")
            path = root / f"{event.trace_id}.jsonl"
            path.symlink_to(target)
            with self.assertRaises(EventStoreError):
                store.append(event)
            with self.assertRaises(EventStoreError):
                store.read(event.trace_id)
            self.assertEqual(target.read_text(), "PRIVATE")
            path.unlink()
            path.write_text(json.dumps({**event.to_dict(), "prompt": "PRIVATE"}) + "\n")
            with self.assertRaises(EventStoreError) as caught:
                store.read(event.trace_id)
            self.assertNotIn("PRIVATE", str(caught.exception))

    def test_event_schema_rejects_unknown_error_codes_and_invalid_duration(self):
        sink = MemoryEventSink()
        with EventRecorder(sink):
            pass
        with self.assertRaises(ValueError):
            replace(sink.events[0], error_code="PRIVATE")
        with self.assertRaises(ValueError):
            replace(sink.events[0], duration_ms=float("nan"))
