"""Private local JSONL traces; no prompt or tool-body storage."""

import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from yoke.core.errors import EventStoreError as EventStoreError

from yoke.observability.events import ExecutionEvent

_ID = re.compile(r"[0-9a-f]{32}\Z")
_MAX_TRACE_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class TraceDiagnostic:
    trace_id: str
    code: str


@dataclass(frozen=True)
class TraceInspection:
    events: tuple[ExecutionEvent, ...]
    diagnostics: tuple[TraceDiagnostic, ...] = ()

    @property
    def incomplete(self) -> bool:
        return bool(self.diagnostics)


class JsonEventStore:
    """Append one trace per file. Intended for one synchronous local writer."""

    def __init__(self, directory: Path) -> None:
        try:
            self.directory = directory.expanduser().resolve()
        except (OSError, RuntimeError) as exc:
            raise EventStoreError("Cannot resolve the event directory.") from exc

    def _path(self, identifier: str) -> Path:
        if not isinstance(identifier, str) or not _ID.fullmatch(identifier):
            raise EventStoreError("Event identifiers must be 32 lowercase hexadecimal characters.")
        return self.directory / f"{identifier}.jsonl"

    def append(self, event: ExecutionEvent) -> None:
        path = self._path(event.trace_id)
        payload = json.dumps(event.to_dict(), allow_nan=False) + "\n"
        try:
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            if path.is_symlink():
                raise EventStoreError("Event files must not be symlinks.")
            flags = (
                os.O_WRONLY
                | os.O_APPEND
                | os.O_CREAT
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0)
            )
            with os.fdopen(os.open(path, flags, 0o600), "a", encoding="utf-8") as handle:
                info = os.fstat(handle.fileno())
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_size + len(payload.encode("utf-8")) > _MAX_TRACE_BYTES
                ):
                    raise EventStoreError(
                        "Event file is not regular or exceeds the trace size limit."
                    )
                handle.write(payload)
        except OSError as exc:
            raise EventStoreError("Cannot append execution event; execution has stopped.") from exc

    def _read_trace(self, path: Path) -> tuple[ExecutionEvent, ...]:
        try:
            if path.is_symlink():
                raise EventStoreError("Event files must not be symlinks.")
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            with os.fdopen(os.open(path, flags), "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_TRACE_BYTES:
                    raise EventStoreError(
                        "Event file is not regular or exceeds the trace size limit."
                    )
                payload = handle.read(_MAX_TRACE_BYTES + 1)
            if len(payload) > _MAX_TRACE_BYTES:
                raise EventStoreError("Event file exceeds the trace size limit.")
            events = tuple(
                ExecutionEvent(**json.loads(line)) for line in payload.decode("utf-8").splitlines()
            )
            if not events or any(
                event.trace_id != path.stem or event.sequence != index
                for index, event in enumerate(events, 1)
            ):
                raise ValueError("Invalid trace sequence.")
            return events
        except OSError as exc:
            raise EventStoreError("Cannot read the requested execution events.") from exc
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError) as exc:
            raise EventStoreError("Execution event file is malformed or unsupported.") from exc

    def inspect(self, identifier: str) -> TraceInspection:
        """Return healthy session traces with safe diagnostics for skipped candidates."""
        path = self._path(identifier)
        try:
            if path.exists() or path.is_symlink():
                events = self._read_trace(path)
                diagnostics = self._terminal_diagnostics(events)
                return TraceInspection(events, diagnostics)
            matches: list[tuple[ExecutionEvent, ...]] = []
            warnings: list[TraceDiagnostic] = []
            for candidate in sorted(self.directory.glob("*.jsonl")):
                if not _ID.fullmatch(candidate.stem):
                    continue
                try:
                    events = self._read_trace(candidate)
                except EventStoreError:
                    warnings.append(TraceDiagnostic(candidate.stem, "unreadable_trace"))
                    continue
                if events[0].session_id == identifier:
                    matches.append(events)
                    warnings.extend(self._terminal_diagnostics(events))
            if not matches:
                if warnings:
                    raise EventStoreError(
                        "Session lookup is indeterminate: some traces are unreadable."
                    )
                raise EventStoreError("No execution events found for that trace or session ID.")
            ordered = sorted(matches, key=lambda trace: (trace[0].timestamp, trace[0].trace_id))
            return TraceInspection(
                tuple(event for trace in ordered for event in trace), tuple(warnings)
            )
        except OSError as exc:
            raise EventStoreError("Cannot inspect the configured event directory.") from exc

    @staticmethod
    def _terminal_diagnostics(events: tuple[ExecutionEvent, ...]) -> tuple[TraceDiagnostic, ...]:
        if events[-1].event_type not in {"session_finished", "session_failed"}:
            return (TraceDiagnostic(events[0].trace_id, "unterminated_trace"),)
        return ()

    def read(self, identifier: str) -> tuple[ExecutionEvent, ...]:
        """Inspect one trace, or all traces attached to a saved conversation ID."""
        path = self._path(identifier)
        try:
            if path.exists() or path.is_symlink():
                return self._read_trace(path)
            matches = []
            for candidate in sorted(self.directory.glob("*.jsonl")):
                if _ID.fullmatch(candidate.stem):
                    events = self._read_trace(candidate)
                    if events[0].session_id == identifier:
                        matches.append(events)
            if not matches:
                raise EventStoreError("No execution events found for that trace or session ID.")
            ordered = sorted(matches, key=lambda trace: (trace[0].timestamp, trace[0].trace_id))
            return tuple(event for trace in ordered for event in trace)
        except OSError as exc:
            raise EventStoreError("Cannot inspect the configured event directory.") from exc
