"""Explicit administrator configuration for the gateway destination and credential."""

import ipaddress
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from types import MappingProxyType

from yoke.security.credentials import BearerCredential

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
_PATH = re.compile(r"/[a-zA-Z0-9_./-]*\Z")
_HEADER = re.compile(r"[A-Za-z][A-Za-z0-9-]*\Z")
_RESERVED_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "host",
        "content-length",
        "content-type",
        "transfer-encoding",
        "connection",
    }
)


def _headers(value: object) -> Mapping[str, str]:
    if not isinstance(value, Mapping) or len(value) > 16:
        raise ValueError("Gateway headers must be an object with at most 16 fields.")
    result: dict[str, str] = {}
    seen = set()
    total = 0
    for name, item in value.items():
        if (
            not isinstance(name, str)
            or not _HEADER.fullmatch(name)
            or name.casefold() in _RESERVED_HEADERS
            or name.casefold() in seen
            or not isinstance(item, str)
            or any(not 32 <= ord(char) <= 126 for char in item)
        ):
            raise ValueError(
                "Gateway headers contain an invalid name/value, duplicate, or reserved override."
            )
        total += len(name) + len(item)
        seen.add(name.casefold())
        result[name] = item
    if total > 16384:
        raise ValueError("Gateway extra headers exceed the 16384-character limit.")
    return MappingProxyType(result)


def _destination(raw: str, *, allow_path: bool) -> tuple[str, str]:
    try:
        if (
            not isinstance(raw, str)
            or not raw
            or any(char.isspace() or ord(char) < 33 for char in raw)
        ):
            raise ValueError("Invalid URL text.")
        url = urlsplit(raw)
        host = url.hostname
        port = url.port
        if (
            url.scheme != "https"
            or not host
            or url.username is not None
            or url.password is not None
            or url.query
            or url.fragment
            or port == 0
        ):
            raise ValueError("Invalid origin.")
        try:
            address = ipaddress.ip_address(host)
            authority = f"[{address.compressed}]" if address.version == 6 else address.compressed
        except ValueError:
            if (
                not host.isascii()
                or len(host) > 253
                or any(not _LABEL.fullmatch(label) for label in host.split("."))
            ):
                raise ValueError("Invalid host.") from None
            authority = host.lower()
        origin = "https://" + authority + (f":{port}" if port not in {None, 443} else "")
        path = url.path.rstrip("/")
        if path and (
            not allow_path
            or not _PATH.fullmatch(path)
            or any(part in {"", ".", ".."} for part in path.split("/")[1:])
        ):
            raise ValueError("Invalid API base path.")
        return origin, path
    except (ValueError, TypeError) as exc:
        raise ValueError(
            "Gateway URLs must use HTTPS, a concrete host, and no credentials, query, fragment, or ambiguous path."
        ) from exc


@dataclass(frozen=True)
class GatewayConfig:
    allowed_origins: tuple[str, ...]
    api_key: str | None = field(default=None, repr=False)
    supports_tools: bool = False
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if not self.allowed_origins:
            raise ValueError("Set GATEWAY_ALLOWED_ORIGINS to explicitly approved HTTPS origins.")
        origins = tuple(
            _destination(origin, allow_path=False)[0] for origin in self.allowed_origins
        )
        if self.api_key is not None:
            BearerCredential(self.api_key)
        if type(self.supports_tools) is not bool:
            raise ValueError("Gateway tool support must be explicitly configured as a boolean.")
        object.__setattr__(self, "allowed_origins", tuple(dict.fromkeys(origins)))
        object.__setattr__(self, "headers", _headers(self.headers))

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "GatewayConfig":
        env = os.environ if environ is None else environ
        tools = env.get("GATEWAY_SUPPORTS_TOOLS", "0")
        if tools not in {"0", "1"}:
            raise ValueError("GATEWAY_SUPPORTS_TOOLS must be 0 or 1.")
        origins = env.get("GATEWAY_ALLOWED_ORIGINS", "")
        if not origins.strip() or any(not part.strip() for part in origins.split(",")):
            raise ValueError("Set GATEWAY_ALLOWED_ORIGINS to explicitly approved HTTPS origins.")
        try:
            headers = json.loads(env.get("GATEWAY_HEADERS_JSON", "{}"))
        except (ValueError, TypeError, RecursionError) as exc:
            raise ValueError("GATEWAY_HEADERS_JSON must be a valid JSON object.") from exc
        return cls(
            tuple(part.strip() for part in origins.split(",")),
            env.get("GATEWAY_API_KEY", ""),
            tools == "1",
            headers=headers,
        )

    def chat_url(self, base_url: str | None) -> str:
        if base_url is None:
            raise ValueError(
                "Set MODEL_BASE_URL to the approved gateway API base, including its version prefix."
            )
        origin, path = _destination(base_url, allow_path=True)
        if origin not in self.allowed_origins:
            raise ValueError("Gateway destination is not in GATEWAY_ALLOWED_ORIGINS.")
        return origin + path + "/chat/completions"
