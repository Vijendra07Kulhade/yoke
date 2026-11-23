"""Backend-independent task records and storage interface."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from yoke.core.errors import HarnessError
from yoke.core.task_refs import TaskLink as TaskLink, validate_task_id as validate_task_id


class TaskStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    CLOSED = "closed"


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    status: TaskStatus = TaskStatus.OPEN
    notes: str = ""
    dependencies: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        validate_task_id(self.id)
        dependencies = _validate_content(self.title, self.notes, self.dependencies)
        if not isinstance(self.status, TaskStatus) or self.id in dependencies:
            raise ValueError("Invalid task status or self dependency.")
        object.__setattr__(self, "dependencies", dependencies)


def _validate_content(title: str, notes: str, dependencies: tuple[str, ...]) -> tuple[str, ...]:
    if (
        not isinstance(title, str)
        or not title.strip()
        or len(title) > 500
        or not isinstance(notes, str)
        or len(notes) > 10000
    ):
        raise ValueError("Invalid task title or notes.")
    result = tuple(dependencies)
    if len(result) > 32 or len(set(result)) != len(result):
        raise ValueError("Invalid task dependencies.")
    for item in result:
        validate_task_id(item)
    return result


_MESSAGES = {
    "task_not_found": "Task was not found in this store.",
    "task_store_failed": "Task store operation failed.",
    "task_outcome_unknown": "Task mutation outcome is unknown; inspect the store before retrying.",
    "task_backend_unavailable": "Requested task backend is unavailable or not configured.",
}


class TaskStoreError(HarnessError):
    def __init__(self, code: str = "task_store_failed") -> None:
        code = code if code in _MESSAGES else "task_store_failed"
        super().__init__(_MESSAGES[code], code=code)


class TaskStore(Protocol):
    """Backend-neutral task API; adapters return validated Task records and safe errors.

    store_id must be stable for a persistent backend and distinct across stores.
    Backend statuses/fields are normalized here, never in the session or runner.
    Unsupported transitions must fail explicitly; mutations must not retry silently.
    """

    @property
    def store_id(self) -> str: ...
    def list(self) -> tuple[Task, ...]: ...
    def get(self, task_id: str) -> Task: ...
    def create(
        self, title: str, *, notes: str = "", dependencies: tuple[str, ...] = ()
    ) -> Task: ...
    def update_status(self, task_id: str, status: TaskStatus) -> Task: ...
