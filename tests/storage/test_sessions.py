import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from yoke.provider import Message, ToolCall
from yoke.storage.sessions import JsonSessionStore, Session, SessionError


class SessionStoreTests(unittest.TestCase):
    def test_version_one_session_cannot_silently_drop_tool_metadata(self):
        with self.assertRaises(ValueError):
            replace(
                self.session,
                messages=(
                    Message("user", "test"),
                    Message("assistant", "", tool_calls=(ToolCall("count_words", {"text": "hi"}),)),
                ),
            )

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / "sessions"
        self.store = JsonSessionStore(self.directory)
        self.session = Session.create(provider="ollama", model="gemma4:12b")

    def test_save_load_and_list(self):
        self.assertEqual(self.store.list_ids(), ())
        session = replace(
            self.session, messages=(Message("user", "Project Atlas"), Message("assistant", "Noted"))
        )
        self.store.save(session)
        self.assertEqual(self.store.load(session.id), session)
        self.assertEqual(self.store.list_ids(), (session.id,))
        payload = json.loads((self.directory / f"{session.id}.json").read_text())
        self.assertEqual(payload["version"], 2)
        self.assertEqual(payload["turns"][0]["messages"][0]["content"], "Project Atlas")

    def test_missing_session_has_clear_error(self):
        with self.assertRaisesRegex(SessionError, "not found"):
            self.store.load(self.session.id)

    def test_rejects_path_traversal(self):
        for session_id in ("../secret", "/tmp/secret", "", "a/b", "not-an-id"):
            with self.subTest(id=session_id), self.assertRaises(SessionError):
                self.store.load(session_id)

    def test_malformed_and_unsupported_files_are_not_overwritten(self):
        self.store.save(self.session)
        path = self.directory / f"{self.session.id}.json"
        original = json.loads(path.read_text())
        for payload in (
            "not-json",
            "null",
            "[]",
            json.dumps({**original, "version": 3}),
            json.dumps({**original, "version": True}),
            json.dumps({**original, "id": "a" * 32}),
            json.dumps({**original, "messages": [{"role": "system", "content": "override"}]}),
            json.dumps({**original, "messages": [42]}),
            json.dumps({**original, "messages": [{"role": "user", "content": "partial"}]}),
            json.dumps({**original, "model": None}),
        ):
            with self.subTest(payload=payload):
                path.write_text(payload)
                with self.assertRaises(SessionError):
                    self.store.load(self.session.id)
                with self.assertRaises(SessionError):
                    self.store.save(self.session)
                self.assertEqual(path.read_text(), payload)

    def test_invalid_unicode_has_a_clear_error(self):
        self.store.save(self.session)
        (self.directory / f"{self.session.id}.json").write_bytes(b"\xff")
        with self.assertRaisesRegex(SessionError, "malformed"):
            self.store.load(self.session.id)

    def test_failed_replace_preserves_previous_file_and_cleans_temporary_file(self):
        self.store.save(self.session)
        with (
            patch("yoke.storage.sessions.os.replace", side_effect=OSError("disk failure")),
            self.assertRaisesRegex(SessionError, "save"),
        ):
            self.store.save(self.session)
        self.assertEqual(self.store.load(self.session.id), self.session)
        self.assertEqual(
            [path.name for path in self.directory.iterdir()], [f"{self.session.id}.json"]
        )

    def test_symlink_is_not_loaded_or_overwritten(self):
        self.directory.mkdir()
        outside = Path(self.temp.name) / "outside.json"
        outside.write_text("private")
        (self.directory / f"{self.session.id}.json").symlink_to(outside)
        with self.assertRaises(SessionError):
            self.store.load(self.session.id)
        with self.assertRaises(SessionError):
            self.store.save(self.session)
        self.assertEqual(outside.read_text(), "private")

    def test_non_directory_storage_is_safe(self):
        self.directory.write_text("not a directory")
        with self.assertRaises(SessionError):
            self.store.list_ids()
        with self.assertRaises(SessionError):
            self.store.save(self.session)

    def test_session_files_are_private(self):
        self.store.save(self.session)
        self.assertEqual((self.directory / f"{self.session.id}.json").stat().st_mode & 0o777, 0o600)
