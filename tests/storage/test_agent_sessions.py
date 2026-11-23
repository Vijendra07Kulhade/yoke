import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from yoke.app.cli import main
from yoke.runtime.conversation import Conversation
from yoke.provider import ModelResponse, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.runtime.runner import RunStatus
from yoke.storage.sessions import JsonSessionStore, Session
from yoke.storage.sessions import SessionError
from yoke.tools.builtin import create_builtin_registry


class AgentSessionTests(unittest.TestCase):
    def test_rebalanced_feedback_saves_complete_original_tool_outcomes(self):
        workspace = self.root / "workspace"
        workspace.mkdir()
        (workspace / "first.txt").write_text("a" * 10000)
        (workspace / "second.txt").write_text("b" * 13000)
        calls = (
            ToolCall("read_file", {"path": "first.txt"}, "first"),
            ToolCall("read_file", {"path": "second.txt"}, "second"),
            ToolCall("count_words", {"text": "one two"}, "count"),
        )
        provider = FakeProvider(
            [
                *(ModelResponse("", "m", "p", tool_calls=(call,)) for call in calls),
                ModelResponse("done", "m", "p"),
            ]
        )
        conversation = Conversation(
            self.session,
            provider,
            self.store,
            registry=create_builtin_registry(workspace_root=workspace),
        )
        self.assertEqual(conversation.send("Inspect both files.").status, RunStatus.COMPLETED)
        loaded = self.store.load(self.session.id)
        self.assertEqual(len(loaded.turns), 1)
        self.assertEqual(loaded.turns[0].tool_results[0].data["content"], "a" * 10000)
        self.assertEqual(loaded.turns[0].tool_results[1].data["content"], "b" * 13000)
        feedback = [
            json.loads(message.content) for message in loaded.messages if message.role == "tool"
        ]
        self.assertTrue(feedback[0]["projection"]["truncated"])
        self.assertTrue(feedback[1]["projection"]["truncated"])
        self.assertEqual(feedback[2]["data"], {"word_count": 2})

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = JsonSessionStore(self.root / "sessions")
        self.session = Session.create(provider="fake", model="m")
        self.store.save(self.session)

    def test_tool_turn_roundtrip_and_resume_without_reexecution(self):
        registry = create_builtin_registry()
        provider = FakeProvider(
            [
                ModelResponse(
                    "",
                    "m",
                    "p",
                    tool_calls=(ToolCall("count_words", {"text": "one two"}, "id"),),
                    reasoning="PRIVATE_REASONING",
                ),
                ModelResponse("two", "m", "p"),
            ]
        )
        conversation = Conversation(self.session, provider, self.store, registry=registry)
        self.assertEqual(conversation.send("count").status, RunStatus.COMPLETED)
        loaded = self.store.load(self.session.id)
        self.assertEqual(
            [m.role for m in loaded.messages], ["user", "assistant", "tool", "assistant"]
        )
        payload = (self.store.directory / (self.session.id + ".json")).read_text()
        self.assertNotIn("PRIVATE_REASONING", payload)
        self.assertEqual(json.loads(payload)["version"], 2)
        resumed = FakeProvider([ModelResponse("again", "m", "p")])
        with patch.object(registry, "execute", wraps=registry.execute) as execute:
            Conversation(loaded, resumed, self.store, registry=registry).send("what was the count?")
        execute.assert_not_called()
        self.assertEqual(resumed.requests[0].messages[1:5], loaded.messages)
        self.assertEqual(len(self.store.load(loaded.id).turns), 2)

    def test_v1_load_does_not_rewrite_then_successful_save_upgrades(self):
        path = self.store.directory / (self.session.id + ".json")
        original = json.dumps(
            {
                "version": 1,
                "id": self.session.id,
                "provider": "fake",
                "model": "m",
                "messages": [
                    {"role": "user", "content": "old"},
                    {"role": "assistant", "content": "answer"},
                ],
            }
        )
        path.write_text(original)
        loaded = self.store.load(self.session.id)
        self.assertEqual(path.read_text(), original)
        self.assertIsNone(loaded.turns[0].finish_reason)
        Conversation(loaded, FakeProvider([ModelResponse("new", "m", "p")]), self.store).send(
            "next"
        )
        upgraded = json.loads(path.read_text())
        self.assertEqual(upgraded["version"], 2)
        self.assertEqual(len(upgraded["turns"]), 2)

    def test_replay_requires_opt_in_before_provider_is_created(self):
        provider = FakeProvider(
            [
                ModelResponse("", "m", "p", tool_calls=(ToolCall("count_words", {"text": "one"}),)),
                ModelResponse("one", "m", "p"),
            ]
        )
        Conversation(self.session, provider, self.store, registry=create_builtin_registry()).send(
            "count"
        )
        factory = MagicMock()
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as error:
            status = main(
                ["--session-dir", str(self.store.directory), "resume", self.session.id],
                provider_factory=factory,
            )
        self.assertEqual(status, 1)
        self.assertIn("--tools", error.getvalue())
        factory.assert_not_called()

    def test_unknown_tool_failure_is_replayable(self):
        provider = FakeProvider(
            [
                ModelResponse("", "m", "p", tool_calls=(ToolCall("missing", {}),)),
                ModelResponse("handled", "m", "p"),
            ]
        )
        conversation = Conversation(
            self.session, provider, self.store, registry=create_builtin_registry()
        )
        self.assertEqual(conversation.send("try").status, RunStatus.COMPLETED)
        loaded = self.store.load(self.session.id)
        result = Conversation(
            loaded,
            FakeProvider([ModelResponse("ok", "m", "p")]),
            self.store,
            registry=create_builtin_registry(),
        ).send("again")
        self.assertEqual(result.status, RunStatus.COMPLETED)

    def test_post_replace_failure_reports_uncertainty_and_requires_reload(self):
        conversation = Conversation(
            self.session, FakeProvider([ModelResponse("new", "m", "p")]), self.store
        )
        with patch.object(self.store, "_sync_directory", side_effect=OSError("disk failure")):
            with self.assertRaises(SessionError) as caught:
                conversation.send("hello")
        self.assertEqual(caught.exception.code, "session_durability")
        self.assertEqual(conversation.session.messages, ())
        with self.assertRaisesRegex(SessionError, "Reload"):
            self.store.save(self.session)
        loaded = self.store.load(self.session.id)
        self.assertEqual(loaded.messages[-1].content, "new")
        self.store.save(loaded)

    def test_oversized_snapshot_does_not_replace_prior_file(self):
        path = self.store.directory / (self.session.id + ".json")
        original = path.read_bytes()
        small = JsonSessionStore(self.store.directory, max_bytes=200)
        conversation = Conversation(
            self.session, FakeProvider([ModelResponse("large" * 100, "m", "p")]), small
        )
        with self.assertRaisesRegex(SessionError, "byte limit"):
            conversation.send("hello")
        self.assertEqual(path.read_bytes(), original)

    def test_mismatched_tool_feedback_is_not_loaded_or_overwritten(self):
        provider = FakeProvider(
            [
                ModelResponse(
                    "", "m", "p", tool_calls=(ToolCall("count_words", {"text": "one"}, "id"),)
                ),
                ModelResponse("one", "m", "p"),
            ]
        )
        Conversation(self.session, provider, self.store, registry=create_builtin_registry()).send(
            "count"
        )
        path = self.store.directory / (self.session.id + ".json")
        payload = json.loads(path.read_text())
        payload["turns"][0]["messages"][2]["tool_call_id"] = "different"
        path.write_text(json.dumps(payload))
        original = path.read_bytes()
        with self.assertRaises(SessionError):
            self.store.load(self.session.id)
        with self.assertRaises(SessionError):
            self.store.save(self.session)
        self.assertEqual(path.read_bytes(), original)

    def test_interactive_tool_mode_preserves_payload_privacy_and_one_completed_turn(self):
        workspace = self.root / "workspace"
        workspace.mkdir()
        (workspace / "README.md").write_text("PRIVATE_FILE_TEXT")
        provider = FakeProvider(
            [
                ModelResponse(
                    "", "m", "p", tool_calls=(ToolCall("read_file", {"path": "README.md"}),)
                ),
                ModelResponse("done", "m", "p"),
            ]
        )
        with (
            patch.dict("os.environ", {"MODEL_NAME": "m"}, clear=True),
            patch("builtins.input", side_effect=["read", "/history", "/exit"]),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            status = main(
                [
                    "start",
                    "--tools",
                    "--workspace-root",
                    str(workspace),
                    "--session-dir",
                    str(self.store.directory),
                ],
                provider_factory=lambda _: provider,
            )
        self.assertEqual(status, 0)
        self.assertNotIn("PRIVATE_FILE_TEXT", output.getvalue() + error.getvalue())
        self.assertIn("1 completed turn", output.getvalue())
        self.assertIn("read_file", error.getvalue())

    def test_current_registry_must_match_saved_known_tools(self):
        registry = create_builtin_registry()
        provider = FakeProvider(
            [
                ModelResponse("", "m", "p", tool_calls=(ToolCall("count_words", {"text": "one"}),)),
                ModelResponse("one", "m", "p"),
            ]
        )
        Conversation(self.session, provider, self.store, registry=registry).send("count")
        from yoke.tools.registry import ToolRegistry

        with self.assertRaisesRegex(SessionError, "incompatible"):
            Conversation(
                self.store.load(self.session.id),
                FakeProvider([]),
                self.store,
                registry=ToolRegistry(),
            )
