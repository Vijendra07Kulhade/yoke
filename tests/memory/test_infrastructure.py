import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from yoke.memory.config import Settings
from yoke.memory.infrastructure import bounded_dsn, compose, doctor, initialize_local
from yoke.memory.models import MemoryError
from yoke.memory.state import MemoryState


class InfrastructureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = MemoryState(Path(self.temp.name) / "state")
        self.state.write("credentials", "default", {"password": "private-value"})

    def test_external_mode_never_calls_docker(self):
        with patch("subprocess.run") as run:
            for command in ("up", "stop"):
                with self.assertRaises(MemoryError):
                    compose(self.state, "default", Settings(mode="external"), command)
        run.assert_not_called()

    def test_docker_resource_binding_and_secret_redaction(self):
        with patch("subprocess.run", return_value=Mock(returncode=0)) as run:
            compose(self.state, "default", Settings(), "up")
        args = run.call_args
        self.assertIn("127.0.0.1:", args.kwargs["input"])
        self.assertIn("memory-data:", args.kwargs["input"])
        self.assertNotIn("private-value", " ".join(args.args[0]))
        self.assertNotIn("-v", args.args[0])
        with patch("subprocess.run", return_value=Mock(returncode=1, stderr="private-value")):
            with self.assertRaises(MemoryError) as error:
                compose(self.state, "default", Settings(), "up")
        self.assertNotIn("private-value", str(error.exception))
        with patch("subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaises(MemoryError):
                compose(self.state, "default", Settings(), "up")

    def test_reinit_retains_credentials_and_stop_has_no_volume_removal(self):
        with (
            patch("yoke.memory.infrastructure.compose") as docker,
            patch("yoke.memory.infrastructure._database"),
        ):
            initialize_local(self.state, "default", Settings())
            initialize_local(self.state, "default", Settings())
        self.assertEqual(self.state.read("credentials", "default")["password"], "private-value")
        self.assertEqual(docker.call_count, 2)
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)) as run:
            compose(self.state, "default", Settings(), "stop")
        self.assertEqual(run.call_args.args[0][-1], "stop")

    def test_doctor_checks_each_dependency_and_reports_dimension_mismatch(self):
        with (
            patch.dict(os.environ, {"YOKE_MEMORY_DATABASE_URL": "postgresql://x@db/memory"}),
            patch("yoke.memory.infrastructure.check_database"),
            patch(
                "yoke.memory.infrastructure._model",
                side_effect=[MemoryError("model unavailable"), MemoryError("dimension mismatch")],
            ),
        ):
            checks = doctor(self.state, "default", Settings(mode="external"))
        self.assertEqual(checks["database"], "ready")
        self.assertEqual(checks["extraction_model"], "model unavailable")
        self.assertEqual(checks["embedding_model"], "dimension mismatch")

    def test_connection_timeout_and_statement_timeout_are_bounded(self):
        dsn = bounded_dsn("postgresql://x@db/memory?sslmode=verify-full&connect_timeout=999", 2)
        self.assertIn("connect_timeout=2", dsn)
        self.assertIn("statement_timeout%3D2000", dsn)
        self.assertIn("-c%20statement_timeout", dsn)
        self.assertNotIn("+", dsn)
        self.assertIn("sslmode=verify-full", dsn)

    def test_existing_collection_dimension_mismatch_rejected_without_mutation(self):
        from contextlib import nullcontext
        from unittest.mock import MagicMock
        from yoke.memory.infrastructure import check_database

        class DatabaseFailure(Exception):
            pass

        cursor = Mock()
        cursor.fetchone.side_effect = [(1,), (True,), ("yoke_memory",), ("vector(999)",)]
        connection = Mock()
        connection.cursor.return_value = nullcontext(cursor)
        driver = Mock(Error=DatabaseFailure)
        driver.connect.return_value = connection
        with patch(
            "yoke.memory.infrastructure.importlib.import_module", side_effect=[driver, MagicMock()]
        ):
            with self.assertRaisesRegex(MemoryError, "dimensions"):
                check_database("postgresql://u@localhost/memory", Settings())
        self.assertFalse(any("ALTER" in str(call) for call in cursor.execute.call_args_list))
        self.assertTrue(
            any("attname='vector'" in str(call) for call in cursor.execute.call_args_list)
        )
        connection.close.assert_called_once()

    def test_model_url_credentials_and_queries_are_rejected(self):
        for url in (
            "http://user:secret@localhost",
            "http://:secret@localhost",
            "http://localhost?token=secret",
        ):
            with self.assertRaises(MemoryError):
                Settings(llm_url=url)
