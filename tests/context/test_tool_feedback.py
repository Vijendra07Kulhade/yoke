import json
import tempfile
import unittest
from pathlib import Path

from yoke.provider import Message, ModelRequest, ModelResponse, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.runtime.runner import RunStatus, TurnRunner
from yoke.tools.builtin import create_builtin_registry
from yoke.tools.registry import ToolDefinition, ToolRegistry


class ToolFeedbackTests(unittest.TestCase):
    def test_preexisting_feedback_is_not_rewritten_without_original_outcomes(self):
        old_call = ToolCall("count_words", {"text": "old"}, "old")
        old_feedback = Message(
            "tool",
            '{ "tool": "count_words", "success": true, "data": {"word_count": 1}, "error": null }',
            tool_name="count_words",
            tool_call_id="old",
        )
        request = ModelRequest(
            (
                Message("user", "old"),
                Message("assistant", "", tool_calls=(old_call,)),
                old_feedback,
                Message("assistant", "one"),
                Message("user", "new"),
            )
        )
        provider = FakeProvider(
            [
                ModelResponse(
                    "", "m", "p", tool_calls=(ToolCall("count_words", {"text": "one"}, "first"),)
                ),
                ModelResponse(
                    "",
                    "m",
                    "p",
                    tool_calls=(ToolCall("count_words", {"text": "one two"}, "second"),),
                ),
                ModelResponse("done", "m", "p"),
            ]
        )
        result = TurnRunner(provider, create_builtin_registry()).run(request)
        self.assertEqual(result.status, RunStatus.COMPLETED)
        self.assertEqual(len(result.tool_results), 2)
        self.assertEqual(
            [m for m in provider.requests[-1].messages if m.role == "tool"][0], old_feedback
        )

    def test_oversized_new_call_still_fails_before_its_handler_runs(self):
        calls = (
            ToolCall("count_words", {"text": "one"}, "first"),
            ToolCall("count_words", {"text": "x" * 13000}, "too-large"),
        )
        provider = FakeProvider([ModelResponse("", "m", "p", tool_calls=(call,)) for call in calls])
        executed = []
        result = TurnRunner(
            provider, create_builtin_registry(), on_tool_result=executed.append
        ).run(ModelRequest.from_prompt("count words"))
        self.assertEqual(result.status, RunStatus.FAILED)
        self.assertEqual(result.error_code, "context_budget")
        self.assertEqual(len(executed), 1)
        self.assertEqual(executed[0].data, {"word_count": 1})
        self.assertIn("--context-budget-chars", str(result.error))

    def test_later_tool_batches_rebalance_earlier_file_feedback(self):
        for combined_reads in (False, True):
            with (
                self.subTest(combined_reads=combined_reads),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = Path(directory)
                (root / "first.py").write_text("a" * 3500)
                (root / "second.py").write_text("b" * 13000)
                list_call = ToolCall("list_files", {"path": "."}, "listing")
                reads = (
                    ToolCall("read_file", {"path": "first.py"}, "first"),
                    ToolCall("read_file", {"path": "second.py"}, "second"),
                )
                count_call = ToolCall("count_words", {"text": "one two"}, "count")
                replies = [ModelResponse("", "m", "p", tool_calls=(list_call,))]
                if combined_reads:
                    replies.append(ModelResponse("", "m", "p", tool_calls=reads))
                else:
                    replies.extend(
                        ModelResponse("", "m", "p", tool_calls=(call,)) for call in reads
                    )
                replies.extend(
                    [
                        ModelResponse(
                            "I have inspected both files.",
                            "m",
                            "p",
                            tool_calls=(count_call,),
                            reasoning="Preserve this continuation metadata.",
                        ),
                        ModelResponse("done", "m", "p"),
                    ]
                )
                provider = FakeProvider(replies)
                reports, executed = [], []
                result = TurnRunner(
                    provider,
                    create_builtin_registry(workspace_root=root),
                    on_context=reports.append,
                    on_tool_result=executed.append,
                ).run(ModelRequest.from_prompt("Inspect the project and count words."))
                self.assertEqual(result.status, RunStatus.COMPLETED)
                self.assertEqual(
                    [outcome.tool for outcome in executed],
                    ["list_files", "read_file", "read_file", "count_words"],
                )
                self.assertTrue(all(outcome.success for outcome in result.tool_results))
                self.assertEqual(result.tool_results[1].data["content"], "a" * 3500)
                self.assertEqual(result.tool_results[2].data["content"], "b" * 13000)
                self.assertTrue(all(report.used_characters <= 12000 for report in reports))
                tools = [
                    message for message in provider.requests[-1].messages if message.role == "tool"
                ]
                self.assertEqual(
                    [message.tool_call_id for message in tools],
                    ["listing", "first", "second", "count"],
                )
                self.assertEqual(json.loads(tools[-1].content)["data"], {"word_count": 2})
                self.assertTrue(json.loads(tools[2].content)["projection"]["truncated"])
                self.assertTrue(
                    any(
                        message.reasoning == "Preserve this continuation metadata."
                        for message in provider.requests[-1].messages
                    )
                )

    def test_13000_byte_read_reaches_final_answer_under_default_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "big.txt").write_text("x" * 13000)
            provider = FakeProvider(
                [
                    ModelResponse(
                        "", "m", "p", tool_calls=(ToolCall("read_file", {"path": "big.txt"}),)
                    ),
                    ModelResponse("done", "m", "p"),
                ]
            )
            reports = []
            result = TurnRunner(
                provider, create_builtin_registry(workspace_root=root), on_context=reports.append
            ).run(ModelRequest.from_prompt("Read big.txt"))
            self.assertEqual(result.status, RunStatus.COMPLETED)
            self.assertTrue(result.tool_results[0].success)
            self.assertEqual(len(result.tool_results[0].data["content"]), 13000)
            self.assertTrue(all(report.used_characters <= 12000 for report in reports))
            feedback = json.loads(provider.requests[1].messages[-1].content)
            self.assertTrue(feedback["projection"]["truncated"])
            self.assertTrue(feedback["projection"]["partial_line"])
            self.assertIsNone(feedback["data"]["next_line"])

    def test_aggregate_batch_budget_handles_unicode_and_escaping(self):
        registry = ToolRegistry()
        registry.register(
            ToolDefinition("large", "Produce large JSON"), lambda: {"text": 'é"\\' * 5000}
        )
        calls = tuple(ToolCall("large", {}, call_id=str(index)) for index in range(8))
        provider = FakeProvider(
            [ModelResponse("", "m", "p", tool_calls=calls), ModelResponse("done", "m", "p")]
        )
        reports = []
        result = TurnRunner(provider, registry, on_context=reports.append).run(
            ModelRequest.from_prompt("hi")
        )
        self.assertEqual(result.status, RunStatus.COMPLETED)
        messages = [m for m in provider.requests[1].messages if m.role == "tool"]
        self.assertEqual([message.tool_call_id for message in messages], [str(i) for i in range(8)])
        self.assertTrue(
            all(
                json.loads(message.content)["error"]["code"] == "output_too_large"
                for message in messages
            )
        )
        self.assertTrue(all(report.used_characters <= 12000 for report in reports))
        self.assertTrue(all(outcome.success for outcome in result.tool_results))

    def test_page_ranges_reconstruct_unicode_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = "é\n\nthree\nlast"
            (root / "source.txt").write_text(original)
            registry = create_builtin_registry(workspace_root=root)
            first = registry.execute("read_file", {"path": "source.txt", "max_lines": 2})
            self.assertTrue(first.success)
            self.assertEqual(first.data["next_line"], 3)
            second = registry.execute(
                "read_file", {"path": "source.txt", "start_line": 3, "max_lines": 2}
            )
            self.assertEqual(first.data["content"] + second.data["content"], original)
            self.assertTrue(second.data["eof"])
            for invalid in (True, 0, -1, "2"):
                self.assertEqual(
                    registry.execute(
                        "read_file", {"path": "source.txt", "max_lines": invalid}
                    ).error.code,
                    "invalid_arguments",
                )
