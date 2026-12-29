"""Translate Yoke contracts to the optional mem-base SDK."""

import importlib
import math
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal, cast

from yoke.core.contracts import ExecutionContext
from yoke.memory.config import database_url, load_settings
from yoke.memory.extraction import input_digest
from yoke.memory.models import (
    ExtractionInput,
    MemoryHit,
    MemoryMutation,
    MemoryProfile,
    MemoryRecord,
    MemoryScope,
    MemoryScopeError,
    MemoryUnavailable,
    MutationResult,
    Provenance,
)
from yoke.memory.state import MemoryState


class MemBaseAdapter:
    def __init__(
        self,
        service: Any,
        *,
        scope_factory: Any,
        errors: tuple[type[Exception], ...],
    ):
        self._service, self._scope_factory = service, scope_factory
        self._errors = errors

    @classmethod
    def from_profile(cls, profile: MemoryProfile) -> "MemBaseAdapter":
        sdk = importlib.import_module("mem_base")
        errors = importlib.import_module("mem_base.errors")
        MemoryService, SDKScope = sdk.MemoryService, sdk.MemoryScope
        MemoryServiceConfig = sdk.MemoryServiceConfig
        SDKError = errors.MemoryError

        from yoke.memory.infrastructure import bounded_dsn, check_database

        settings = load_settings(profile)
        state = MemoryState(Path(profile.settings_path).parent.parent)
        dsn = bounded_dsn(database_url(state, profile.id, settings), settings.timeout)
        check_database(dsn, settings)
        llm: dict[str, Any] = {
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "base_url": settings.llm_url,
            "temperature": 0.0,
        }
        embedder: dict[str, Any] = {
            "provider": settings.embedder_provider,
            "model": settings.embedder_model,
            "base_url": settings.embedder_url,
            "embedding_dims": settings.dimensions,
        }
        for config in (llm, embedder):
            if config["provider"] == "openai_compatible":
                config.update(
                    api_key=os.environ.get("YOKE_MEMORY_API_KEY"), timeout_seconds=settings.timeout
                )
        try:
            config = MemoryServiceConfig(
                backend="mem0",
                backend_config={
                    "vector_store": {
                        "dsn": dsn,
                        "collection_name": settings.collection,
                        "embedding_dims": settings.dimensions,
                    },
                    "llm": llm,
                    "embedder": embedder,
                },
            )
            return cls(
                MemoryService(config),
                scope_factory=SDKScope,
                errors=(SDKError,),
            )
        except SDKError:
            raise MemoryUnavailable(
                "Memory provider initialization failed; run memory doctor."
            ) from None

    def _scope(self, scope: MemoryScope) -> Any:
        return self._scope_factory(account_id=scope.project_id)

    def _record(self, scope: MemoryScope, value: Any) -> MemoryRecord:
        if value.scope != self._scope(scope):
            raise MemoryScopeError("Memory record is unavailable in this project.")
        metadata = value.metadata
        sources: tuple[Provenance, ...] = ()
        try:
            if "session_id" in metadata:
                sources = (
                    Provenance(
                        str(metadata["session_id"]),
                        int(metadata["through_turn"]),
                        str(metadata["input_digest"]),
                    ),
                )
        except (KeyError, ValueError, TypeError):
            sources = ()
        kind = str(value.memory_type)
        if kind not in {"semantic", "episodic", "preference"} or len(value.content) > 64000:
            raise MemoryUnavailable("Memory provider returned an invalid or oversized record.")
        return MemoryRecord(
            str(value.id),
            scope,
            value.content,
            cast(Literal["semantic", "episodic", "preference"], kind),
            sources,
        )

    def extract(
        self,
        scope: MemoryScope,
        source: ExtractionInput,
        *,
        operation_id: str,
        context: ExecutionContext,
    ) -> MutationResult:
        context.check()
        try:
            result = self._service.add(
                [
                    message
                    for section, exchanges in (
                        ("previous_context", source.previous_context),
                        ("latest_exchange", (source.latest_exchange,)),
                    )
                    for exchange in exchanges
                    for message in (
                        {
                            "role": "user",
                            "content": (
                                f"{section} (turn {exchange.turn_index}):\n{exchange.user}"
                            ),
                        },
                        {"role": "assistant", "content": exchange.assistant},
                    )
                ],
                scope=self._scope(scope),
                metadata={
                    "operation_id": operation_id,
                    "session_id": source.session_id,
                    "through_turn": source.latest_exchange.turn_index,
                    "input_digest": input_digest(source),
                },
            )
            if result.scope != self._scope(scope):
                raise MemoryScopeError("Memory provider returned another scope after submission.")
            changes = tuple(
                MemoryMutation(str(item.id), self._event(str(item.event)), item.content)
                for item in result.results
            )
        except self._errors:
            return MutationResult(operation_id, "unknown", (), "memory_outcome_unknown")
        # The completed remote mutation is acknowledged even if the command deadline elapsed.
        return MutationResult(operation_id, "confirmed", changes)

    @staticmethod
    def _event(value: str) -> Literal["add", "update", "delete", "none"]:
        event = value.lower()
        if event not in {"add", "update", "delete", "none"}:
            raise MemoryUnavailable("Memory provider returned an invalid mutation event.")
        return cast(Literal["add", "update", "delete", "none"], event)

    def search(
        self, scope: MemoryScope, query: str, *, limit: int, context: ExecutionContext
    ) -> tuple[MemoryHit, ...]:
        context.check()
        try:
            hits = self._service.search(
                query, scope=self._scope(scope), combine_scopes=False, limit=limit
            )
            result = tuple(
                MemoryHit(self._record(scope, hit.record), float(hit.score)) for hit in hits
            )
            if any(not math.isfinite(hit.score) for hit in result):
                raise MemoryUnavailable("Memory provider returned an invalid score.")
        except self._errors:
            raise MemoryUnavailable("Memory search unavailable.") from None
        context.check()
        return result

    def list(
        self, scope: MemoryScope, *, limit: int, context: ExecutionContext
    ) -> tuple[MemoryRecord, ...]:
        context.check()
        try:
            records = tuple(
                self._record(scope, record)
                for record in self._service.list(scope=self._scope(scope), limit=limit)
            )
        except self._errors:
            raise MemoryUnavailable("Memory listing unavailable.") from None
        context.check()
        return records

    def get(
        self, scope: MemoryScope, record_id: str, *, context: ExecutionContext
    ) -> MemoryRecord | None:
        context.check()
        try:
            result = self._service.get(record_id)
            record = self._record(scope, result) if result else None
        except self._errors:
            raise MemoryUnavailable("Memory record unavailable.") from None
        context.check()
        return record

    def update(
        self,
        scope: MemoryScope,
        record_id: str,
        content: str,
        *,
        operation_id: str,
        source: Provenance | None,
        context: ExecutionContext,
    ) -> MutationResult:
        if self.get(scope, record_id, context=context) is None:
            raise MemoryScopeError("Memory record is unavailable in this project.")
        try:
            updated = self._service.update(
                record_id,
                content=content,
                metadata={
                    "operation_id": operation_id,
                    **(asdict(source) if source else {}),
                },
            )
        except self._errors:
            return MutationResult(operation_id, "unknown", (), "memory_outcome_unknown")
        record = self._record(scope, updated)
        return MutationResult(
            operation_id, "confirmed", (MemoryMutation(record_id, "update", record.content),)
        )

    def delete(
        self, scope: MemoryScope, record_id: str, *, operation_id: str, context: ExecutionContext
    ) -> MutationResult:
        if self.get(scope, record_id, context=context) is None:
            raise MemoryScopeError("Memory record is unavailable in this project.")
        try:
            self._service.delete(record_id)
        except self._errors:
            return MutationResult(operation_id, "unknown", (), "memory_outcome_unknown")
        return MutationResult(
            operation_id, "confirmed", (MemoryMutation(record_id, "delete", None),)
        )

    def close(self) -> None:
        try:
            self._service.close()
        except self._errors:
            raise MemoryUnavailable("Memory provider cleanup failed.") from None
