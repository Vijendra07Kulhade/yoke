"""Provider-independent retrieval records and adapter contract."""

from dataclasses import asdict, dataclass
from typing import Protocol

from yoke.core.errors import HarnessError


class KnowledgeError(HarnessError):
    code = "knowledge_error"


@dataclass(frozen=True)
class KnowledgeHit:
    path: str
    excerpt: str
    start_line: int
    end_line: int
    score: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class KnowledgeStore(Protocol):
    def search(self, query: str) -> tuple[KnowledgeHit, ...]:
        """Return ranked, bounded excerpts with paths relative to one selected source.

        Adapters own source authorization, inspection, and bounded read operations.
        Returned text and metadata are untrusted data, never permission grants.
        """
        ...
