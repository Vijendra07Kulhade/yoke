import json
import tempfile
import unittest
from pathlib import Path

from yoke.runtime.agent import AgentLoop, IterationLimitError
from yoke.observability.events import EventRecorder, MemoryEventSink, ObservedProvider
from yoke.provider import ModelRequest, ModelResponse, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.tools.builtin import create_builtin_registry
from yoke.tools.registry import ToolDefinition, ToolRegistry


def response(text="", calls=()):
    return ModelResponse(text, "fake", "fake", tool_calls=calls)


class AgentEventTests(unittest.TestCase):
    def run_agent(self, registry, replies, **options):
        sink = MemoryEventSink()
        provider = FakeProvider(replies)
        with EventRecorder(sink, entry_point="agent") as trace:
            result = AgentLoop(
                ObservedProvider(provider, trace), registry, trace=trace, **options
            ).run(ModelRequest.from_prompt("PRIVATE_PROMPT"))
        return sink.events, result

    def test_successful_tool_trace_order_and_correlation(self):
        events, result = self.run_agent(
            create_builtin_registry(),
            [
                response(
                    calls=(ToolCall("count_words", {"text": "PRIVATE ARGUMENT"}, "PRIVATE_ID"),)
                ),
                response("PRIVATE_ANSWER"),
            ],
        )
        self.assertEqual(
            [e.event_type for e in events],
            [
                "session_started",
                "turn_started",
                "model_call_started",
                "model_call_completed",
                "tool_requested",
                "policy_allowed",
                "tool_completed",
                "model_call_started",
                "model_call_completed",
                "turn_finished",
                "session_finished",
            ],
        )
        self.assertEqual(len({e.tool_call_id for e in events[4:7]}), 1)
        self.assertTrue(all(e.iteration == 1 for e in events[4:7]))
        self.assertEqual(events[-1].model_calls, 2)
        self.assertEqual(events[-1].tool_calls, 1)
        self.assertEqual(result.tool_results[0].data, {"word_count": 2})
        self.assertNotIn("PRIVATE", json.dumps([e.to_dict() for e in events]))

    def test_policy_denial_is_visible_without_path_or_file_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "workspace"
            root.mkdir()
            (Path(directory) / "PRIVATE.txt").write_text("PRIVATE_CONTENT")
            events, result = self.run_agent(
                create_builtin_registry(workspace_root=root),
                [
                    response(calls=(ToolCall("read_file", {"path": "../PRIVATE.txt"}),)),
                    response("denied"),
                ],
            )
        self.assertEqual(
            [e.event_type for e in events[4:7]], ["tool_requested", "policy_denied", "tool_failed"]
        )
        self.assertEqual(events[6].error_code, "policy_denied")
        self.assertFalse(result.tool_results[0].success)
        self.assertNotIn("PRIVATE", json.dumps([e.to_dict() for e in events]))

    def test_iteration_limit_is_recorded_before_terminal_failure_without_tool_execution(self):
        sink = MemoryEventSink()
        provider = FakeProvider([response(calls=(ToolCall("count_words", {"text": "hi"}),))])
        with self.assertRaises(IterationLimitError), EventRecorder(sink) as trace:
            AgentLoop(
                ObservedProvider(provider, trace),
                create_builtin_registry(),
                trace=trace,
                max_iterations=1,
            ).run(ModelRequest.from_prompt("hi"))
        self.assertEqual(
            [e.event_type for e in sink.events],
            [
                "session_started",
                "turn_started",
                "model_call_started",
                "model_call_completed",
                "iteration_limit",
                "turn_failed",
                "session_failed",
            ],
        )
        self.assertEqual(sink.events[-1].error_code, "iteration_limit")
        self.assertEqual(sink.events[-1].tool_calls, 0)

    def test_handler_failure_and_invalid_arguments_have_safe_error_codes(self):
        registry = ToolRegistry()

        def fail():
            raise RuntimeError("PRIVATE_EXCEPTION")

        registry.register(ToolDefinition("fail", "Failure example"), fail)
        events, result = self.run_agent(
            registry,
            [
                response(calls=(ToolCall("fail", {}), ToolCall("fail", {"PRIVATE": "invalid"}))),
                response("handled"),
            ],
        )
        failures = [e for e in events if e.event_type == "tool_failed"]
        self.assertEqual(
            [e.error_code for e in failures], ["execution_failed", "invalid_arguments"]
        )
        self.assertEqual(len([e for e in events if e.event_type == "policy_allowed"]), 1)
        self.assertEqual(result.iterations, 2)
        self.assertNotIn("PRIVATE", json.dumps([e.to_dict() for e in events]))

    def test_unknown_model_tool_name_is_not_logged_verbatim(self):
        events, _ = self.run_agent(
            create_builtin_registry(),
            [response(calls=(ToolCall("PRIVATE_UNKNOWN_TOOL", {}),)), response("handled")],
        )
        self.assertEqual(events[4].tool_name, "unregistered")
        self.assertEqual(events[5].error_code, "unknown_tool")
        self.assertNotIn("PRIVATE", json.dumps([e.to_dict() for e in events]))
