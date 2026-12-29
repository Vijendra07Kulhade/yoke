"""A fixed project scope and durable, content-free mutation receipts."""

from collections.abc import Callable
from dataclasses import asdict
from uuid import uuid4

from yoke.core.contracts import ExecutionContext
from yoke.memory.extraction import extraction_input, input_digest
from yoke.memory.models import (
    MemoryBackend,
    MemoryError,
    MemoryHit,
    MemoryRecord,
    MemoryScope,
    MemoryScopeError,
    MutationResult,
)
from yoke.memory.state import MemoryState
from yoke.storage.sessions import Session


class ProjectMemory:
    def __init__(
        self,
        scope: MemoryScope,
        backend: MemoryBackend,
        state: MemoryState,
        *,
        max_extraction_characters: int = 64000,
    ) -> None:
        self.scope, self.backend, self.state = scope, backend, state
        self.max_extraction_characters = max_extraction_characters

    def _mutate(
        self,
        action: str,
        call: Callable[[str], MutationResult],
        *,
        source: dict[str, object] | None = None,
    ) -> MutationResult:
        operation = uuid4().hex
        receipt: dict[str, object] = {
            "operation_id": operation,
            **asdict(self.scope),
            "action": action,
            "state": "submitted",
            "record_ids": [],
            **(source or {}),
        }
        with self.state.writer(self.scope.profile_id):
            self.state.write("operations", operation, receipt)
            result = MutationResult(operation, "unknown", (), "memory_outcome_unknown")
            try:
                candidate = call(operation)
                if candidate.operation_id != operation:
                    raise MemoryError("Memory provider returned an inconsistent operation ID.")
                result = candidate
                return result
            finally:
                receipt.update(
                    state=result.status,
                    record_ids=[m.id for m in result.changes],
                    error_code=result.error_code,
                )
                try:
                    self.state.write("operations", operation, receipt)
                except (OSError, MemoryError):
                    raise MemoryError(
                        f"Memory operation {operation} outcome/durability is uncertain. "
                        "Inspect the backend before retrying."
                    ) from None

    def extract(self, session: Session, *, context: ExecutionContext) -> MutationResult:
        source = extraction_input(session, max_characters=self.max_extraction_characters)
        context.check()
        return self._mutate(
            "extract",
            lambda operation: self.backend.extract(
                self.scope, source, operation_id=operation, context=context
            ),
            source={
                "session_id": session.id,
                "through_turn": source.latest_exchange.turn_index,
                "input_digest": input_digest(source),
            },
        )

    def search(self, query: str, *, limit: int, context: ExecutionContext) -> tuple[MemoryHit, ...]:
        if not query.strip() or type(limit) is not int or not 1 <= limit <= 100:
            raise MemoryError("Search requires text and a limit between 1 and 100.")
        context.check()
        hits = self.backend.search(self.scope, query, limit=limit, context=context)
        if any(hit.record.scope != self.scope for hit in hits):
            raise MemoryScopeError("Provider returned a different memory scope.")
        context.check()
        return hits[:limit]

    def list(self, *, limit: int, context: ExecutionContext) -> tuple[MemoryRecord, ...]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise MemoryError("List limit must be between 1 and 100.")
        context.check()
        records = self.backend.list(self.scope, limit=limit, context=context)
        if any(record.scope != self.scope for record in records):
            raise MemoryScopeError("Provider returned a different memory scope.")
        context.check()
        return records[:limit]

    def get(self, record_id: str, *, context: ExecutionContext) -> MemoryRecord | None:
        context.check()
        result = self.backend.get(self.scope, record_id, context=context)
        if result is not None and result.scope != self.scope:
            raise MemoryScopeError("Memory record is unavailable in this project.")
        context.check()
        return result

    def update(self, record_id: str, content: str, *, context: ExecutionContext) -> MutationResult:
        if self.get(record_id, context=context) is None:
            raise MemoryScopeError("Memory record is unavailable in this project.")
        if not content.strip():
            raise MemoryError("Replacement content must not be empty.")
        context.check()
        return self._mutate(
            "update",
            lambda operation: self.backend.update(
                self.scope, record_id, content, operation_id=operation, source=None, context=context
            ),
            source={"target_id": record_id},
        )

    def forget(self, record_id: str, *, context: ExecutionContext) -> MutationResult:
        if self.get(record_id, context=context) is None:
            raise MemoryScopeError("Memory record is unavailable in this project.")
        context.check()
        return self._mutate(
            "delete",
            lambda operation: self.backend.delete(
                self.scope, record_id, operation_id=operation, context=context
            ),
            source={"target_id": record_id},
        )

    def close(self) -> None:
        self.backend.close()
