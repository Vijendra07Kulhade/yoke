"""Ephemeral task-store adapter for tests and tutorials."""

from dataclasses import replace
from uuid import uuid4
from .models import Task, TaskStatus, TaskStoreError, validate_task_id


class MemoryTaskStore:
    """Ephemeral fake: deterministic task operations, no Beads or filesystem writes."""

    def __init__(self) -> None:
        self._store_id = uuid4().hex + uuid4().hex
        self._tasks: dict[str, Task] = {}

    @property
    def store_id(self) -> str:
        return self._store_id

    def list(self) -> tuple[Task, ...]:
        return tuple(self._tasks.values())

    def get(self, task_id: str) -> Task:
        validate_task_id(task_id)
        if task_id not in self._tasks:
            raise TaskStoreError("task_not_found")
        return self._tasks[task_id]

    def create(self, title: str, *, notes: str = "", dependencies: tuple[str, ...] = ()) -> Task:
        task = Task("task-" + uuid4().hex[:12], title, notes=notes, dependencies=dependencies)
        for identifier in task.dependencies:
            self.get(identifier)
        self._tasks[task.id] = task
        return task

    def update_status(self, task_id: str, status: TaskStatus) -> Task:
        updated = replace(self.get(task_id), status=status)
        self._tasks[task_id] = updated
        return updated
