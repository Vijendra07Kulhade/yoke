import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from yoke.app.cli import main
from yoke.app.memory_cli import extract_session
from yoke.app.terminal import interactive
from yoke.memory.config import Settings, bind_project, save_profile
from yoke.memory.factory import require_extra
from yoke.memory.models import MemoryScope, MemoryUnavailable, MutationResult
from yoke.memory.state import MemoryState
from yoke.security.guardrails import load_guardrails
from tests.memory.test_memory import session


class MemoryCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = MemoryState(self.root / "memory")
        self.environment = patch.dict(os.environ, {"YOKE_MEMORY_HOME": str(self.state.root)})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def cli(self, *args):
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            code = main(["memory", *args])
        return code, out.getvalue(), err.getvalue()

    def test_missing_extra_is_actionable_without_model_or_database(self):
        with patch(
            "yoke.app.memory_cli.require_extra",
            side_effect=MemoryUnavailable("Install 'yoke[mem-base]'"),
        ):
            code, _, error = self.cli("list")
        self.assertEqual(code, 1)
        self.assertIn("yoke[mem-base]", error)
        self.assertFalse(self.state.root.exists())
        with patch("importlib.util.find_spec", return_value=None):
            with self.assertRaisesRegex(MemoryUnavailable, "yoke\\[mem-base\\]"):
                require_extra()

    def test_enable_disable_never_constructs_backend(self):
        save_profile(self.state, "default", Settings())
        with (
            patch("yoke.app.memory_cli.require_extra"),
            patch("yoke.app.memory_cli.create_memory_backend") as factory,
        ):
            for action in ("enable", "disable"):
                code, _, _ = self.cli(action, "--workspace-root", str(self.root))
                self.assertEqual(code, 0)
        factory.assert_not_called()

    def test_failed_init_does_not_save_profile(self):
        with (
            patch("yoke.app.memory_cli.require_extra"),
            patch("yoke.memory.infrastructure.initialize_local"),
            patch(
                "yoke.memory.infrastructure.doctor",
                return_value={"database": "ready", "embedding_model": "offline"},
            ),
        ):
            code, _, _ = self.cli("init", "--local")
        self.assertEqual(code, 1)
        self.assertIsNone(self.state.read("profiles", "default"))

    def test_external_init_no_docker_and_lifecycle_refusal(self):
        policy = self.root / "policy.json"
        policy.write_text('{"label":"internal","remote_labels":["internal"]}')
        with (
            patch.dict(
                os.environ,
                {"YOKE_MEMORY_DATABASE_URL": "postgresql://user:SECRET@localhost/memory"},
            ),
            patch("yoke.app.memory_cli.require_extra"),
            patch("yoke.memory.infrastructure.check_database"),
            patch("yoke.memory.infrastructure.doctor", return_value={"database": "ready"}),
            patch("subprocess.run") as docker,
        ):
            code, output, error = self.cli("init", "--external", "--policy-file", str(policy))
            self.assertEqual(code, 0)
            self.assertNotIn("SECRET", output + error)
            self.assertEqual(self.cli("stop")[0], 1)
            docker.assert_not_called()

    def test_default_off_and_foreign_projects(self):
        save_profile(self.state, "default", Settings())
        bind_project(self.state, self.root, "default", enabled=True)
        with (
            patch("yoke.app.memory_cli.require_extra"),
            patch("yoke.app.memory_cli.create_memory_backend") as factory,
        ):
            code, _, _ = self.cli("list", "--workspace-root", str(self.root / "different"))
            self.assertEqual(code, 1)
        factory.assert_not_called()

    def test_explicit_extract_discloses_destinations_before_submission(self):
        save_profile(self.state, "default", Settings())
        memory = Mock()
        memory.state = self.state
        memory.scope.profile_id = "default"

        def submit(*args, **kwargs):
            self.assertIn("latest_exchange", error.getvalue())
            self.assertIn("previous_context", error.getvalue())
            return MutationResult("op", "confirmed", ())

        memory.extract.side_effect = submit
        with redirect_stderr(io.StringIO()) as error:
            extract_session(memory, session(("a", "b"), ("c", "d")), load_guardrails(None))
        self.assertEqual(memory.extract.call_count, 1)
        self.assertEqual(json.loads(error.getvalue())["turns"], 2)

    def test_only_interactive_command_extracts(self):
        conversation = Mock()
        conversation.session = session(("a", "b"))
        callback = Mock(return_value=MutationResult("op", "confirmed", ()))
        with (
            patch("builtins.input", side_effect=["/history", "/memory extract", "/exit"]),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            interactive(conversation, extract_memory=callback)
        callback.assert_called_once_with(conversation.session)
        conversation.send.assert_not_called()

    def test_cleanup_failure_preserves_completed_command(self):
        save_profile(self.state, "default", Settings())
        memory = Mock()
        memory.scope = MemoryScope("default", "project")
        memory.get.return_value = None
        memory.close.side_effect = MemoryUnavailable("secret cleanup details")
        with (
            patch("yoke.app.memory_cli.require_extra"),
            patch("yoke.app.memory_cli.open_project", return_value=memory),
        ):
            code, output, error = self.cli("show", "missing")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output), None)
        self.assertIn("cleanup failed", error)
        self.assertNotIn("secret", error)

    def test_interactive_state_error_preserves_conversation(self):
        conversation = Mock()
        conversation.session = session(("a", "b"))
        callback = Mock(side_effect=OSError("private state path"))
        with (
            patch("builtins.input", side_effect=["/memory extract", "/exit"]),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()) as error,
        ):
            interactive(conversation, extract_memory=callback)
        self.assertNotIn("private state path", error.getvalue())
        self.assertIn("Inspect operation receipts", error.getvalue())
        conversation.send.assert_not_called()
