import hashlib
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from yoke.storage.backup import BackupError, create_backup, restore_backup, validate_backup
from yoke.storage.backup_files import BackupSource, excluded
from yoke.core.contracts import Message
from yoke.core.task_refs import TaskLink
from yoke.storage.sessions import JsonSessionStore, Session


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "source"
        self.root.mkdir()
        (self.root / "notes").mkdir()
        (self.root / "notes" / "readme.md").write_text("Recovery practice\n")
        self.archive = self.base / "backup.zip"
        self.destination = self.base / "restored"

    def backup(self, includes=("notes",), excludes=()):
        return create_backup(
            self.root, self.archive, includes=includes, exclude_secrets=excludes, quiesced=True
        )

    def rewrite(self, change):
        with zipfile.ZipFile(self.archive) as archive:
            contents = {info.filename: archive.read(info) for info in archive.infolist()}
        change(contents)
        with zipfile.ZipFile(self.archive, "w") as archive:
            for name, content in contents.items():
                archive.writestr(name, content)

    def test_roundtrip_manifest_timestamps_checksums_and_private_permissions(self):
        manifest = self.backup()
        self.assertEqual(manifest, validate_backup(self.archive))
        record = manifest["files"][0]
        self.assertEqual(record["path"], "notes/readme.md")
        self.assertEqual(record["sha256"], hashlib.sha256(b"Recovery practice\n").hexdigest())
        self.assertIn("created_at", manifest)
        self.assertIn("mtime_ns", record)
        restored = restore_backup(self.archive, self.destination)
        self.assertEqual(restored, manifest)
        self.assertEqual((self.destination / "notes/readme.md").read_text(), "Recovery practice\n")
        self.assertEqual(self.archive.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.destination.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.destination / "notes/readme.md").stat().st_mode & 0o777, 0o600)

    def test_builtin_and_explicit_secret_exclusions_cannot_be_overridden(self):
        (self.root / ".env").write_text("SAMPLE_CREDENTIAL_DO_NOT_COPY")
        (self.root / "notes" / "private.txt").write_text("EXCLUDED_PRIVATE_VALUE")
        (self.root / "notes" / "key.pem").write_text("SAMPLE_CREDENTIAL_DO_NOT_COPY")
        manifest = self.backup(("notes", ".env"), ("notes/private.txt",))
        self.assertEqual([item["path"] for item in manifest["files"]], ["notes/readme.md"])
        self.assertEqual(len(manifest["skipped"]), 3)
        with zipfile.ZipFile(self.archive) as archive:
            for name in archive.namelist():
                self.assertNotIn(b"SAMPLE_CREDENTIAL_DO_NOT_COPY", archive.read(name))
                self.assertNotIn(b"EXCLUDED_PRIVATE_VALUE", archive.read(name))
        restore_backup(self.archive, self.destination)
        self.assertFalse((self.destination / ".env").exists())

    def test_explicit_selection_and_quiescence_are_required(self):
        for includes, quiesced in (((), True), (("notes",), False)):
            with self.assertRaises(BackupError):
                create_backup(self.root, self.archive, includes=includes, quiesced=quiesced)
        self.assertFalse(self.archive.exists())
        with self.assertRaises(BackupError):
            self.backup(("missing",))

    def test_boundary_symlinks_and_existing_output_are_refused(self):
        outside = self.base / "outside.txt"
        outside.write_text("Outside")
        (self.root / "notes" / "alias.txt").symlink_to(outside)
        manifest = self.backup()
        self.assertNotIn("notes/alias.txt", [item["path"] for item in manifest["files"]])
        with self.assertRaises(BackupError):
            self.backup()
        self.assertEqual(outside.read_text(), "Outside")
        for include in ("../outside.txt", str(outside)):
            with self.assertRaises(BackupError):
                self.backup((include,))

    def test_existing_destination_even_empty_or_symlink_is_never_overwritten(self):
        self.backup()
        self.destination.mkdir()
        with self.assertRaises(BackupError):
            restore_backup(self.archive, self.destination)
        self.destination.rmdir()
        self.destination.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(BackupError):
            restore_backup(self.archive, self.destination)

    def test_checksum_mismatch_and_corruption_fail_before_destination_creation(self):
        self.backup()
        self.rewrite(
            lambda contents: contents.update({"data/notes/readme.md": b"Recovery practice!"})
        )
        with self.assertRaisesRegex(BackupError, "checksum"):
            restore_backup(self.archive, self.destination)
        self.assertFalse(self.destination.exists())
        self.archive.write_bytes(b"not a zip archive")
        with self.assertRaises(BackupError):
            validate_backup(self.archive)

    def test_malicious_archive_paths_and_symlinks_are_rejected(self):
        self.backup()
        original = self.archive.read_bytes()
        for path in (
            "../escape",
            "/absolute",
            "data/../../escape",
            "data/a\\escape",
            "data/C:/escape",
        ):
            self.archive.write_bytes(original)
            self.rewrite(lambda contents: contents.update({path: b"danger"}))
            with self.subTest(path=path), self.assertRaises(BackupError):
                restore_backup(self.archive, self.destination)
            self.assertFalse(self.destination.exists())

        self.archive.write_bytes(original)
        with zipfile.ZipFile(self.archive, "a") as archive:
            link = zipfile.ZipInfo("data/alias")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, "../outside")
        with self.assertRaises(BackupError):
            validate_backup(self.archive)

    def test_session_and_store_qualified_task_reference_remain_loadable(self):
        link = TaskLink("a" * 64, "DEMO-17")
        session = Session(
            "b" * 32,
            "ollama",
            "synthetic",
            messages=(Message("user", "Question"), Message("assistant", "Answer")),
            task_links=(link,),
        )
        sessions = JsonSessionStore(self.root / ".yoke" / "sessions")
        sessions.save(session)
        self.backup((".yoke/sessions",))
        restore_backup(self.archive, self.destination)
        restored = JsonSessionStore(self.destination / ".yoke" / "sessions").load(session.id)
        self.assertEqual(restored, session)
        self.assertEqual(restored.task_links, (link,))

    def test_source_changes_abort_without_publishing_archive(self):
        read = BackupSource.read

        def changed(source, name, expected):
            data = read(source, name, expected)
            (self.root / "notes" / "new.md").write_text("Concurrent writer")
            return data

        with patch.object(BackupSource, "read", changed):
            with self.assertRaises(BackupError):
                self.backup()
        self.assertFalse(self.archive.exists())

    def test_known_secret_members_are_rejected_even_with_matching_checksums(self):
        self.backup()

        def add_secret(contents):
            manifest = json.loads(contents["manifest.json"])
            manifest["includes"].append(".env")
            manifest["files"].append(
                {
                    "path": ".env",
                    "size": 6,
                    "sha256": hashlib.sha256(b"secret").hexdigest(),
                    "mtime_ns": 0,
                }
            )
            contents["data/.env"] = b"secret"
            contents["manifest.json"] = json.dumps(manifest).encode()

        self.rewrite(add_secret)
        with self.assertRaises(BackupError):
            restore_backup(self.archive, self.destination)
        self.assertFalse(self.destination.exists())
        self.assertTrue(excluded("Notes/Private.txt", ("notes/private.txt",)))

    def test_compressed_and_crc_corrupt_archives_are_rejected(self):
        self.backup()
        original = self.archive.read_bytes()
        self.archive.write_bytes(original.replace(b"Recovery practice\n", b"Recovery practice!", 1))
        with self.assertRaises(BackupError):
            restore_backup(self.archive, self.destination)
        self.assertFalse(self.destination.exists())
        self.archive.write_bytes(original)
        with zipfile.ZipFile(self.archive) as archive:
            contents = {info.filename: archive.read(info) for info in archive.infolist()}
        with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in contents.items():
                archive.writestr(name, data)
        with self.assertRaises(BackupError):
            validate_backup(self.archive)

    def test_backup_inside_source_or_over_file_limit_is_denied(self):
        with self.assertRaises(BackupError):
            create_backup(self.root, self.root / "backup.zip", includes=("notes",), quiesced=True)
        self.assertFalse((self.root / "backup.zip").exists())
        with (self.root / "notes" / "large.bin").open("wb") as handle:
            handle.truncate(8 * 1024 * 1024 + 1)
        with self.assertRaises(BackupError):
            self.backup()
        self.assertFalse(self.archive.exists())

    def test_missing_extra_duplicate_and_manifest_payload_disagreement(self):
        self.backup()
        original = self.archive.read_bytes()
        for mutation in ("missing", "extra", "manifest", "duplicate"):
            self.archive.write_bytes(original)
            if mutation == "duplicate":
                with zipfile.ZipFile(self.archive, "a") as archive:
                    with self.assertWarns(UserWarning):
                        archive.writestr("data/notes/readme.md", "Duplicate")
            else:

                def change(contents):
                    if mutation == "missing":
                        del contents["data/notes/readme.md"]
                    elif mutation == "extra":
                        contents["data/extra"] = b"Extra"
                    else:
                        manifest = json.loads(contents["manifest.json"])
                        manifest["files"][0]["path"] = "../escape"
                        contents["manifest.json"] = json.dumps(manifest).encode()

                self.rewrite(change)
            with self.subTest(mutation=mutation), self.assertRaises(BackupError):
                restore_backup(self.archive, self.destination)
            self.assertFalse(self.destination.exists())

    def test_restore_write_failure_reports_partial_new_destination(self):
        self.backup()
        with patch("yoke.storage.backup._write_restored", side_effect=OSError("PRIVATE_FAILURE")):
            with self.assertRaises(BackupError) as caught:
                restore_backup(self.archive, self.destination)
        self.assertIn("partial restore", str(caught.exception))
        self.assertNotIn("PRIVATE_FAILURE", str(caught.exception))
        self.assertTrue(self.destination.is_dir())
        self.assertEqual((self.root / "notes/readme.md").read_text(), "Recovery practice\n")

    def test_aggregate_traversal_and_total_payload_limits(self):
        with patch("yoke.storage.backup_files.MAX_ENTRIES", 1):
            with self.assertRaises(BackupError):
                self.backup()
        self.assertFalse(self.archive.exists())
        with patch("yoke.storage.backup.MAX_TOTAL_BYTES", 1):
            with self.assertRaises(BackupError):
                self.backup()
        self.assertFalse(self.archive.exists())
