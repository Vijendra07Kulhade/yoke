"""Provider-neutral model selection with backwards-compatible Ollama variables."""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


def state_directory(kind: str) -> str:
    """Prefer Yoke settings, retaining access to an existing legacy store."""
    suffix = {"sessions": "SESSION_DIR", "events": "EVENT_DIR"}[kind]
    for name in (f"YOKE_{suffix}", f"VK_HARNESS_{suffix}"):
        if name in os.environ:
            return os.environ[name]
    root = Path.cwd()
    current = root / ".yoke" / kind
    legacy = root / ".vk_harness" / kind
    return str(legacy if not current.exists() and legacy.exists() else current)


@dataclass(frozen=True)
class Settings:
    model: str
    base_url: str | None = None
    provider: str = "ollama"
    request_timeout: float = 120.0
    max_response_bytes: int = 4 * 1024 * 1024
    run_timeout: float = 300.0

    def __post_init__(self) -> None:
        if not self.model.strip():
            hint = " (or OLLAMA_MODEL from 'ollama list')" if self.provider == "ollama" else ""
            raise ValueError(f"Set MODEL_NAME{hint} to the model to use.")
        if not self.provider.strip():
            raise ValueError("MODEL_PROVIDER must not be empty.")
        if (
            type(self.request_timeout) not in {int, float}
            or not math.isfinite(self.request_timeout)
            or self.request_timeout <= 0
        ):
            raise ValueError("Request timeout must be a positive finite number of seconds.")
        if type(self.max_response_bytes) is not int or self.max_response_bytes < 1:
            raise ValueError("Response byte limit must be a positive integer.")
        if (
            type(self.run_timeout) not in {int, float}
            or not math.isfinite(self.run_timeout)
            or self.run_timeout <= 0
        ):
            raise ValueError("Run timeout must be a positive finite number of seconds.")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if environ is None else environ
        provider = env.get("MODEL_PROVIDER", "ollama")
        legacy_model = env.get("OLLAMA_MODEL", "") if provider == "ollama" else ""
        legacy_url = (
            env.get("OLLAMA_BASE_URL", "http://localhost:11434") if provider == "ollama" else None
        )
        try:
            timeout = float(env.get("MODEL_REQUEST_TIMEOUT", "120"))
            max_response_bytes = int(env.get("MODEL_MAX_RESPONSE_BYTES", "4194304"))
            run_timeout = float(
                env.get("YOKE_RUN_TIMEOUT", env.get("VK_HARNESS_RUN_TIMEOUT", "300"))
            )
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "MODEL_REQUEST_TIMEOUT and YOKE_RUN_TIMEOUT must be finite seconds; MODEL_MAX_RESPONSE_BYTES must be an integer."
            ) from exc
        return cls(
            model=env.get("MODEL_NAME", legacy_model),
            base_url=env.get("MODEL_BASE_URL", legacy_url),
            provider=provider,
            request_timeout=timeout,
            max_response_bytes=max_response_bytes,
            run_timeout=run_timeout,
        )
