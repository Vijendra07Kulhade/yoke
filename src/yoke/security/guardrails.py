"""Tutorial policy enforcement, synthetic detection, and content-free auditing.

Identity and labels are operator supplied, not enterprise authentication/classification.
"""

import json
import re
from collections import deque
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from yoke.core.contracts import ExecutionContext, ModelProvider, ModelRequest, ModelResponse
from yoke.core.errors import ExecutionError


class Label(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    RESTRICTED = "restricted"


@dataclass(frozen=True)
class PrincipalContext:
    identifier: str = "tutorial-user"


@dataclass(frozen=True)
class ResourceContext:
    source: str
    label: Label


_REASONS = frozenset(
    {
        "allowed",
        "permission_denied",
        "approval_required",
        "restricted_remote",
        "remote_not_granted",
        "policy_unavailable",
        "sensitive_denied",
        "sensitive_redacted",
        "sensitive_allowed",
        "audit_unavailable",
        "inspection_unavailable",
    }
)
_ACTIONS = frozenset(
    {
        "read",
        "tool",
        "write",
        "egress",
        "input",
        "tool_result",
        "output",
        "task_list",
        "task_get",
        "task_create",
        "task_update",
        "task_link",
    }
)


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason_code: str
    policy_version: str = "tutorial-v1"

    def __post_init__(self) -> None:
        if (
            type(self.allowed) is not bool
            or self.reason_code not in _REASONS
            or self.policy_version != "tutorial-v1"
        ):
            raise ValueError("Invalid policy decision.")


class PolicyEvaluator(Protocol):
    def evaluate(
        self,
        principal: PrincipalContext,
        resource: ResourceContext,
        action: str,
        *,
        provider: str,
        tool: str,
    ) -> PolicyDecision: ...


class DataInspector(Protocol):
    def inspect(self, text: str) -> tuple[str, bool]:
        """Return redacted text and whether any synthetic pattern matched."""
        ...


class AuditSink(Protocol):
    def append(self, action: str, decision: PolicyDecision) -> None: ...


class MemoryAuditSink:
    """Bounded, content-free local audit; not durable or centralized enterprise audit."""

    def __init__(self) -> None:
        self._records: deque[dict[str, object]] = deque(maxlen=256)

    @property
    def records(self) -> tuple[dict[str, object], ...]:
        return tuple(dict(record) for record in self._records)

    def append(self, action: str, decision: PolicyDecision) -> None:
        if action not in _ACTIONS:
            raise ValueError("Unknown policy operation.")
        self._records.append(
            {
                "action": action,
                "allowed": decision.allowed,
                "reason_code": decision.reason_code,
                "policy_version": decision.policy_version,
            }
        )


@dataclass(frozen=True)
class LocalPolicy:
    label: Label = Label.INTERNAL
    remote_labels: frozenset[Label] = frozenset()
    readable: bool = True
    tools: frozenset[str] = frozenset(
        {"count_words", "get_current_time", "read_file", "list_files"}
    )
    inspection_action: str = "deny"

    def __post_init__(self) -> None:
        if (
            not isinstance(self.label, Label)
            or any(not isinstance(label, Label) for label in self.remote_labels)
            or type(self.readable) is not bool
            or self.inspection_action not in {"allow", "redact", "deny"}
        ):
            raise ValueError("Invalid local policy.")
        object.__setattr__(self, "remote_labels", frozenset(self.remote_labels))
        object.__setattr__(self, "tools", frozenset(self.tools))

    def evaluate(
        self,
        principal: PrincipalContext,
        resource: ResourceContext,
        action: str,
        *,
        provider: str = "",
        tool: str = "",
    ) -> PolicyDecision:
        reason = "allowed"
        if principal.identifier != "tutorial-user":
            reason = "permission_denied"
        elif action.startswith("task_"):
            # TaskService owns its explicit policy and approval gate. Merely
            # adding audit operation names must not grant generic permissions.
            reason = "permission_denied"
        elif action == "write":
            reason = "approval_required"
        elif action == "read" and not self.readable:
            reason = "permission_denied"
        elif action == "tool" and tool not in self.tools:
            reason = "permission_denied"
        elif action == "egress" and provider != "ollama":
            if resource.label == Label.RESTRICTED:
                reason = "restricted_remote"
            elif resource.label not in self.remote_labels:
                reason = "remote_not_granted"
        return PolicyDecision(reason == "allowed", reason)


class DemoInspector:
    """Intentionally narrow synthetic examples, not a general DLP detector."""

    def __init__(self, sample_id_pattern: str | None = None) -> None:
        patterns = [
            r"YOKE_TEST_KEY_[A-Za-z0-9]{16,}",
            r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        ]
        if sample_id_pattern is not None:
            if not sample_id_pattern or len(sample_id_pattern) > 128:
                raise ValueError("Sample ID pattern must contain 1 to 128 characters.")
            patterns.append(sample_id_pattern)
        try:
            self._patterns = tuple(re.compile(pattern) for pattern in patterns)
        except re.error:
            raise ValueError("Invalid sample ID pattern.") from None

    def inspect(self, text: str) -> tuple[str, bool]:
        found = False
        for pattern in self._patterns:
            text, count = pattern.subn("[REDACTED]", text)
            found |= count > 0
        return text, found


class GuardrailDenied(ExecutionError):
    def __init__(self, reason: str) -> None:
        safe = reason if reason in _REASONS else "policy_unavailable"
        super().__init__("Guardrail blocked operation: " + safe + ".", code="guardrail_denied")


class Guardrails:
    def __init__(
        self,
        evaluator: PolicyEvaluator | None,
        inspector: DataInspector,
        audit: AuditSink,
        *,
        label: Label | None = None,
        inspection_action: str | None = None,
    ) -> None:
        self.evaluator, self.inspector, self.audit = evaluator, inspector, audit
        self.resource = ResourceContext(
            "workspace-and-conversation",
            label
            if label is not None
            else (evaluator.label if isinstance(evaluator, LocalPolicy) else Label.INTERNAL),
        )
        self.inspection_action = inspection_action or (
            evaluator.inspection_action if isinstance(evaluator, LocalPolicy) else "deny"
        )
        if self.inspection_action not in {"allow", "redact", "deny"}:
            raise ValueError("Invalid inspection action.")

    def record(self, action: str, decision: PolicyDecision) -> None:
        try:
            self.audit.append(action, decision)
        except Exception:
            raise GuardrailDenied("audit_unavailable") from None
        if not decision.allowed:
            raise GuardrailDenied(decision.reason_code)

    def check(
        self,
        action: str,
        *,
        provider: str = "",
        tool: str = "",
        principal: PrincipalContext | None = None,
    ) -> None:
        try:
            if self.evaluator is None or action not in _ACTIONS:
                raise ValueError()
            decision = self.evaluator.evaluate(
                principal or PrincipalContext(), self.resource, action, provider=provider, tool=tool
            )
            if not isinstance(decision, PolicyDecision):
                raise ValueError()
        except Exception:
            decision = PolicyDecision(False, "policy_unavailable")
        self.record(action, decision)

    def inspect(self, value: object, action: str) -> object:
        self.check(action)
        try:
            encoded = json.dumps(value, ensure_ascii=True, allow_nan=False)
            sanitized, found = self.inspector.inspect(encoded)
            if not isinstance(sanitized, str) or type(found) is not bool:
                raise ValueError()
            result = json.loads(sanitized)
        except Exception:
            self.record(action, PolicyDecision(False, "inspection_unavailable"))
            raise AssertionError("unreachable")
        if found:
            mode = self.inspection_action
            self.record(
                action,
                PolicyDecision(
                    mode != "deny",
                    {
                        "deny": "sensitive_denied",
                        "redact": "sensitive_redacted",
                        "allow": "sensitive_allowed",
                    }[mode],
                ),
            )
            return result if mode == "redact" else value
        return value

    def messages(self, request: ModelRequest, action: str) -> ModelRequest:
        # Inspect the entire structured payload, including schemas, IDs, and reasoning.
        from dataclasses import asdict

        values = self.inspect(asdict(request), action)
        if values == asdict(request):
            return request
        # Rebuild through validated records; never silently change routing/tool metadata.
        assert isinstance(values, dict)
        original = json.loads(json.dumps(asdict(request)))
        assert isinstance(original, dict)
        for before, after in zip(original["messages"], values["messages"], strict=True):
            for key in before:
                if key not in {"content", "reasoning"} and before[key] != after[key]:
                    self.record(action, PolicyDecision(False, "sensitive_denied"))
        if original["tools"] != values["tools"]:
            self.record(action, PolicyDecision(False, "sensitive_denied"))
        return replace(
            request,
            messages=tuple(
                replace(message, content=changed["content"], reasoning=changed["reasoning"])
                for message, changed in zip(request.messages, values["messages"], strict=True)
            ),
        )


class GuardedProvider:
    def __init__(self, provider: ModelProvider, guard: Guardrails, provider_name: str) -> None:
        self.provider, self.guard, self.provider_name = provider, guard, provider_name

    def complete(
        self, request: ModelRequest, *, context: ExecutionContext | None = None
    ) -> ModelResponse:
        self.guard.check("egress", provider=self.provider_name)
        prepared = self.guard.messages(request, "input")
        response = (
            self.provider.complete(prepared)
            if context is None
            else self.provider.complete(prepared, context=context)
        )
        # Include tool arguments and private reasoning in output inspection too.
        from dataclasses import asdict

        checked = self.guard.inspect(asdict(response), "output")
        if checked == asdict(response):
            return response
        assert isinstance(checked, dict)
        if checked["tool_calls"] != json.loads(json.dumps(asdict(response)))["tool_calls"]:
            self.guard.record("output", PolicyDecision(False, "sensitive_denied"))
        return replace(response, content=checked["content"], reasoning=checked["reasoning"])


def load_guardrails(path: Path | None = None) -> Guardrails:
    """Read a trusted operator file; never discover policy from workspace/model content."""
    if path is None:
        return Guardrails(LocalPolicy(), DemoInspector(), MemoryAuditSink())
    try:
        if path.is_symlink() or path.stat().st_size > 16384:
            raise ValueError()
        value = json.loads(path.read_text())
        if not isinstance(value, dict) or set(value) - {
            "label",
            "remote_labels",
            "readable",
            "tools",
            "inspection_action",
            "sample_id_pattern",
        }:
            raise ValueError()
        label = Label(value.get("label", "internal"))
        remote = value.get("remote_labels", [])
        tools = value.get("tools", ["count_words", "get_current_time", "read_file", "list_files"])
        if (
            not isinstance(remote, list)
            or not isinstance(tools, list)
            or any(not isinstance(item, str) for item in tools)
        ):
            raise ValueError()
        policy = LocalPolicy(
            label=label,
            remote_labels=frozenset(Label(item) for item in remote),
            readable=value.get("readable", True),
            tools=frozenset(tools),
            inspection_action=value.get("inspection_action", "deny"),
        )
        return Guardrails(policy, DemoInspector(value.get("sample_id_pattern")), MemoryAuditSink())
    except Exception:
        raise GuardrailDenied("policy_unavailable") from None
