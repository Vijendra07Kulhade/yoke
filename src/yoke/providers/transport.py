"""HTTP bytes and connection lifecycle, independent of model response formats."""

from collections.abc import Mapping
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPResponse, HTTPSConnection
from typing import Protocol
from urllib.parse import urlsplit

from yoke.core.contracts import ExecutionContext
from yoke.core.errors import ResponseLimitError


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: bytes


class HttpTransport(Protocol):
    def post(
        self,
        url: str,
        *,
        body: bytes,
        headers: Mapping[str, str],
        timeout: float,
        max_response_bytes: int = 4 * 1024 * 1024,
        context: ExecutionContext | None = None,
    ) -> HttpResponse:
        """POST once; omit non-200 bodies and propagate connection/protocol errors.

        The caller owns endpoint policy. Implementations must not follow redirects
        or use environment proxies, and must release connections even on failure.
        """
        ...


class StdlibHttpTransport:
    def post(
        self,
        url: str,
        *,
        body: bytes,
        headers: Mapping[str, str],
        timeout: float,
        max_response_bytes: int = 4 * 1024 * 1024,
        context: ExecutionContext | None = None,
    ) -> HttpResponse:
        endpoint = urlsplit(url)
        if type(max_response_bytes) is not int or max_response_bytes < 1:
            raise ValueError("Response byte limit must be a positive integer.")
        if context is not None:
            timeout = min(timeout, context.remaining())
        if endpoint.scheme not in {"http", "https"} or endpoint.hostname is None:
            raise ValueError("HTTP transport requires an HTTP(S) URL with a host.")
        connection_type = HTTPSConnection if endpoint.scheme == "https" else HTTPConnection
        connection = connection_type(endpoint.hostname, endpoint.port, timeout=timeout)
        path = endpoint.path or "/"
        if endpoint.query:
            path += "?" + endpoint.query
        try:
            # http.client neither uses environment proxies nor follows redirects.
            connection.request("POST", path, body=body, headers=dict(headers))
            response = connection.getresponse()
            response_body = (
                self._read_body(response, connection, timeout, max_response_bytes, context)
                if response.status == 200
                else b""
            )
            return HttpResponse(response.status, response_body)
        finally:
            connection.close()

    @staticmethod
    def _read_body(
        response: HTTPResponse,
        connection: HTTPConnection,
        timeout: float,
        maximum: int,
        context: ExecutionContext | None,
    ) -> bytes:
        try:
            declared = int(response.getheader("Content-Length") or "0")
        except ValueError:
            declared = 0
        if declared > maximum:
            raise ResponseLimitError("Response exceeds the configured byte limit.")
        body = bytearray()
        while True:
            if context is not None:
                remaining = context.remaining()
                if connection.sock is not None:
                    connection.sock.settimeout(min(timeout, remaining))
            chunk = response.read1(min(65536, maximum - len(body) + 1))
            if context is not None:
                context.check()
            if not chunk:
                break
            body.extend(chunk)
            if len(body) > maximum:
                raise ResponseLimitError("Response exceeds the configured byte limit.")
        return bytes(body)
