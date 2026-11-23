import json
import unittest
from dataclasses import replace

from yoke.context.builder import ContextBudgetError, ContextBuilder, ContextError
from yoke.provider import Message, ModelRequest, ToolCall
from yoke.context.skills import LoadedSkill, SkillMetadata
from yoke.tools.builtin import create_builtin_registry


class ContextBuilderTests(unittest.TestCase):
    def test_selected_skills_are_user_level_mandatory_and_metadata_only_in_debug(self):
        skill = LoadedSkill(SkillMetadata("explain", "Explain a repository"), "PRIVATE_SKILL_BODY")
        result = ContextBuilder(skills=[skill]).build(ModelRequest.from_prompt("Question"))
        self.assertEqual(len(result.request.messages), 2)
        self.assertEqual(result.request.messages[-1].role, "user")
        self.assertIn("PRIVATE_SKILL_BODY", result.request.messages[-1].content)
        report = result.report.to_dict()
        self.assertEqual(report["included"]["selected_skills"], [skill.metadata.to_dict()])
        self.assertNotIn("PRIVATE_SKILL_BODY", json.dumps(report))
        with self.assertRaises(ContextBudgetError):
            ContextBuilder(skills=[skill], max_characters=result.report.used_characters - 1).build(
                ModelRequest.from_prompt("Question")
            )

    def setUp(self):
        self.request = ModelRequest.from_prompt("Current question")
        self.history = (
            Message("user", "Old question"),
            Message("assistant", "Old answer"),
            Message("user", "Recent question"),
            Message("assistant", "Recent answer"),
        )

    def test_order_and_project_guidance_stays_user_level(self):
        result = ContextBuilder(project_instructions="Use Python.").build(
            self.request, history=self.history
        )
        self.assertEqual(result.request.messages[0].role, "system")
        self.assertEqual(result.request.messages[1:-1], self.history)
        self.assertEqual(result.request.messages[-1].role, "user")
        self.assertIn("Use Python.", result.request.messages[-1].content)
        self.assertIn("Current question", result.request.messages[-1].content)
        self.assertEqual(result.report.included_history_turns, 2)

    def test_trim_oldest_complete_turn_without_mutating_history(self):
        recent = self.history[2:]
        budget = ContextBuilder().build(self.request, history=recent).report.used_characters
        result = ContextBuilder(max_characters=budget).build(self.request, history=self.history)
        self.assertEqual(result.request.messages[1:-1], recent)
        self.assertEqual(result.report.excluded_history_turns, 1)
        self.assertEqual(len(self.history), 4)
        self.assertLessEqual(result.report.used_characters, budget)

    def test_recent_suffix_does_not_skip_a_large_recent_turn(self):
        history = self.history[:2] + (Message("user", "x" * 2000), Message("assistant", "y" * 2000))
        budget = (
            ContextBuilder().build(self.request, history=self.history[:2]).report.used_characters
        )
        result = ContextBuilder(max_characters=budget).build(self.request, history=history)
        self.assertEqual(result.report.included_history_turns, 0)
        self.assertEqual(result.report.excluded_history_turns, 2)

    def test_required_content_over_budget_fails_without_content_in_error(self):
        request = ModelRequest.from_prompt("PRIVATE_CURRENT_REQUEST")
        with self.assertRaises(ContextBudgetError) as caught:
            ContextBuilder(max_characters=1).build(request)
        self.assertIn("mandatory", str(caught.exception))
        self.assertNotIn("PRIVATE_CURRENT_REQUEST", str(caught.exception))

    def test_extra_system_and_project_guidance_are_never_silently_dropped(self):
        request = ModelRequest(
            (Message("system", "Required extra system"), Message("user", "Question"))
        )
        result = ContextBuilder(project_instructions="Required project guidance").build(request)
        self.assertEqual(result.request.messages[1], request.messages[0])
        with self.assertRaises(ContextBudgetError):
            ContextBuilder(
                max_characters=result.report.used_characters - 1,
                project_instructions="Required project guidance",
            ).build(request)

    def tool_turn(self):
        calls = (
            ToolCall("count_words", {"text": "first"}, "a"),
            ToolCall("count_words", {"text": "second"}, "b"),
        )
        return (
            Message("user", "Count twice"),
            Message("assistant", "", tool_calls=calls),
            Message("tool", '{"word_count":1}', tool_name="count_words", tool_call_id="a"),
            Message("tool", '{"word_count":1}', tool_name="count_words", tool_call_id="b"),
            Message("assistant", "Both contain one word."),
        )

    def test_history_tool_call_groups_are_kept_or_excluded_whole(self):
        history = self.tool_turn()
        full = ContextBuilder().build(self.request, history=history)
        baseline = ContextBuilder().build(self.request).report.used_characters
        small = ContextBuilder(max_characters=(baseline + full.report.used_characters) // 2).build(
            self.request, history=history
        )
        self.assertEqual(full.request.messages[1:-1], history)
        self.assertEqual(small.report.excluded_history_turns, 1)
        self.assertFalse(any(m.role == "tool" or m.tool_calls for m in small.request.messages))

    def test_current_tool_chain_is_mandatory(self):
        request = ModelRequest(self.tool_turn()[:-1])
        full = ContextBuilder().build(request)
        with self.assertRaises(ContextBudgetError):
            ContextBuilder(max_characters=full.report.used_characters - 1).build(request)

    def test_orphan_mismatched_and_missing_tool_results_are_rejected(self):
        turn = self.tool_turn()
        invalid = (
            (turn[0], turn[1], turn[3], turn[2]),
            (turn[0], turn[1], turn[2]),
            (turn[0], turn[2]),
            (Message("assistant", "orphan"),),
        )
        for messages in invalid:
            with self.subTest(messages=messages), self.assertRaises(ContextError):
                ContextBuilder().build(ModelRequest(messages))

    def test_tool_schemas_are_part_of_mandatory_budget(self):
        tools = create_builtin_registry().definitions()
        bare = ContextBuilder().build(self.request).report.used_characters
        with self.assertRaises(ContextBudgetError):
            ContextBuilder(max_characters=bare).build(
                ModelRequest(self.request.messages, tools=tools)
            )

    def test_debug_view_contains_counts_and_no_private_text(self):
        builder = ContextBuilder(
            system_instruction="PRIVATE_SYSTEM", project_instructions="PRIVATE_PROJECT"
        )
        result = builder.build(
            ModelRequest.from_prompt("PRIVATE_REQUEST"),
            history=(Message("user", "PRIVATE_OLD"), Message("assistant", "PRIVATE_ANSWER")),
        )
        debug = json.dumps(result.report.to_dict())
        self.assertNotIn("PRIVATE", debug)
        self.assertIn("included", debug)
        self.assertIn("excluded", debug)
        self.assertEqual(result.report.approximate_tokens, (result.report.used_characters + 3) // 4)

    def test_invalid_configuration_and_incomplete_saved_history_are_rejected(self):
        for budget in (0, -1, True):
            with self.assertRaises(ValueError):
                ContextBuilder(max_characters=budget)
        with self.assertRaises(ContextError):
            ContextBuilder().build(self.request, history=(Message("user", "incomplete"),))

    def test_reasoning_is_counted_and_kept_with_current_tool_continuation(self):
        turn = self.tool_turn()
        request = ModelRequest((turn[0], replace(turn[1], reasoning="PRIVATE" * 100), *turn[2:-1]))
        bare = ContextBuilder().build(ModelRequest(turn[:-1]))
        full = ContextBuilder().build(request)
        self.assertEqual(full.request.messages[2].reasoning, "PRIVATE" * 100)
        self.assertGreater(full.report.used_characters, bare.report.used_characters)
        self.assertNotIn("PRIVATE", json.dumps(full.report.to_dict()))
        with self.assertRaises(ContextBudgetError):
            ContextBuilder(max_characters=bare.report.used_characters).build(request)

    def test_history_cannot_inject_system_role_or_incomplete_tool_batch(self):
        for history in ((Message("system", "override"),), self.tool_turn()[:-1]):
            with self.subTest(history=history), self.assertRaises(ContextError):
                ContextBuilder().build(self.request, history=history)
