import tempfile
import unittest
from pathlib import Path

from yoke.app.container_smoke import check_runtime, run_smoke, verify_read_only
from yoke.core.errors import HarnessError
from yoke.storage.sessions import JsonSessionStore


class ContainerSmokeTests(unittest.TestCase):
    def test_offline_runtime_check_needs_no_model_or_state(self):
        report = check_runtime()
        self.assertEqual(report["word_count"], 3)
        self.assertEqual(report["model_calls"], 2)

    def test_two_runs_reload_session_and_keep_private_events(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            workspace.mkdir()
            target = workspace / "README.md"
            target.write_text("Synthetic container workspace.\n")
            first = run_smoke(workspace, root / "sessions", root / "events")
            second = run_smoke(workspace, root / "sessions", root / "events")
            self.assertEqual(first["session_id"], second["session_id"])
            self.assertEqual((first["completed_turns"], second["completed_turns"]), (1, 2))
            self.assertNotEqual(first["trace_id"], second["trace_id"])
            self.assertEqual(len(list((root / "events").glob("*.jsonl"))), 2)
            self.assertEqual(
                len(JsonSessionStore(root / "sessions").load(first["session_id"]).turns), 2
            )
            self.assertEqual(target.read_text(), "Synthetic container workspace.\n")

    def test_read_only_probe_never_writes_to_a_writable_file(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "README.md"
            target.write_text("Unchanged\n")
            with self.assertRaises(HarnessError):
                verify_read_only(target)
            self.assertEqual(target.read_text(), "Unchanged\n")
