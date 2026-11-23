import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from yoke.app.cli import main
from yoke.runtime.conversation import Conversation
from yoke.observability.events import EventRecorder, MemoryEventSink, ObservedProvider
from yoke.provider import FinishReason, ModelRequest, ModelResponse, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.runtime.runner import RunStatus, TurnRunner
from yoke.storage.sessions import JsonSessionStore, Session
from yoke.tools.builtin import create_builtin_registry
from yoke.observability.usage import UsageTracker, UsageTrackingProvider


class RunnerTests(unittest.TestCase):
    def test_finish_reason_matrix(self):
        for reason, status in (
            (FinishReason.STOP, RunStatus.COMPLETED),
            (None, RunStatus.COMPLETED),
            (FinishReason.LENGTH, RunStatus.TRUNCATED),
            (FinishReason.OTHER, RunStatus.FAILED),
            (FinishReason.TOOL_CALLS, RunStatus.FAILED),
        ):
            with self.subTest(reason=reason):
                provider = FakeProvider([ModelResponse("partial", "m", "p", finish_reason=reason)])
                result = TurnRunner(provider).run(ModelRequest.from_prompt("hello"))
                self.assertEqual(result.status, status)
                self.assertEqual(result.iterations, 1)
                self.assertEqual(result.response.content, "partial")

    def test_truncated_calls_never_execute(self):
        calls = (ToolCall("count_words", {"text": "hi"}),)
        provider = FakeProvider(
            [
                ModelResponse(
                    "partial", "m", "p", finish_reason=FinishReason.LENGTH, tool_calls=calls
                )
            ]
        )
        executed = []
        result = TurnRunner(
            provider, create_builtin_registry(), on_tool_result=executed.append
        ).run(ModelRequest.from_prompt("hello"))
        self.assertEqual(result.status, RunStatus.TRUNCATED)
        self.assertEqual(result.error_code, "output_truncated")
        self.assertEqual(executed, [])

    def test_text_mode_rejects_unsolicited_calls(self):
        provider = FakeProvider(
            [ModelResponse("", "m", "p", tool_calls=(ToolCall("count_words", {"text": "hi"}),))]
        )
        result = TurnRunner(provider).run(ModelRequest.from_prompt("hi"))
        self.assertEqual(result.status, RunStatus.FAILED)
        self.assertEqual(result.error_code, "tool_calls_disabled")

    def test_truncation_cannot_commit_and_cli_returns_three(self):
        for command in ("ask", "agent", "start", "resume"):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as directory:
                store = JsonSessionStore(Path(directory))
                session = Session.create(provider="fake", model="m")
                store.save(session)
                response = ModelResponse("partial", "m", "p", finish_reason=FinishReason.LENGTH)
                provider = FakeProvider([response])
                if command == "resume":
                    args = [command, session.id]
                elif command == "start":
                    args = [command]
                else:
                    args = [command, "hello"]
                with (
                    patch.dict(
                        "os.environ",
                        {
                            "MODEL_NAME": "m",
                            "YOKE_POLICY_FILE": str(
                                Path(__file__).resolve().parents[1]
                                / "fixtures/tutorial-policy.json"
                            ),
                        },
                        clear=True,
                    ),
                    patch("builtins.input", side_effect=["hello", "/exit"]),
                    redirect_stdout(io.StringIO()) as output,
                    redirect_stderr(io.StringIO()) as error,
                ):
                    status = main(
                        ["--session-dir", directory, *args], provider_factory=lambda _: provider
                    )
                self.assertEqual(status, 0 if command in {"start", "resume"} else 3)
                self.assertIn("partial", output.getvalue())
                self.assertIn("truncated", error.getvalue().lower())
                for identifier in store.list_ids():
                    self.assertEqual(store.load(identifier).messages, ())

    def test_failed_and_truncated_turn_events_are_terminal_once_and_private(self):
        sink = MemoryEventSink()
        tracker = UsageTracker()
        response = ModelResponse("PRIVATE", "m", "p", finish_reason=FinishReason.LENGTH)
        with EventRecorder(sink) as trace:
            provider = ObservedProvider(
                UsageTrackingProvider(FakeProvider([response]), tracker), trace
            )
            result = TurnRunner(provider, trace=trace).run(ModelRequest.from_prompt("PRIVATE"))
        self.assertEqual(result.status, RunStatus.TRUNCATED)
        self.assertEqual(tracker.totals.responses, 1)
        self.assertEqual(
            [e.event_type for e in sink.events if e.event_type.startswith("turn_")],
            ["turn_started", "turn_failed"],
        )
        self.assertNotIn("PRIVATE", json.dumps([e.to_dict() for e in sink.events]))

    def test_unexpected_programming_exception_is_not_hidden(self):
        class Broken:
            def complete(self, request, *, context=None):
                raise RuntimeError("bug")

        with self.assertRaisesRegex(RuntimeError, "bug"):
            TurnRunner(Broken()).run(ModelRequest.from_prompt("hi"))

    def test_conversation_exposes_result_and_preserves_prior_history(self):
        with tempfile.TemporaryDirectory() as directory:
            store = JsonSessionStore(Path(directory))
            session = Session.create(provider="fake", model="m")
            store.save(session)
            provider = FakeProvider(
                [
                    ModelResponse("done", "m", "p"),
                    ModelResponse("partial", "m", "p", finish_reason=FinishReason.LENGTH),
                ]
            )
            conversation = Conversation(session, provider, store)
            self.assertEqual(conversation.send("one").status, RunStatus.COMPLETED)
            self.assertEqual(conversation.send("two").status, RunStatus.TRUNCATED)
            self.assertEqual(len(store.load(session.id).messages), 2)
