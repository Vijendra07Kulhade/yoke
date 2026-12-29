"""Validated memory profiles and explicit workspace binding."""

import hashlib
import ipaddress
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from yoke.memory.models import MemoryError, MemoryProfile, MemoryScope
from yoke.memory.state import MemoryState, valid_name


@dataclass(frozen=True)
class Settings:
    mode: str = "local"
    port: int = 55432
    collection: str = "yoke_memory"
    llm_provider: str = "ollama"
    llm_model: str = "llama3.2"
    llm_url: str = "http://localhost:11434"
    embedder_provider: str = "ollama"
    embedder_model: str = "nomic-embed-text"
    embedder_url: str = "http://localhost:11434"
    dimensions: int = 768
    timeout: float = 10.0

    def __post_init__(self) -> None:
        if self.mode not in {"local", "external"}:
            raise MemoryError("Unknown database mode.")
        if type(self.port) is not int or not 1024 <= self.port <= 65535:
            raise MemoryError("Memory port must be between 1024 and 65535.")
        if type(self.dimensions) is not int or self.dimensions <= 0:
            raise MemoryError("Embedding dimensions must be positive.")
        if type(self.timeout) not in {int, float} or not 0 < self.timeout <= 300:
            raise MemoryError("Memory timeout must be between 0 and 300 seconds.")
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", self.collection):
            raise MemoryError("Collection must be a lowercase SQL identifier, up to 48 characters.")
        for provider, model, url in (
            (self.llm_provider, self.llm_model, self.llm_url),
            (self.embedder_provider, self.embedder_model, self.embedder_url),
        ):
            parsed = urlsplit(url)
            if provider not in {"ollama", "openai_compatible"} or not model.strip():
                raise MemoryError("Configure a supported memory provider and model.")
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.query
                or parsed.fragment
            ):
                raise MemoryError("Model URLs require HTTP(S), a host and no credentials.")

    @property
    def remote(self) -> bool:
        for url in (self.llm_url, self.embedder_url):
            host = urlsplit(url).hostname
            if host == "localhost":
                continue
            try:
                if ipaddress.ip_address(host or "").is_loopback:
                    continue
            except ValueError:
                pass
            return True
        return self.mode == "external"


def state_from_environment() -> MemoryState:
    return MemoryState(Path(os.environ.get("YOKE_MEMORY_HOME", str(Path.home() / ".yoke/memory"))))


def save_profile(state: MemoryState, name: str, settings: Settings) -> MemoryProfile:
    valid_name(name)
    previous = state.read("profiles", name)
    if previous is not None and previous.get("settings") != asdict(settings):
        raise MemoryError("Profile already exists with different settings. Use a new profile.")
    state.write("profiles", name, {"id": name, "backend": "mem-base", "settings": asdict(settings)})
    return MemoryProfile(name, "mem-base", str(state.path("profiles", name)))


def load_settings(profile: MemoryProfile) -> Settings:
    path = Path(profile.settings_path)
    state = MemoryState(path.parent.parent)
    if path != state.path("profiles", profile.id):
        raise MemoryError("Profile configuration path is invalid.")
    value = state.read("profiles", profile.id)
    if value is None or value.get("id") != profile.id or value.get("backend") != profile.backend:
        raise MemoryError("Memory profile is missing or inconsistent.")
    try:
        return Settings(**value["settings"])
    except (KeyError, TypeError, ValueError):
        raise MemoryError("Memory profile settings are invalid.") from None


def profile_for(state: MemoryState, name: str) -> MemoryProfile:
    data = state.read("profiles", name)
    if data is None:
        raise MemoryError("Memory profile is not initialized. Run yoke memory init first.")
    return MemoryProfile(name, str(data.get("backend", "")), str(state.path("profiles", name)))


def workspace_key(workspace: Path) -> str:
    return hashlib.sha256(str(workspace.resolve()).encode()).hexdigest()


def bind_project(state: MemoryState, workspace: Path, profile_id: str, *, enabled: bool) -> None:
    profile_for(state, profile_id)
    key = workspace_key(workspace)
    old = state.read("projects", key)
    if old is not None and old["profile_id"] != profile_id:
        raise MemoryError("Workspace is bound to another profile; migration must be explicit.")
    state.write(
        "projects",
        key,
        {
            "project_id": old["project_id"] if old else uuid4().hex,
            "canonical_workspace": str(workspace.resolve()),
            "profile_id": profile_id,
            "enabled": enabled,
        },
    )


def project_scope(state: MemoryState, workspace: Path) -> MemoryScope | None:
    data = state.read("projects", workspace_key(workspace))
    if data is None or not data.get("enabled"):
        return None
    if data.get("canonical_workspace") != str(workspace.resolve()):
        raise MemoryError("Workspace binding mismatch.")
    return MemoryScope(valid_name(data["profile_id"]), valid_name(data["project_id"]))


def database_url(state: MemoryState, profile_id: str, settings: Settings) -> str:
    if settings.mode == "external":
        dsn = os.environ.get("YOKE_MEMORY_DATABASE_URL", "")
        if not dsn.startswith(("postgresql://", "postgres://")):
            raise MemoryError("Set YOKE_MEMORY_DATABASE_URL to the external PostgreSQL URL.")
        return dsn
    credentials = state.read("credentials", profile_id)
    if credentials is None:
        raise MemoryError("Local database credentials are missing.")
    password = credentials["password"]
    return f"postgresql://yoke:{password}@127.0.0.1:{settings.port}/yoke"
