"""Bounded keyword search of an explicitly selected Markdown/Obsidian vault."""

import json
import re
from pathlib import Path

from yoke.knowledge.models import KnowledgeError, KnowledgeHit
from yoke.security.guardrails import Guardrails, GuardrailDenied, load_guardrails
from yoke.security.policy import PolicyDenied, ToolPolicy
from yoke.tools.workspace import WorkspaceFiles


def _terms(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold()))


class MarkdownKnowledgeStore:
    def __init__(
        self,
        vault_root: Path,
        *,
        max_file_bytes: int = 65536,
        max_entries: int = 1000,
        max_results: int = 3,
        max_context_characters: int = 3000,
        guard: Guardrails | None = None,
    ) -> None:
        if not isinstance(vault_root, Path):
            raise ValueError("Knowledge retrieval requires one explicit vault directory.")
        if any(
            type(value) is not int or value < 1 for value in (max_results, max_context_characters)
        ):
            raise ValueError("Knowledge limits must be positive integers.")
        self.guard = guard if guard is not None else load_guardrails()
        self.files = WorkspaceFiles(
            ToolPolicy(
                vault_root,
                allowed_tools=frozenset({"read_file", "list_files"}),
                max_file_bytes=max_file_bytes,
                max_entries=max_entries,
                guard=self.guard,
            )
        )
        self.max_entries = max_entries
        self.max_results = max_results
        self.max_context_characters = max_context_characters

    def search(self, query: str) -> tuple[KnowledgeHit, ...]:
        if not isinstance(query, str) or len(query) > 4096:
            raise KnowledgeError("Knowledge query exceeds the 4096-character limit.")
        terms = _terms(query)
        if not terms:
            return ()
        try:
            self.guard.check("read")
            checked = self.guard.inspect(query, "input")
            assert isinstance(checked, str)
            terms = _terms(checked)
            hits: list[KnowledgeHit] = []
            pending = ["."]
            inspected = 0
            while pending:
                entries = self.files.list_files(pending.pop())["entries"]
                inspected += len(entries)
                if inspected > self.max_entries:
                    raise KnowledgeError("Vault exceeds the configured entry limit.")
                for entry in entries:
                    path = entry["path"]
                    # Hidden vault configuration, caches, aliases, and attachments
                    # are never knowledge sources. Do not follow symlink directories.
                    if any(part.startswith(".") for part in Path(path).parts):
                        continue
                    if entry["type"] == "directory":
                        pending.append(path)
                        continue
                    if entry["type"] != "file" or Path(path).suffix.casefold() != ".md":
                        continue
                    try:
                        document = self.files.read_document(path)
                    except PolicyDenied as exc:
                        if exc.code == "limit_exceeded":
                            continue
                        raise
                    # Inspect the path too: it will become model-facing provenance.
                    if self.guard.inspect(path, "tool_result") != path:
                        raise KnowledgeError("Knowledge source metadata requires sanitization.")
                    content = document["content"]
                    name_score = 3 * len(terms & _terms(Path(path).stem))
                    best: KnowledgeHit | None = None
                    offsets = set(range(0, max(1, len(content)), 800))
                    # Include a complete matching token if a fixed chunk cuts it.
                    for match in re.finditer(r"\w+", content):
                        if (
                            match.group().casefold() in terms
                            and match.end() - match.start() <= 800
                            and match.end() > (match.start() // 800 + 1) * 800
                        ):
                            offsets.add(match.start())
                    for offset in sorted(offsets):
                        excerpt = content[offset : offset + 800]
                        score = name_score + len(terms & _terms(excerpt))
                        if score and (best is None or score > best.score):
                            start = content.count("\n", 0, offset) + 1
                            end = start + excerpt.count("\n") - int(excerpt.endswith("\n"))
                            best = KnowledgeHit(path, excerpt, start, end, score)
                    if best is not None:
                        hits.append(best)
                        # Keep memory proportional to result limit, not vault size.
                        hits.sort(key=lambda hit: (-hit.score, hit.path, hit.start_line))
                        del hits[self.max_results :]
            selected: list[KnowledgeHit] = []
            for hit in hits:
                encoded = json.dumps(
                    [item.to_dict() for item in (*selected, hit)], ensure_ascii=False
                )
                if len(encoded) <= self.max_context_characters:
                    selected.append(hit)
            return tuple(selected)
        except (PolicyDenied, GuardrailDenied):
            raise KnowledgeError("Knowledge access denied by file or inspection policy.") from None
