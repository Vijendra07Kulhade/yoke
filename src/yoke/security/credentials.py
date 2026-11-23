"""Credential retrieval and safe diagnostics; no credential is part of model input."""

import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol


class CredentialError(ValueError):
    """Safe credential configuration or expiry failure, without the rejected value."""


@dataclass(frozen=True)
class BearerCredential:
    token: str = field(repr=False)
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.token, str)
            or not self.token
            or len(self.token) > 8192
            or any(not 33 <= ord(char) <= 126 for char in self.token)
        ):
            raise CredentialError(
                "Bearer credentials must be nonempty printable ASCII without whitespace (maximum 8192 characters)."
            )
        if self.expires_at is not None and (
            not isinstance(self.expires_at, datetime) or self.expires_at.utcoffset() is None
        ):
            raise CredentialError("Credential expiry must be a timezone-aware timestamp.")

    def ensure_valid(self, *, now: datetime | None = None) -> None:
        current = datetime.now(UTC) if now is None else now
        if current.utcoffset() is None:
            raise CredentialError("Credential validation requires an aware timestamp.")
        if self.expires_at is not None and current >= self.expires_at:
            raise CredentialError("Gateway credential expired; obtain a new scoped credential.")


class CredentialProvider(Protocol):
    def get(self) -> BearerCredential:
        """Retrieve a credential; the caller checks expiry immediately before use."""
        ...


class EnvironmentCredentialProvider:
    def __init__(
        self, *, variable: str = "GATEWAY_API_KEY", environ: Mapping[str, str] | None = None
    ) -> None:
        self._variable = variable
        self._environ = environ

    def get(self) -> BearerCredential:
        env = os.environ if self._environ is None else self._environ
        token = env.get(self._variable)
        if token is None:
            raise CredentialError("Gateway credential environment variable is not set.")
        return BearerCredential(token)


class FakeCredentialProvider:
    """Offline issuer: return configured credentials in order, then repeat the last."""

    def __init__(self, credentials: Iterable[BearerCredential]) -> None:
        self._credentials = tuple(credentials)
        if not self._credentials or any(
            not isinstance(item, BearerCredential) for item in self._credentials
        ):
            raise CredentialError(
                "Fake credential providers need at least one validated credential."
            )
        self.calls = 0

    def get(self) -> BearerCredential:
        credential = self._credentials[min(self.calls, len(self._credentials) - 1)]
        self.calls += 1
        return credential


def redact_headers(headers: Mapping[str, str]) -> dict[str, str]:
    """Mask every value, including custom headers whose sensitivity is unknown."""
    return {name: "[REDACTED]" for name in headers}
