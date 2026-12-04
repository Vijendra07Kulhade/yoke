"""Trusted route definitions; credentials and processing grants stay separate."""

import json
import os
import stat
from collections.abc import Mapping
from pathlib import Path

from yoke.app.config import Settings
from yoke.providers.router import ModelRoute


def load_routes(path: Path, environment: Mapping[str, str]) -> dict[str, ModelRoute]:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 16384:
                raise ValueError()
            data = handle.read(16385)
        if len(data) > 16384:
            raise ValueError()
        value = json.loads(data)
        if (
            not isinstance(value, dict)
            or set(value) - {"local", "enterprise"}
            or "local" not in value
        ):
            raise ValueError()
        routes = {}
        for name, item in value.items():
            if (
                not isinstance(item, dict)
                or set(item)
                - {"provider", "model", "base_url", "supports_tools", "max_context_characters"}
                or item.get("provider") != {"local": "ollama", "enterprise": "gateway"}[name]
                or not isinstance(item.get("model"), str)
                or ("base_url" in item and not isinstance(item["base_url"], str))
            ):
                raise ValueError()
            # Do not reuse a global endpoint that may belong to the other route.
            configured = {key: val for key, val in environment.items() if key != "MODEL_BASE_URL"}
            configured.update(MODEL_PROVIDER=item["provider"], MODEL_NAME=item["model"])
            if "base_url" in item:
                configured["MODEL_BASE_URL"] = item["base_url"]
            routes[name] = ModelRoute(
                name,
                Settings.from_env(configured),
                item.get("supports_tools", False),
                item.get("max_context_characters", 12000),
            )
        return routes
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError):
        raise ValueError(
            "Invalid routing configuration; use trusted local/enterprise provider, model, endpoint and capability fields without credentials."
        ) from None


def resolve_routes(
    environment: Mapping[str, str],
    *,
    selection: str | None = None,
    config_path: Path | None = None,
    context_budget: int = 12000,
    saved: tuple[str, str] | None = None,
    custom_factory: bool = False,
) -> tuple[ModelRoute, dict[str, ModelRoute]]:
    routes = load_routes(config_path, environment) if config_path is not None else None
    saved_name = ("local" if saved[0] == "ollama" else "enterprise") if saved else None
    if saved_name is not None and selection is not None and selection != saved_name:
        raise ValueError("Resume retains its saved provider/model; a conflicting route is refused.")
    if routes is not None:
        name = selection or saved_name or "local"
        if name not in routes:
            raise ValueError("Selected route is not configured; no fallback was attempted.")
        route = routes[name]
        if saved and (route.settings.provider, route.settings.model) != saved:
            raise ValueError("Resume routing configuration must match the saved provider/model.")
        return route, routes
    configured = dict(environment)
    if saved:
        configured.update(MODEL_PROVIDER=saved[0], MODEL_NAME=saved[1])
    elif selection is not None:
        provider = {"local": "ollama", "enterprise": "gateway"}[selection]
        if "MODEL_PROVIDER" in configured and configured["MODEL_PROVIDER"] != provider:
            raise ValueError("--route conflicts with MODEL_PROVIDER; choose one consistent route.")
        configured["MODEL_PROVIDER"] = provider
    settings = Settings.from_env(configured)
    name = "local" if settings.provider == "ollama" else "enterprise"
    # Legacy mode preserves adapter verification, including Ollama's capability
    # probe. Injected host factories remain responsible for their adapter contract.
    tools = (
        settings.provider != "gateway"
        or custom_factory
        or configured.get("GATEWAY_SUPPORTS_TOOLS", "0") == "1"
    )
    route = ModelRoute(name, settings, tools, context_budget)
    return route, {name: route}
