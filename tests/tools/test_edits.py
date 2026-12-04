import json
import os
import stat
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from yoke.core.errors import EventStoreError
from yoke.observability.events import EventRecorder, MemoryEventSink
from yoke.security.guardrails import DemoInspector, Guardrails, LocalPolicy, MemoryAuditSink
from yoke.security.policy import ToolPolicy
from yoke.tools.edits import EditError, WorkspaceEdits


class EditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "workspace"
        self.root.mkdir()
        self.target = self.root / "README.md"
        self.target.write_text("# Demo\nOld description.\n")
        self.sink = MemoryEventSink()
        self.trace = EventRecorder(self.sink)

    def service(self, *, allow_writes=True, guard=None):
        return WorkspaceEdits(
            ToolPolicy(self.root, guard=guard), self.trace, allow_writes=allow_writes
        )

    def types(self):
        return [event.event_type for event in self.sink.events]

    def test_proposal_diff_changes_nothing_and_rejection_preserves_file(self):
        service = self.service()
        proposal = service.propose("README.md", "# Demo\nNew description.\n")
        self.assertIn("-Old description.", proposal.diff)
        self.assertIn("+New description.", proposal.diff)
        self.assertIn("@@", proposal.diff)
        self.assertIn("Old description.", self.target.read_text())
        self.assertFalse(service.decide(proposal))
        self.assertIn("Old description.", self.target.read_text())
        self.assertEqual(self.types(), ["edit_proposed", "edit_rejected"])

    def test_approval_applies_exact_content_preserves_mode_and_audits(self):
        self.target.chmod(0o640)
        service = self.service()
        proposal = service.propose("README.md", "# Demo\nNew description.\n")
        self.assertTrue(service.decide(proposal, approved=True))
        self.assertEqual(self.target.read_text(), "# Demo\nNew description.\n")
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.types(), ["edit_proposed", "edit_approved", "edit_applied"])
        self.assertEqual({event.proposal_id for event in self.sink.events}, {proposal.id})
        self.assertNotIn("description", json.dumps([event.to_dict() for event in self.sink.events]))
        self.assertEqual(list(self.root.iterdir()), [self.target])

    def test_writes_default_denied_even_with_approval(self):
        service = WorkspaceEdits(ToolPolicy(self.root), self.trace)
        proposal = service.propose("README.md", "New")
        with self.assertRaises(EditError):
            service.decide(proposal, approved=True)
        self.assertIn("Old description.", self.target.read_text())
        self.assertEqual(self.types()[-1], "edit_failed")

    def test_non_boolean_and_forged_or_reused_approval_are_denied(self):
        service = self.service()
        proposal = service.propose("README.md", "New")
        with self.assertRaises(EditError):
            service.decide(replace(proposal, replacement="Injected"), approved=True)
        with self.assertRaises(EditError):
            service.decide(proposal, approved="true")
        self.assertIn("Old description.", self.target.read_text())
        fresh = service.propose("README.md", "New")
        service.decide(fresh, approved=False)
        with self.assertRaises(EditError):
            service.decide(fresh, approved=True)

    def test_traversal_absolute_private_missing_and_symlink_paths_denied(self):
        outside = self.root.parent / "outside.md"
        outside.write_text("Outside")
        (self.root / "escape.md").symlink_to(outside)
        (self.root / "inside.md").symlink_to(self.target)
        (self.root / "linked-dir").symlink_to(self.root, target_is_directory=True)
        (self.root / ".env").write_text("Private")
        service = self.service()
        for name in (
            "../outside.md",
            str(outside),
            "escape.md",
            "inside.md",
            "linked-dir/README.md",
            ".env",
            "missing.md",
        ):
            with self.subTest(name=name), self.assertRaises(EditError):
                service.propose(name, "New")
        self.assertEqual(outside.read_text(), "Outside")
        self.assertIn("Old description.", self.target.read_text())

    def test_changed_replaced_or_symlinked_target_blocks_stale_approval(self):
        for change in ("content", "inode", "symlink"):
            with self.subTest(change=change):
                self.target.unlink()
                self.target.write_text("Old")
                service = self.service()
                proposal = service.propose("README.md", "New")
                if change == "content":
                    self.target.write_text("Other writer")
                else:
                    self.target.unlink()
                    if change == "inode":
                        self.target.write_text("Old")
                    else:
                        outside = self.root.parent / "outside.md"
                        outside.write_text("Outside")
                        self.target.symlink_to(outside)
                with self.assertRaises(EditError):
                    service.decide(proposal, approved=True)
                self.assertNotEqual(self.target.read_text(), "New")

    def test_denied_read_policy_and_sensitive_content(self):
        guard = Guardrails(LocalPolicy(readable=False), DemoInspector(), MemoryAuditSink())
        with self.assertRaises(EditError):
            self.service(guard=guard).propose("README.md", "New")
        with self.assertRaises(EditError):
            self.service().propose("README.md", "YOKE_TEST_KEY_1234567890abcdef")

    def test_invalid_binary_oversized_and_hardlinked_files(self):
        service = self.service()
        for content in (b"\xff", b"\0", b"x" * 65537):
            self.target.write_bytes(content)
            with self.assertRaises(EditError):
                service.propose("README.md", "New")
        self.target.write_text("Old")
        os.link(self.target, self.root / "hard.md")
        with self.assertRaises(EditError):
            service.propose("README.md", "New")

    def test_write_failure_preserves_original_and_cleans_temporary_file(self):
        service = self.service()
        proposal = service.propose("README.md", "New")
        with patch("yoke.tools.edits.os.replace", side_effect=OSError("PRIVATE_FAILURE")):
            with self.assertRaises(EditError) as caught:
                service.decide(proposal, approved=True)
        self.assertNotIn("PRIVATE_FAILURE", str(caught.exception))
        self.assertIn("Old description.", self.target.read_text())
        self.assertEqual(list(self.root.iterdir()), [self.target])
        self.assertEqual(self.types()[-1], "edit_failed")

    def test_audit_failure_before_replacement_blocks_write(self):
        service = self.service()
        proposal = service.propose("README.md", "New")
        with patch.object(self.sink, "append", side_effect=EventStoreError("unavailable")):
            with self.assertRaises(EventStoreError):
                service.decide(proposal, approved=True)
        self.assertIn("Old description.", self.target.read_text())

    def test_audit_failure_after_replace_reports_applied_but_unconfirmed(self):
        service = self.service()
        proposal = service.propose("README.md", "New")
        append = self.sink.append

        def fail_application(event):
            if event.event_type == "edit_applied":
                raise EventStoreError("PRIVATE_FAILURE")
            append(event)

        with patch.object(self.sink, "append", side_effect=fail_application):
            with self.assertRaises(EditError) as caught:
                service.decide(proposal, approved=True)
        self.assertEqual(caught.exception.code, "edit_outcome_unknown")
        self.assertNotIn("PRIVATE_FAILURE", str(caught.exception))
        self.assertEqual(self.target.read_text(), "New")

    def test_directory_sync_failure_reports_uncertain_durability_without_retry(self):
        service = self.service()
        proposal = service.propose("README.md", "New")
        fsync = os.fsync

        def fail_directory(descriptor):
            if stat.S_ISDIR(os.fstat(descriptor).st_mode):
                raise OSError("PRIVATE_FAILURE")
            fsync(descriptor)

        with patch("yoke.tools.edits.os.fsync", side_effect=fail_directory):
            with self.assertRaises(EditError) as caught:
                service.decide(proposal, approved=True)
        self.assertEqual(caught.exception.code, "edit_outcome_unknown")
        self.assertEqual(self.target.read_text(), "New")
        self.assertEqual(self.types()[-1], "edit_failed")
        with self.assertRaises(EditError):
            service.decide(proposal, approved=True)

    def test_parent_replacement_blocks_application(self):
        directory = self.root / "notes"
        directory.mkdir()
        (directory / "note.md").write_text("Original")
        service = self.service()
        proposal = service.propose("notes/note.md", "New")
        directory.rename(self.root / "moved")
        directory.mkdir()
        (directory / "note.md").write_text("Other")
        with self.assertRaises(EditError):
            service.decide(proposal, approved=True)
        self.assertEqual((directory / "note.md").read_text(), "Other")
        self.assertEqual((self.root / "moved" / "note.md").read_text(), "Original")

    def test_crlf_and_missing_final_newline_preview_and_bytes(self):
        self.target.write_bytes(b"Old\r\nLast")
        service = self.service()
        proposal = service.propose("README.md", "New\r\nLast")
        self.assertIn("-Old\\r", proposal.diff)
        self.assertIn("+New\\r", proposal.diff)
        self.assertIn("\\ No newline at end of file", proposal.diff)
        service.decide(proposal, approved=True)
        self.assertEqual(self.target.read_bytes(), b"New\r\nLast")

    def test_sync_and_failure_audit_errors_preserve_uncertain_outcome(self):
        service = self.service()
        proposal = service.propose("README.md", "New")
        fsync = os.fsync
        append = self.sink.append

        def fail_directory(descriptor):
            if stat.S_ISDIR(os.fstat(descriptor).st_mode):
                raise OSError("sync failed")
            fsync(descriptor)

        def fail_audit(event):
            if event.event_type == "edit_failed":
                raise EventStoreError("audit failed")
            append(event)

        with (
            patch("yoke.tools.edits.os.fsync", side_effect=fail_directory),
            patch.object(self.sink, "append", side_effect=fail_audit),
        ):
            with self.assertRaises(EditError) as caught:
                service.decide(proposal, approved=True)
        self.assertEqual(caught.exception.code, "edit_outcome_unknown")
        self.assertEqual(self.target.read_text(), "New")
