"""Explicit task adapter selection; third-party backends are supplied by the host."""

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from types import MappingProxyType

from yoke.tasks.memory import MemoryTaskStore
from yoke.tasks.models import TaskStore, TaskStoreError

TaskStoreFactory = Callable[[], TaskStore]
_BUILTIN_STORES: Mapping[str, TaskStoreFactory] = MappingProxyType({"memory": MemoryTaskStore})
_BACKEND = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")


def task_store_identity(backend: str, scope: str) -> str:
    """Stable link identity for an adapter and its operator-configured store scope.

    Scope identifies a database or tenant/project, never a token. Hashing avoids
    persisting its raw text in sessions; it does not encrypt or authenticate it.
    """
    if (
        not isinstance(backend, str)
        or not _BACKEND.fullmatch(backend)
        or not isinstance(scope, str)
        or not scope.strip()
        or len(scope) > 4096
    ):
        raise ValueError("Task store identity needs a backend name and nonempty scope.")
    return hashlib.sha256(json.dumps([backend, scope], ensure_ascii=True).encode()).hexdigest()


def create_task_store(
    backend: str = "memory", *, adapters: Mapping[str, TaskStoreFactory] | None = None
) -> TaskStore:
    """Select only an explicit built-in or host-owned replacement factory mapping.

    Adapter implementations own credentials, backend field/status mappings, network
    or CLI timeouts, pagination, and safe errors. Construction must not install,
    initialize, create tasks, or migrate a store. There is no automatic fallback.
    """
    available = _BUILTIN_STORES if adapters is None else adapters
    if not isinstance(backend, str) or not _BACKEND.fullmatch(backend):
        raise TaskStoreError("task_backend_unavailable")
    factory = available.get(backend)
    if factory is None:
        raise TaskStoreError("task_backend_unavailable")
    try:
        return factory()
    except Exception:
        raise TaskStoreError("task_backend_unavailable") from None
