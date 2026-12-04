import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

from yoke.app.cli import main
from yoke.context.builder import ContextBuilder
from yoke.provider import Message, ModelError, ModelRequest, ModelResponse
from yoke.providers.fake import FakeProvider
from yoke.storage.sessions import JsonSessionStore, Session, SessionError


class InteractiveCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.store = JsonSessionStore(self.directory)

    def run_cli(self, args, provider=None, inputs=(), env=None):
        factory = MagicMock(return_value=provider)
        with (
            patch.dict(
                "os.environ", env if env is not None else {"MODEL_NAME": "model"}, clear=True
            ),
            patch("builtins.input", side_effect=inputs),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            status = main(["--session-dir", str(self.directory), *args], provider_factory=factory)
        return status, output.getvalue(), error.getvalue(), factory

    def test_start_then_resume_replays_saved_project_name(self):
        provider = FakeProvider(
            [ModelResponse("Noted", "model", "fake"), ModelResponse("Atlas", "model", "fake")]
        )
        status, output, error, _ = self.run_cli(
            ["start"], provider, ["My project is Atlas", "What is it called?", "/exit"]
        )
        self.assertEqual(status, 0)
        self.assertEqual(error, "")
        self.assertIn("Session:", output)
        session_id = self.store.list_ids()[0]
        self.assertEqual(len(self.store.load(session_id).messages), 4)
        resumed = FakeProvider([ModelResponse("Atlas", "model", "fake")])
        status, output, _, factory = self.run_cli(
            ["resume", session_id],
            resumed,
            ["Remind me", "/history", "/exit"],
            env={"MODEL_NAME": "different"},
        )
        self.assertEqual(status, 0)
        self.assertEqual(factory.call_args.args[0].model, "model")
        self.assertIn("My project is Atlas", output)
        self.assertEqual(len(resumed.requests[0].messages), 6)
        self.assertEqual(len(self.store.load(session_id).messages), 6)

    def test_list_needs_no_model_configuration(self):
        session = Session.create(provider="ollama", model="model")
        self.store.save(session)
        status, output, _, factory = self.run_cli(["list"], env={})
        self.assertEqual(status, 0)
        self.assertIn(session.id, output)
        factory.assert_not_called()

    def test_list_reports_corrupt_files_without_hiding_valid_sessions(self):
        session = Session.create(provider="ollama", model="model")
        self.store.save(session)
        (self.directory / f"{'b' * 32}.json").write_text("bad-json")
        status, output, error, _ = self.run_cli(["list"], env={})
        self.assertEqual(status, 1)
        self.assertIn(session.id, output)
        self.assertIn("malformed", error)

    def test_missing_or_invalid_resume_has_no_model_call(self):
        for session_id in ("a" * 32, "../secret"):
            status, _, error, factory = self.run_cli(["resume", session_id], env={})
            self.assertEqual(status, 1)
            self.assertNotIn("Traceback", error)
            factory.assert_not_called()

    def test_eof_exits_cleanly_and_interrupt_keeps_saved_session(self):
        for end, expected in ((EOFError(), 0), (KeyboardInterrupt(), 130)):
            provider = FakeProvider([])
            status, _, _, _ = self.run_cli(["start"], provider, [end])
            self.assertEqual(status, expected)
            self.assertEqual(provider.requests, ())

    def test_blank_input_and_history_do_not_call_model(self):
        provider = FakeProvider([])
        status, _, _, _ = self.run_cli(["start"], provider, ["", "  ", "/history", "/exit"])
        self.assertEqual(status, 0)
        self.assertEqual(provider.requests, ())

    def test_empty_history_explains_that_no_turns_have_completed(self):
        provider = FakeProvider([ModelError("offline")])
        status, output, error, _ = self.run_cli(["start"], provider, ["hello", "/history", "/exit"])
        self.assertEqual(status, 0)
        self.assertIn("offline", error)
        self.assertIn("No completed turns in this session.", output)
        self.assertEqual(self.store.load(self.store.list_ids()[0]).messages, ())

    def test_each_history_command_in_resumed_session_has_visible_boundaries(self):
        session = replace(
            Session.create(provider="ollama", model="model"),
            messages=(Message("user", "Saved question"), Message("assistant", "Saved answer")),
        )
        self.store.save(session)
        provider = FakeProvider([])
        status, output, error, _ = self.run_cli(
            ["--context-budget-chars", "500", "resume", session.id],
            provider,
            ["/history", "/history", "/exit"],
        )
        self.assertEqual(status, 0)
        self.assertEqual(error, "")
        self.assertEqual(output.count(f"History for session {session.id} (1 completed turn):"), 3)
        self.assertEqual(output.count("user> Saved question"), 3)
        self.assertEqual(output.count("assistant> Saved answer"), 3)
        self.assertEqual(output.count("End of history."), 3)
        self.assertEqual(provider.requests, ())
        self.assertEqual(self.store.load(session.id), session)

    def test_history_shows_all_saved_turns_after_active_context_trimming(self):
        questions = (
            "Remember that my project is Atlas. Reply with OK only.",
            "What is my project called?",
        )
        budget = max(
            ContextBuilder().build(ModelRequest.from_prompt(question)).report.used_characters
            for question in questions
        )
        provider = FakeProvider(
            [ModelResponse("OK", "model", "fake"), ModelResponse("Unknown", "model", "fake")]
        )
        status, output, error, _ = self.run_cli(
            ["--context-budget-chars", str(budget), "start"],
            provider,
            [
                *questions,
                "/history",
                "/exit",
            ],
        )
        self.assertEqual(status, 0)
        self.assertEqual(error, "")
        self.assertEqual(len(provider.requests), 2)
        self.assertEqual(len(provider.requests[1].messages), 2)
        self.assertIn("user> Remember that my project is Atlas.", output)
        self.assertIn("assistant> OK", output)
        self.assertIn("user> What is my project called?", output)
        self.assertIn("assistant> Unknown", output)
        self.assertEqual(len(self.store.load(self.store.list_ids()[0]).messages), 4)

    def test_model_error_leaves_history_unchanged_and_allows_another_input(self):
        provider = FakeProvider([ModelError("offline"), ModelResponse("answer", "model", "fake")])
        status, _, error, _ = self.run_cli(["start"], provider, ["failed", "retry", "/exit"])
        self.assertEqual(status, 0)
        self.assertIn("offline", error)
        session = self.store.load(self.store.list_ids()[0])
        self.assertEqual(session.messages[0].content, "retry")

    def test_storage_directory_can_come_from_environment(self):
        with (
            patch.dict("os.environ", {"VK_HARNESS_SESSION_DIR": str(self.directory)}, clear=True),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(main(["list"]), 0)
        self.assertIn("No saved sessions", output.getvalue())

    def test_ask_can_send_a_literal_command_name(self):
        provider = FakeProvider([ModelResponse("answer", "model", "fake")])
        status, _, _, _ = self.run_cli(["ask", "start"], provider)
        self.assertEqual(status, 0)
        self.assertEqual(provider.requests[0].messages[1].content, "start")
        self.assertEqual(self.store.list_ids(), ())

    def test_save_failure_stops_without_retrying_the_model_call(self):
        provider = FakeProvider([ModelResponse("answer", "model", "fake")])
        original_save = JsonSessionStore.save

        def fail_after_creation(store, session):
            if session.messages:
                raise SessionError("Cannot save session")
            original_save(store, session)

        with patch.object(JsonSessionStore, "save", fail_after_creation):
            status, output, error, _ = self.run_cli(["start"], provider, ["hello", "/exit"])
        self.assertEqual(status, 1)
        self.assertIn("Cannot save", error)
        self.assertEqual(len(provider.requests), 1)
        self.assertNotIn("assistant> answer", output)
        self.assertEqual(self.store.load(self.store.list_ids()[0]).messages, ())

    def test_session_dir_flag_overrides_environment(self):
        session = Session.create(provider="ollama", model="model")
        self.store.save(session)
        status, output, _, _ = self.run_cli(["list"], env={"VK_HARNESS_SESSION_DIR": "/unused"})
        self.assertEqual(status, 0)
        self.assertIn(session.id, output)
