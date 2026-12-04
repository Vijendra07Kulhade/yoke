import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from yoke.app.cli import main
from yoke.storage.event_store import JsonEventStore


class EditCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = self.root / "README.md"
        self.target.write_text("Old description.\n")
        (self.root / "draft.txt").write_text("New description.\n")
        self.events = self.root / ".yoke" / "events"

    def run_cli(self, *, allow=False, answer="no", side_effect=None, replacement="draft.txt"):
        args = [
            "--workspace-root",
            str(self.root),
            "--event-dir",
            str(self.events),
            "--replacement-file",
            replacement,
            "edit",
            "README.md",
        ]
        if allow:
            args.append("--allow-writes")
        factory = Mock(side_effect=AssertionError("Edit must not call a model"))
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("builtins.input", side_effect=side_effect, return_value=answer) as approval,
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            status = main(args, provider_factory=factory)
        factory.assert_not_called()
        return status, output.getvalue(), error.getvalue(), approval

    def types(self):
        path = next(self.events.glob("*.jsonl"))
        inspection = JsonEventStore(self.events).inspect(path.stem)
        self.assertFalse(inspection.incomplete)
        return [event.event_type for event in inspection.events]

    def test_reject_shows_diff_leaves_file_and_saves_events(self):
        status, output, error, _ = self.run_cli(allow=True)
        self.assertEqual(status, 0, error)
        self.assertIn("-Old description.", output)
        self.assertIn("+New description.", output)
        self.assertIn("Rejected", output)
        self.assertEqual(self.target.read_text(), "Old description.\n")
        self.assertIn("edit_rejected", self.types())
        self.assertNotIn("edit_applied", self.types())

    def test_approval_requires_exact_apply_and_opt_in(self):
        for answer in ("yes", "true", "approved", ""):
            status, _, error, _ = self.run_cli(allow=True, answer=answer)
            self.assertEqual(status, 0, error)
            self.assertEqual(self.target.read_text(), "Old description.\n")
        status, _, error, approval = self.run_cli(answer="apply")
        self.assertEqual(status, 1, error)
        approval.assert_not_called()
        self.assertEqual(self.target.read_text(), "Old description.\n")
        status, output, error, _ = self.run_cli(allow=True, answer="apply")
        self.assertEqual(status, 0, error)
        self.assertIn("Applied", output)
        self.assertEqual(self.target.read_text(), "New description.\n")

    def test_eof_and_interrupt_reject_without_writing(self):
        for exception, expected in ((EOFError(), 0), (KeyboardInterrupt(), 130)):
            status, _, error, _ = self.run_cli(allow=True, side_effect=exception)
            self.assertEqual(status, expected, error)
            self.assertEqual(self.target.read_text(), "Old description.\n")

    def test_change_during_approval_is_detected(self):
        def change(prompt):
            self.target.write_text("Another editor's work.\n")
            return "apply"

        status, _, error, _ = self.run_cli(allow=True, side_effect=change)
        self.assertEqual(status, 1)
        self.assertIn("not applied", error)
        self.assertEqual(self.target.read_text(), "Another editor's work.\n")
        self.assertIn("edit_failed", self.types())

    def test_missing_or_outside_replacement_fails_safely(self):
        (self.root / "draft.txt").unlink()
        status, _, error, approval = self.run_cli(allow=True)
        self.assertEqual(status, 1, error)
        approval.assert_not_called()
        self.assertIn("edit_failed", self.types())
        self.assertEqual(self.target.read_text(), "Old description.\n")
        status, _, error, approval = self.run_cli(allow=True, replacement="../outside.txt")
        self.assertEqual(status, 1, error)
        approval.assert_not_called()
