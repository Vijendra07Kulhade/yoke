import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from examples.integrated_session import SAMPLE_WORKSPACE, evaluate, scripted_provider
from yoke.app.config import Settings
from yoke.context.builder import ContextBuilder
from yoke.runtime.conversation import Conversation
from yoke.storage.event_store import JsonEventStore
from yoke.context.instructions import load_project_instructions
from yoke.security.policy import ToolPolicy
from yoke.provider import ModelResponse, ModelUnavailableError, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.storage.sessions import JsonSessionStore
from yoke.context.skills import SkillRegistry
from yoke.tools.workspace import WorkspaceFiles


class Lesson10IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name)
        self.settings = Settings("scripted", provider="fake")

    def evaluate(self, provider, **options):
        return evaluate(SAMPLE_WORKSPACE, self.output, self.settings, provider=provider, **options)

    def test_complete_exercise_uses_real_reads_guidance_events_and_saved_turn(self):
        provider = scripted_provider()
        with patch("yoke.providers.transport.HTTPConnection") as network:
            report = self.evaluate(provider)
        network.assert_not_called()
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["model_calls"], 3)
        self.assertEqual(
            [tool["tool"] for tool in report["tools"]], ["list_files", "read_file", "read_file"]
        )
        self.assertTrue(all(tool["success"] for tool in report["tools"]))
        self.assertEqual(report["inspected_files"], ["README.md", "hello.py"])
        self.assertEqual(report["denied_calls"], 0)
        self.assertEqual(report["failures"], [])
        self.assertEqual(report["saved_turns"], 1)
        self.assertTrue(report["configured_guidance"]["project"])
        self.assertEqual(
            report["configured_guidance"]["selected_skills"][0]["name"], "repository-explainer"
        )
        tool_messages = [
            message for message in provider.requests[-1].messages if message.role == "tool"
        ]
        contents = [json.loads(message.content)["data"] for message in tool_messages]
        self.assertEqual(contents[1]["content"], (SAMPLE_WORKSPACE / "README.md").read_text())
        self.assertEqual(contents[2]["content"], (SAMPLE_WORKSPACE / "hello.py").read_text())
        for request in provider.requests:
            self.assertEqual(sum(message.role == "system" for message in request.messages), 1)
            self.assertIn("# Project Atlas guidance", request.messages[1].content)
            self.assertEqual(request.messages[1].content.count("# Repository explainer"), 1)
        saved = JsonSessionStore(self.output / "sessions").load(report["session_id"])
        self.assertEqual([message.role for message in saved.messages], ["user", "assistant"])
        self.assertFalse(any(message.tool_calls or message.reasoning for message in saved.messages))
        events = JsonEventStore(self.output / "events").read(report["session_id"])
        self.assertEqual(events[-1].event_type, "session_finished")
        self.assertTrue(all(event.session_id == saved.id for event in events))
        self.assertNotIn("# Repository explainer", Path(report["event_file"]).read_text())
        self.assertEqual(report["usage"]["responses"], 3)

    def test_denied_read_is_reported_and_cannot_return_outside_content(self):
        provider = FakeProvider(
            [
                ModelResponse(
                    "",
                    "scripted",
                    "fake",
                    tool_calls=(ToolCall("read_file", {"path": "../outside.txt"}),),
                ),
                ModelResponse("The requested read was denied.", "scripted", "fake"),
            ]
        )
        report = self.evaluate(provider)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["denied_calls"], 1)
        self.assertFalse(report["tools"][0]["success"])
        self.assertEqual(report["tools"][0]["error_code"], "policy_denied")
        self.assertIsNone(json.loads(provider.requests[-1].messages[-1].content)["data"])

    def test_failed_model_saves_no_partial_turn_and_records_failure(self):
        report = self.evaluate(FakeProvider([ModelUnavailableError("PRIVATE_ERROR_DETAIL")]))
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error_code"], "provider_unavailable")
        self.assertEqual(report["saved_turns"], 0)
        self.assertEqual(report["model_calls"], 1)
        self.assertNotIn("PRIVATE", json.dumps(report))
        self.assertEqual(
            JsonEventStore(self.output / "events").read(report["trace_id"])[-1].event_type,
            "session_failed",
        )

    def test_iteration_limit_does_not_dispatch_last_batch_or_save_partial_turn(self):
        report = self.evaluate(scripted_provider(), max_iterations=1)
        self.assertEqual(report["error_code"], "iteration_limit")
        self.assertEqual(report["tools"], [])
        self.assertEqual(report["saved_turns"], 0)

    def test_restart_loads_transcript_and_rebuilds_guidance_with_a_fresh_provider(self):
        report = self.evaluate(scripted_provider())
        store = JsonSessionStore(self.output / "sessions")
        loaded = store.load(report["session_id"])
        files = WorkspaceFiles(ToolPolicy(SAMPLE_WORKSPACE))
        builder = ContextBuilder(
            project_instructions=load_project_instructions(files),
            skills=SkillRegistry(files).select(["repository-explainer"]),
        )
        provider = FakeProvider([ModelResponse("A greeting function.", "scripted", "fake")])
        conversation = Conversation(loaded, provider, store, context_builder=builder)
        conversation.send("What source did you inspect?")
        self.assertEqual(provider.requests[0].messages[1:3], loaded.messages)
        self.assertIn("# Repository explainer", provider.requests[0].messages[-1].content)
        self.assertFalse(any(message.role == "tool" for message in provider.requests[0].messages))
        self.assertEqual(len(store.load(loaded.id).messages), 4)
