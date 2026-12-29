"""Standard-library memory contracts. SDK types stay in adapters."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import math
import re
from typing import Literal, Protocol

from yoke.core.contracts import ExecutionContext
from yoke.core.errors import HarnessError


class MemoryError(HarnessError):
    code = "memory_error"


class MemoryUnavailable(MemoryError):
    code = "memory_unavailable"


class MemoryScopeError(MemoryError):
    code = "memory_scope"


class MemoryUnsupported(MemoryError):
    code = "memory_unsupported"


@dataclass(frozen=True)
class MemoryScope:
    profile_id: str
    project_id: str

    def __post_init__(self) -> None:
        if any(
            not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value)
            for value in (self.profile_id, self.project_id)
        ):
            raise ValueError("Invalid memory scope identifier.")


@dataclass(frozen=True)
class Exchange:
    turn_index: int
    user: str
    assistant: str


@dataclass(frozen=True)
class ExtractionInput:
    session_id: str
    latest_exchange: Exchange
    previous_context: tuple[Exchange, ...]


@dataclass(frozen=True)
class Provenance:
    session_id: str
    through_turn: int
    input_digest: str

    def __post_init__(self) -> None:
        if (
            not re.fullmatch(r"[0-9a-f]{32}", self.session_id)
            or type(self.through_turn) is not int
            or self.through_turn < 1
            or not re.fullmatch(r"[0-9a-f]{64}", self.input_digest)
        ):
            raise ValueError("Invalid memory provenance.")


@dataclass(frozen=True)
class MemoryRecord:
    id: str
    scope: MemoryScope
    content: str
    kind: Literal["semantic", "episodic", "preference"]
    sources: tuple[Provenance, ...] = ()

    def __post_init__(self) -> None:
        if (
            not isinstance(self.id, str)
            or not self.id
            or len(self.id) > 256
            or not isinstance(self.content, str)
            or len(self.content) > 64000
            or self.kind not in {"semantic", "episodic", "preference"}
        ):
            raise MemoryUnavailable("Memory provider returned an invalid record.")


@dataclass(frozen=True)
class MemoryHit:
    record: MemoryRecord
    score: float

    def __post_init__(self) -> None:
        if type(self.score) not in {int, float} or not math.isfinite(self.score):
            raise MemoryUnavailable("Memory provider returned an invalid score.")


@dataclass(frozen=True)
class MemoryMutation:
    id: str
    event: Literal["add", "update", "delete", "none"]
    content: str | None


@dataclass(frozen=True)
class MutationResult:
    operation_id: str
    status: Literal["confirmed", "failed", "unknown"]
    changes: tuple[MemoryMutation, ...]
    error_code: str | None = None

    def __post_init__(self) -> None:
        if self.status not in {"confirmed", "failed", "unknown"}:
            raise MemoryUnavailable("Memory provider returned an invalid outcome.")
        if self.error_code is not None and not re.fullmatch(
            r"memory_[a-z_]{1,64}", self.error_code
        ):
            raise MemoryUnavailable("Memory provider returned an invalid error code.")


@dataclass(frozen=True)
class MemoryProfile:
    id: str
    backend: str
    settings_path: str


class MemoryBackend(Protocol):
    def extract(
        self,
        scope: MemoryScope,
        source: ExtractionInput,
        *,
        operation_id: str,
        context: ExecutionContext,
    ) -> MutationResult: ...
    def search(
        self, scope: MemoryScope, query: str, *, limit: int, context: ExecutionContext
    ) -> tuple[MemoryHit, ...]: ...
    def list(
        self, scope: MemoryScope, *, limit: int, context: ExecutionContext
    ) -> tuple[MemoryRecord, ...]: ...
    def get(
        self, scope: MemoryScope, record_id: str, *, context: ExecutionContext
    ) -> MemoryRecord | None: ...
    def update(
        self,
        scope: MemoryScope,
        record_id: str,
        content: str,
        *,
        operation_id: str,
        source: Provenance | None,
        context: ExecutionContext,
    ) -> MutationResult: ...
    def delete(
        self, scope: MemoryScope, record_id: str, *, operation_id: str, context: ExecutionContext
    ) -> MutationResult: ...
    def close(self) -> None: ...


class RecallSource(Protocol):
    def search(self, query: str, *, context: ExecutionContext | None) -> tuple[MemoryHit, ...]: ...


MemoryBackendFactory = Callable[[MemoryProfile], MemoryBackend]
MemoryFactories = Mapping[str, MemoryBackendFactory]
