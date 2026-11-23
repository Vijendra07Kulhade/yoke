"""Host-owned task operations, inspection, authorization and session linking."""

from dataclasses import asdict, replace
from typing import TYPE_CHECKING, Callable, TypeVar
from yoke.security.guardrails import Guardrails, PolicyDecision, PrincipalContext
from .models import (
    Task,
    TaskStatus,
    TaskLink,
    TaskStore,
    TaskStoreError,
    validate_task_id,
    _validate_content,
)
from .policy import TaskAccessPolicy

_T = TypeVar("_T")


class TaskService:
    """Host-owned typed entry points, not tools callable by a model.

    Approval is an explicit trusted control-plane input for the supplied operation;
    it is never inferred from conversation, stored notes, or a tool argument.
    """

    def __init__(
        self,
        store: TaskStore,
        guard: Guardrails,
        policy: TaskAccessPolicy | None,
        *,
        principal: PrincipalContext = PrincipalContext(),
    ) -> None:
        self.store, self.guard, self.policy, self.principal = store, guard, policy, principal

    def _authorize(self, action: str, approved: bool = False) -> None:
        self.guard.check("read")
        try:
            if self.policy is None:
                raise ValueError()
            decision = self.policy.evaluate(action, approved=approved, principal=self.principal)
            if not isinstance(decision, PolicyDecision):
                raise ValueError()
        except Exception:
            decision = PolicyDecision(False, "policy_unavailable")
        self.guard.record(action, decision)

    def _call(self, action: Callable[[], _T], *, mutation: bool = False) -> _T:
        try:
            return action()
        except TaskStoreError:
            raise
        except Exception:
            raise TaskStoreError(
                "task_outcome_unknown" if mutation else "task_store_failed"
            ) from None

    def _output(self, task: Task) -> Task:
        if not isinstance(task, Task):
            raise TaskStoreError()
        inspected = self.guard.inspect(asdict(task), "output")
        if inspected == asdict(task):
            return task
        assert isinstance(inspected, dict)
        if inspected["id"] != task.id or tuple(inspected["dependencies"]) != task.dependencies:
            self.guard.record("output", PolicyDecision(False, "sensitive_denied"))
        return replace(task, title=inspected["title"], notes=inspected["notes"])

    def list(self) -> tuple[Task, ...]:
        self._authorize("task_list")
        return tuple(self._output(task) for task in self._call(self.store.list))

    def get(self, task_id: str) -> Task:
        validate_task_id(task_id)
        self._authorize("task_get")
        return self._output(self._call(lambda: self.store.get(task_id)))

    def create(
        self,
        title: str,
        *,
        notes: str = "",
        dependencies: tuple[str, ...] = (),
        approved: bool = False,
    ) -> Task:
        self._authorize("task_create", approved)
        dependencies = _validate_content(title, notes, dependencies)
        title_value = self.guard.inspect(title, "input")
        notes_value = self.guard.inspect(notes, "input")
        assert isinstance(title_value, str) and isinstance(notes_value, str)
        return self._output(
            self._call(
                lambda: self.store.create(
                    title_value, notes=notes_value, dependencies=dependencies
                ),
                mutation=True,
            )
        )

    def update_status(self, task_id: str, status: TaskStatus, *, approved: bool = False) -> Task:
        validate_task_id(task_id)
        if not isinstance(status, TaskStatus):
            raise ValueError("Invalid task status.")
        self._authorize("task_update", approved)
        return self._output(
            self._call(lambda: self.store.update_status(task_id, status), mutation=True)
        )

    def link(self, session: "Session", task_id: str, *, approved: bool = False) -> "Session":
        self._authorize("task_link", approved)
        self.get(task_id)
        link = TaskLink(self.store.store_id, task_id)
        return replace(session, task_links=tuple(dict.fromkeys((*session.task_links, link))))


if TYPE_CHECKING:
    from yoke.storage.sessions import Session
