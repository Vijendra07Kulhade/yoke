"""Explicit task permissions and trusted host approvals."""

from dataclasses import dataclass
from yoke.security.guardrails import PolicyDecision, PrincipalContext


@dataclass(frozen=True)
class TaskAccessPolicy:
    allow_writes: bool = False

    def __post_init__(self) -> None:
        if type(self.allow_writes) is not bool:
            raise ValueError("Task write permission must be a boolean.")

    def evaluate(
        self, action: str, *, approved: bool, principal: PrincipalContext
    ) -> PolicyDecision:
        reason = "allowed"
        if principal.identifier != "tutorial-user" or action not in {
            "task_list",
            "task_get",
            "task_create",
            "task_update",
            "task_link",
        }:
            reason = "permission_denied"
        elif action in {"task_create", "task_update", "task_link"}:
            if not self.allow_writes:
                reason = "permission_denied"
            elif approved is not True:
                reason = "approval_required"
        return PolicyDecision(reason == "allowed", reason)
