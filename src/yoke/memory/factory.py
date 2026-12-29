"""Explicit factory selection, with lazy optional SDK loading."""

from yoke.memory.models import MemoryBackend, MemoryFactories, MemoryProfile, MemoryUnavailable


def require_extra() -> None:
    from importlib.util import find_spec

    if any(find_spec(name) is None for name in ("mem_base", "mem0", "psycopg2")):
        raise MemoryUnavailable(
            "Install memory support with python -m pip install 'yoke[mem-base]'."
        )


def create_memory_backend(
    profile: MemoryProfile, *, adapters: MemoryFactories | None = None
) -> MemoryBackend:
    if adapters is not None:
        factory = adapters.get(profile.backend)
        if factory is None:
            raise MemoryUnavailable("Configured memory provider is unavailable.")
        return factory(profile)
    if profile.backend != "mem-base":
        raise MemoryUnavailable("Configured memory provider is unavailable.")
    require_extra()
    from yoke.memory.adapters.mem_base import MemBaseAdapter

    return MemBaseAdapter.from_profile(profile)
