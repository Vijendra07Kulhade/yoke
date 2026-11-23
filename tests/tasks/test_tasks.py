import json
import unittest
from unittest.mock import Mock

from yoke.tasks import (
    Task,
    TaskStatus,
    MemoryTaskStore,
    TaskService,
    TaskAccessPolicy,
    TaskStoreError,
)
from yoke.security.guardrails import (
    Guardrails,
    LocalPolicy,
    DemoInspector,
    MemoryAuditSink,
    GuardrailDenied,
)


class TaskTests(unittest.TestCase):
    def service(self, *, writes=False, store=None, policy=True):
        store = store or MemoryTaskStore()
        guard = Guardrails(LocalPolicy(), DemoInspector(), MemoryAuditSink())
        return (
            TaskService(store, guard, TaskAccessPolicy(allow_writes=writes) if policy else None),
            store,
            guard,
        )

    def test_create_get_list_status_and_dependencies(self):
        service, store, _ = self.service(writes=True)
        first = service.create("Synthetic prerequisite", notes="Local tutorial note", approved=True)
        second = service.create("Synthetic follow-up", dependencies=(first.id,), approved=True)
        self.assertEqual(service.get(second.id).dependencies, (first.id,))
        self.assertEqual(len(service.list()), 2)
        updated = service.update_status(first.id, TaskStatus.IN_PROGRESS, approved=True)
        self.assertEqual(updated.status, TaskStatus.IN_PROGRESS)
        self.assertEqual(service.get(first.id).notes, "Local tutorial note")

    def test_unknown_tasks_are_safe(self):
        service, _, _ = self.service()
        with self.assertRaises(TaskStoreError) as caught:
            service.get("missing")
        self.assertEqual(caught.exception.code, "task_not_found")

    def test_permission_and_explicit_approval_are_both_required(self):
        for writes, approved in ((False, False), (False, True), (True, False)):
            service, store, guard = self.service(writes=writes)
            with self.assertRaises(GuardrailDenied):
                service.create("Synthetic", approved=approved)
            self.assertEqual(store.list(), ())
            self.assertFalse(guard.audit.records[-1]["allowed"])
        service, _, _ = self.service(policy=False)
        with self.assertRaises(GuardrailDenied):
            service.create("Synthetic", approved=True)

    def test_denied_update_does_not_mutate_and_audit_omits_content(self):
        service, store, guard = self.service(writes=True)
        task = service.create(
            "PRIVATE_SYNTHETIC_TITLE", notes="PRIVATE_SYNTHETIC_NOTE", approved=True
        )
        with self.assertRaises(GuardrailDenied):
            service.update_status(task.id, TaskStatus.CLOSED, approved=False)
        self.assertEqual(store.get(task.id).status, TaskStatus.OPEN)
        encoded = json.dumps(guard.audit.records)
        self.assertNotIn("PRIVATE_SYNTHETIC", encoded)
        self.assertNotIn(task.id, encoded)

    def test_sensitive_input_is_denied_before_mutation(self):
        service, store, _ = self.service(writes=True)
        with self.assertRaises(GuardrailDenied):
            service.create("YOKE_TEST_KEY_abcdefgh12345678", approved=True)
        self.assertEqual(store.list(), ())

    def test_read_failure_and_ambiguous_write_are_sanitized_and_not_retried(self):
        raw = Mock()
        raw.list.side_effect = RuntimeError("PRIVATE_BACKEND_FAILURE")
        raw.create.side_effect = RuntimeError("PRIVATE_BACKEND_FAILURE")
        service, _, _ = self.service(writes=True, store=raw)
        for action, code in (
            (lambda: service.list(), "task_store_failed"),
            (lambda: service.create("Synthetic", approved=True), "task_outcome_unknown"),
        ):
            with self.assertRaises(TaskStoreError) as caught:
                action()
            self.assertEqual(caught.exception.code, code)
            self.assertNotIn("PRIVATE_BACKEND_FAILURE", str(caught.exception))
        raw.create.assert_called_once()

    def test_invalid_ids_status_and_dependency_do_not_mutate(self):
        store = MemoryTaskStore()
        for value in ("../secret", "--help", ""):
            with self.assertRaises(ValueError):
                store.get(value)
        with self.assertRaises(TaskStoreError):
            store.create("Synthetic", dependencies=("missing",))
        self.assertEqual(store.list(), ())
        with self.assertRaises(ValueError):
            Task("abc", "Title", "unrecognized")

    def test_session_link_roundtrip_resume_and_completed_turn_preserves_link(self):
        import tempfile
        from pathlib import Path
        from yoke.storage.sessions import Session, JsonSessionStore
        from yoke.runtime.conversation import Conversation
        from yoke.core.contracts import ModelResponse
        from yoke.providers.fake import FakeProvider

        service, _, _ = self.service(writes=True)
        task = service.create("Synthetic task", approved=True)
        session = Session.create(provider="ollama", model="fake")
        linked = service.link(session, task.id, approved=True)
        self.assertEqual(service.link(linked, task.id, approved=True).task_links, linked.task_links)
        with tempfile.TemporaryDirectory() as directory:
            store = JsonSessionStore(Path(directory))
            store.save(linked)
            self.assertEqual(
                json.loads(next(Path(directory).glob("*.json")).read_text())["version"], 3
            )
            loaded = store.load(linked.id)
            conversation = Conversation(
                loaded, FakeProvider([ModelResponse("Continued.", "fake", "ollama")]), store
            )
            conversation.send("Resume synthetic task discussion")
            self.assertEqual(store.load(linked.id).task_links, linked.task_links)
            self.assertEqual(service.get(task.id).status, TaskStatus.OPEN)

    def test_link_requires_permission_and_does_not_accept_unknown_task(self):
        from yoke.storage.sessions import Session

        service, _, _ = self.service(writes=True)
        session = Session.create(provider="ollama", model="fake")
        with self.assertRaises(GuardrailDenied):
            service.link(session, "unknown", approved=False)
        with self.assertRaises(TaskStoreError):
            service.link(session, "unknown", approved=True)
        self.assertEqual(session.task_links, ())

    def test_store_identity_distinguishes_same_task_id_from_different_stores(self):
        from yoke.tasks import TaskLink

        first, second = MemoryTaskStore(), MemoryTaskStore()
        self.assertNotEqual(
            TaskLink(first.store_id, "same-id"), TaskLink(second.store_id, "same-id")
        )

    def test_malformed_version_three_task_links_are_rejected(self):
        import tempfile
        from pathlib import Path
        from yoke.storage.sessions import Session, SessionError, JsonSessionStore

        service, _, _ = self.service(writes=True)
        task = service.create("Synthetic", approved=True)
        session = service.link(
            Session.create(provider="ollama", model="fake"), task.id, approved=True
        )
        with tempfile.TemporaryDirectory() as directory:
            store = JsonSessionStore(Path(directory))
            store.save(session)
            path = Path(directory) / (session.id + ".json")
            valid = json.loads(path.read_text())
            for links in (
                [{"store_id": "invalid", "task_id": task.id}],
                [valid["task_links"][0], valid["task_links"][0]],
                [{"store_id": service.store.store_id, "task_id": "../secret"}],
            ):
                path.write_text(json.dumps({**valid, "task_links": links}))
                with self.assertRaises(SessionError):
                    store.load(session.id)

    def test_commit_then_failure_is_not_automatically_replayed(self):
        class CommitThenFail(MemoryTaskStore):
            def create(self, title, *, notes="", dependencies=()):
                super().create(title, notes=notes, dependencies=dependencies)
                raise OSError("Synthetic interruption after commit")

        raw = CommitThenFail()
        service, _, _ = self.service(writes=True, store=raw)
        with self.assertRaises(TaskStoreError) as caught:
            service.create("Synthetic task", approved=True)
        self.assertEqual(caught.exception.code, "task_outcome_unknown")
        self.assertEqual(len(raw.list()), 1)

    def test_failed_audit_blocks_mutation(self):
        service, raw, guard = self.service(writes=True)
        guard.audit = Mock(append=Mock(side_effect=OSError("PRIVATE_AUDIT_FAILURE")))
        with self.assertRaises(GuardrailDenied):
            service.create("Synthetic", approved=True)
        self.assertEqual(raw.list(), ())

    def test_cli_resume_retains_task_links_without_mutating_task(self):
        import io
        import tempfile
        from pathlib import Path
        from contextlib import redirect_stdout, redirect_stderr
        from unittest.mock import patch
        from yoke.app.cli import main
        from yoke.core.contracts import ModelResponse
        from yoke.providers.fake import FakeProvider
        from yoke.storage.sessions import Session, JsonSessionStore

        service, raw, _ = self.service(writes=True)
        task = service.create("Synthetic", approved=True)
        session = service.link(
            Session.create(provider="ollama", model="scripted"), task.id, approved=True
        )
        with tempfile.TemporaryDirectory() as directory:
            store = JsonSessionStore(Path(directory))
            store.save(session)
            fake = FakeProvider([ModelResponse("Continued.", "scripted", "ollama")])
            with (
                patch.dict("os.environ", {}, clear=True),
                patch("builtins.input", side_effect=["Continue", "/exit"]),
                redirect_stdout(io.StringIO()) as output,
                redirect_stderr(io.StringIO()),
            ):
                status = main(
                    ["resume", session.id, "--session-dir", directory],
                    provider_factory=lambda _: fake,
                )
            self.assertEqual(status, 0)
            self.assertIn(task.id, output.getvalue())
            self.assertEqual(store.load(session.id).task_links, session.task_links)
            self.assertEqual(raw.get(task.id).status, TaskStatus.OPEN)

    def test_valid_dependency_id_is_not_compared_to_an_internal_draft_id(self):
        raw = Mock()
        raw.create.return_value = Task("new-task", "Synthetic", dependencies=("validation",))
        service, _, _ = self.service(writes=True, store=raw)
        self.assertEqual(
            service.create("Synthetic", dependencies=("validation",), approved=True).dependencies,
            ("validation",),
        )

    def test_generic_guard_does_not_grant_new_task_actions_implicitly(self):
        _, _, guard = self.service()
        with self.assertRaises(GuardrailDenied):
            guard.check("task_create")
