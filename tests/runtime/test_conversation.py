import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from yoke.context.builder import DEFAULT_SYSTEM_INSTRUCTION, ContextBuilder
from yoke.runtime.conversation import Conversation
from yoke.provider import Message, ModelError, ModelRequest, ModelResponse, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.runtime.runner import RunStatus
from yoke.storage.sessions import JsonSessionStore, Session, SessionError


class ConversationTests(unittest.TestCase):
    def test_trimmed_input_preserves_full_history_on_disk_and_resume(self):
        history = (Message("user", "old " * 1000), Message("assistant", "old answer"))
        session = replace(self.session, messages=history)
        self.store.save(session)
        budget = ContextBuilder().build(ModelRequest.from_prompt("new")).report.used_characters
        provider = FakeProvider([ModelResponse("new answer", "model", "fake")])
        reports = []
        conversation = Conversation(
            self.store.load(session.id),
            provider,
            self.store,
            context_builder=ContextBuilder(max_characters=budget),
            on_context=reports.append,
        )
        conversation.send("new")
        self.assertEqual(len(provider.requests[0].messages), 2)
        self.assertEqual(reports[0].excluded_history_turns, 1)
        saved = self.store.load(session.id)
        self.assertEqual(saved.messages[:2], history)
        self.assertEqual(len(saved.messages), 4)

    def test_context_failure_does_not_call_model_or_save_partial_turn(self):
        provider = FakeProvider([])
        conversation = Conversation(
            self.session, provider, self.store, context_builder=ContextBuilder(max_characters=1)
        )
        result = conversation.send("mandatory")
        self.assertEqual(result.status, RunStatus.FAILED)
        self.assertEqual(result.error_code, "context_budget")
        self.assertEqual(provider.requests, ())
        self.assertEqual(self.store.load(self.session.id), self.session)

    def test_text_session_rejects_tool_calls_instead_of_losing_trace(self):
        response = ModelResponse(
            "", "model", "fake", tool_calls=(ToolCall("count_words", {"text": "hi"}),)
        )
        conversation = Conversation(self.session, FakeProvider([response]), self.store)
        result = conversation.send("test")
        self.assertEqual(result.status, RunStatus.FAILED)
        self.assertEqual(result.error_code, "tool_calls_disabled")
        self.assertEqual(conversation.session, self.session)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = JsonSessionStore(Path(self.temp.name))
        self.session = Session.create(provider="ollama", model="model")
        self.store.save(self.session)

    def test_follow_up_replays_prior_messages(self):
        provider = FakeProvider(
            [ModelResponse("Noted", "model", "fake"), ModelResponse("Atlas", "model", "fake")]
        )
        conversation = Conversation(self.session, provider, self.store)
        conversation.send("My project is Atlas")
        conversation.send("What is its name?")
        self.assertEqual(
            provider.requests[1].messages,
            (
                Message("system", DEFAULT_SYSTEM_INSTRUCTION),
                Message("user", "My project is Atlas"),
                Message("assistant", "Noted"),
                Message("user", "What is its name?"),
            ),
        )
        self.assertEqual(self.store.load(self.session.id), conversation.session)

    def test_resume_supplies_saved_history_to_a_fresh_provider(self):
        Conversation(
            self.session, FakeProvider([ModelResponse("Noted", "model", "fake")]), self.store
        ).send("Project Atlas")
        provider = FakeProvider([ModelResponse("Atlas", "model", "fake")])
        resumed = Conversation(self.store.load(self.session.id), provider, self.store)
        resumed.send("Which project?")
        self.assertEqual(provider.requests[0].messages[1], Message("user", "Project Atlas"))
        self.assertEqual(len(resumed.session.messages), 4)

    def test_failed_model_call_does_not_save_a_partial_turn(self):
        conversation = Conversation(self.session, FakeProvider([ModelError("offline")]), self.store)
        result = conversation.send("hello")
        self.assertEqual(result.status, RunStatus.FAILED)
        self.assertEqual(result.error_code, "model_error")
        self.assertEqual(conversation.session, self.session)
        self.assertEqual(self.store.load(self.session.id), self.session)

    def test_failed_save_does_not_commit_in_memory(self):
        conversation = Conversation(
            self.session, FakeProvider([ModelResponse("answer", "model", "fake")]), self.store
        )
        with (
            patch.object(self.store, "save", side_effect=SessionError("Cannot save session")),
            self.assertRaises(SessionError),
        ):
            conversation.send("hello")
        self.assertEqual(conversation.session, self.session)

    def test_empty_assistant_response_can_be_saved_and_replayed(self):
        provider = FakeProvider(
            [ModelResponse("", "model", "fake"), ModelResponse("next", "model", "fake")]
        )
        conversation = Conversation(self.session, provider, self.store)
        conversation.send("hello")
        conversation.send("continue")
        self.assertEqual(provider.requests[1].messages[2], Message("assistant", ""))
