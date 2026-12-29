"""A read-only context source bound to a single project."""

from dataclasses import replace

from yoke.core.contracts import ExecutionContext
from yoke.memory.models import MemoryHit, MemoryUnavailable
from yoke.memory.service import ProjectMemory
from yoke.runtime.limits import RunBudget
from yoke.security.guardrails import GuardrailDenied, Guardrails


class MemoryRecall:
    def __init__(self, memory: ProjectMemory, guard: Guardrails) -> None:
        self.memory, self.guard = memory, guard

    def search(self, query: str, *, context: ExecutionContext | None) -> tuple[MemoryHit, ...]:
        if not query.strip():
            return ()
        try:
            text = self.guard.inspect(query, "input")
            if not isinstance(text, str):
                raise MemoryUnavailable("Memory query inspection failed.")
            hits = self.memory.search(text, limit=5, context=context or RunBudget(10))
            safe = []
            for hit in hits:
                content = self.guard.inspect(hit.record.content, "output")
                if isinstance(content, str):
                    safe.append(replace(hit, record=replace(hit.record, content=content)))
            return tuple(safe)
        except GuardrailDenied:
            raise MemoryUnavailable("Memory recall blocked by configured guardrails.") from None
