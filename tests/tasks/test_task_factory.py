import unittest

from yoke.tasks.factory import create_task_store, task_store_identity
from yoke.tasks import MemoryTaskStore, TaskService, TaskAccessPolicy, TaskStatus, TaskStoreError
from yoke.security.guardrails import (
    Guardrails,
    LocalPolicy,
    DemoInspector,
    MemoryAuditSink,
    GuardrailDenied,
)
from yoke.storage.sessions import Session


class TaskFactoryTests(unittest.TestCase):
    def test_default_is_an_independent_in_memory_store(self):
        first, second = create_task_store(), create_task_store()
        self.assertIsInstance(first, MemoryTaskStore)
        self.assertNotEqual(first.store_id, second.store_id)

    def test_external_backend_names_do_not_fall_back_or_initialize_anything(self):
        for backend in ("beads", "jira", "other"):
            with self.subTest(backend=backend), self.assertRaises(TaskStoreError) as caught:
                create_task_store(backend)
            self.assertEqual(caught.exception.code, "task_backend_unavailable")
            self.assertNotIn("Beads", str(caught.exception))

    def test_custom_adapter_can_replace_backend_without_changing_service(self):
        # These are fakes illustrating backend selection, not real integrations.
        for backend in ("beads", "jira", "custom"):
            raw = MemoryTaskStore()
            store = create_task_store(backend, adapters={backend: lambda: raw})
            guard = Guardrails(LocalPolicy(), DemoInspector(), MemoryAuditSink())
            service = TaskService(store, guard, TaskAccessPolicy(allow_writes=True))
            task = service.create("Synthetic adapter test", approved=True)
            self.assertEqual(service.get(task.id), task)
            self.assertEqual(service.list(), (task,))
            self.assertEqual(
                service.update_status(task.id, TaskStatus.CLOSED, approved=True).status,
                TaskStatus.CLOSED,
            )
            linked = service.link(
                Session.create(provider="ollama", model="fake"), task.id, approved=True
            )
            self.assertEqual(linked.task_links[0].store_id, raw.store_id)
            with self.assertRaises(GuardrailDenied):
                service.update_status(task.id, TaskStatus.OPEN, approved=False)

    def test_store_identity_is_stable_scoped_and_separates_backends(self):
        value = task_store_identity("jira", "synthetic-tenant/project")
        self.assertEqual(value, task_store_identity("jira", "synthetic-tenant/project"))
        self.assertNotEqual(value, task_store_identity("beads", "synthetic-tenant/project"))
        self.assertNotEqual(value, task_store_identity("jira", "synthetic-tenant/another-project"))
        self.assertEqual(len(value), 64)
        self.assertNotIn("synthetic", value)
        for backend, scope in (("", "project"), ("../bad", "project"), ("jira", "")):
            with self.assertRaises(ValueError):
                task_store_identity(backend, scope)

    def test_factory_failure_is_sanitized_without_retry(self):
        attempts = []

        def unavailable():
            attempts.append(True)
            raise RuntimeError("PRIVATE_ADAPTER_CONFIGURATION")

        with self.assertRaises(TaskStoreError) as caught:
            create_task_store("custom", adapters={"custom": unavailable})
        self.assertEqual(caught.exception.code, "task_backend_unavailable")
        self.assertNotIn("PRIVATE_ADAPTER_CONFIGURATION", str(caught.exception))
        self.assertEqual(len(attempts), 1)
