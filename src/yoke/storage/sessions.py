"""Validated conversation snapshots and local JSON persistence."""

import json
import os
import re
import stat
import tempfile
import errno
from dataclasses import dataclass
from pathlib import Path

from yoke.core.errors import SessionError as SessionError
from typing import Protocol
from uuid import uuid4

from yoke.core.contracts import Message
from yoke.core.transcript import CompletedTurn
from yoke.core.task_refs import TaskLink

_MAX_SESSION_BYTES = 8 * 1024 * 1024

_SESSION_ID = re.compile(r"[0-9a-f]{32}\Z")


@dataclass(frozen=True)
class Session:
    id: str
    provider: str
    model: str
    messages: tuple[Message, ...] = ()
    turns: tuple[CompletedTurn, ...] = ()
    task_links: tuple[TaskLink, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _SESSION_ID.fullmatch(self.id):
            raise ValueError("Session ID must be 32 lowercase hexadecimal characters.")
        if any(
            not isinstance(value, str) or not value.strip() for value in (self.provider, self.model)
        ):
            raise ValueError("Session provider and model must be nonempty text.")
        links = tuple(self.task_links)
        if (
            len(links) > 32
            or any(not isinstance(link, TaskLink) for link in links)
            or len(set(links)) != len(links)
        ):
            raise ValueError("Session task links must be unique validated references (maximum 32).")
        object.__setattr__(self, "task_links", links)
        turns = tuple(self.turns)
        messages = tuple(self.messages)
        if turns:
            if any(not isinstance(turn, CompletedTurn) for turn in turns):
                raise ValueError("Session turns must be validated completed turns.")
            flattened = tuple(message for turn in turns for message in turn.messages)
            if messages and messages != flattened:
                raise ValueError("Session messages disagree with completed turns.")
            messages = flattened
        else:
            if len(messages) % 2:
                raise ValueError("A saved text session must contain completed turns.")
            for index, message in enumerate(messages):
                expected = "user" if index % 2 == 0 else "assistant"
                if not isinstance(message, Message) or message.role != expected:
                    raise ValueError(
                        "Legacy text messages must alternate user and assistant roles."
                    )
                if (
                    message.tool_calls
                    or message.tool_name
                    or message.tool_call_id
                    or message.reasoning is not None
                ):
                    raise ValueError("Tool exchanges require explicit completed-turn metadata.")
            turns = tuple(
                CompletedTurn(messages[index : index + 2]) for index in range(0, len(messages), 2)
            )
        object.__setattr__(self, "messages", messages)
        object.__setattr__(self, "turns", turns)

    def append(self, turn: CompletedTurn) -> "Session":
        return Session(
            self.id,
            self.provider,
            self.model,
            turns=(*self.turns, turn),
            task_links=self.task_links,
        )

    @classmethod
    def create(cls, *, provider: str, model: str) -> "Session":
        return cls(id=uuid4().hex, provider=provider, model=model)


class SessionStore(Protocol):
    def save(self, session: Session) -> None:
        """Save a snapshot or raise SessionError; no workflow recovery guarantee."""
        ...

    def load(self, session_id: str) -> Session:
        """Load and validate a snapshot, or raise SessionError."""
        ...

    def list_ids(self) -> tuple[str, ...]:
        """List candidate IDs; callers load each to check its contents."""
        ...


class JsonSessionStore:
    """One versioned JSON file per session; intended for one local writer.

    Save replaces a same-directory temporary file atomically. This is transcript
    persistence, not a transaction with model inference or external actions.
    """

    def __init__(self, directory: Path, *, max_bytes: int = _MAX_SESSION_BYTES) -> None:
        if type(max_bytes) is not int or max_bytes < 1:
            raise ValueError("Session byte limit must be a positive integer.")
        self._max_bytes = max_bytes
        self._uncertain: set[str] = set()
        try:
            self.directory = directory.expanduser().resolve()
        except (OSError, RuntimeError) as exc:
            raise SessionError("Cannot resolve the configured session directory.") from exc

    def _path(self, session_id: str) -> Path:
        if not isinstance(session_id, str) or not _SESSION_ID.fullmatch(session_id):
            raise SessionError("Invalid session ID; use an ID from the list command.")
        return self.directory / f"{session_id}.json"

    def list_ids(self) -> tuple[str, ...]:
        try:
            if not self.directory.exists():
                return ()
            return tuple(
                sorted(
                    path.stem
                    for path in self.directory.iterdir()
                    if path.suffix == ".json" and _SESSION_ID.fullmatch(path.stem)
                )
            )
        except OSError as exc:
            raise SessionError("Cannot list the configured session directory.") from exc

    def load(self, session_id: str) -> Session:
        path = self._path(session_id)
        try:
            # Refuse symlinks and non-regular files, including named pipes.
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            if path.is_symlink():
                raise SessionError("Session files must not be symlinks.")
            with os.fdopen(os.open(path, flags), "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > self._max_bytes:
                    raise SessionError("Session must be regular and within the byte limit.")
                payload = handle.read(self._max_bytes + 1)
            if len(payload) > self._max_bytes:
                raise SessionError("Session exceeds the byte limit.")
            data = json.loads(payload, parse_constant=_reject_constant)
            if (
                not isinstance(data, dict)
                or type(data.get("version")) is not int
                or data.get("id") != session_id
            ):
                raise ValueError("Invalid session header.")
            if data["version"] == 1:
                if set(data) != {
                    "version",
                    "id",
                    "provider",
                    "model",
                    "messages",
                } or not isinstance(data["messages"], list):
                    raise ValueError("Invalid V1 session fields.")
                messages = []
                for message in data["messages"]:
                    if not isinstance(message, dict) or set(message) != {"role", "content"}:
                        raise ValueError("Invalid V1 message shape.")
                    messages.append(Message(message["role"], message["content"]))
                session = Session(session_id, data["provider"], data["model"], tuple(messages))
            elif data["version"] in {2, 3}:
                expected = {"version", "id", "provider", "model", "turns"}
                if data["version"] == 3:
                    expected.add("task_links")
                if set(data) != expected or not isinstance(data["turns"], list):
                    raise ValueError("Invalid session fields.")
                links = data.get("task_links", [])
                if not isinstance(links, list) or any(
                    not isinstance(link, dict) or set(link) != {"store_id", "task_id"}
                    for link in links
                ):
                    raise ValueError("Invalid task links.")
                session = Session(
                    session_id,
                    data["provider"],
                    data["model"],
                    turns=tuple(CompletedTurn.from_dict(turn) for turn in data["turns"]),
                    task_links=tuple(TaskLink(**link) for link in links),
                )
            else:
                raise ValueError("Unsupported session version.")
            self._uncertain.discard(session_id)
            return session
        except FileNotFoundError as exc:
            raise SessionError(f"Session {session_id} not found.") from exc
        except OSError as exc:
            raise SessionError(f"Cannot read session {session_id}.") from exc
        except (ValueError, KeyError, TypeError, UnicodeError, RecursionError) as exc:
            raise SessionError(f"Session {session_id} is malformed or unsupported.") from exc

    def save(self, session: Session) -> None:
        path = self._path(session.id)
        if session.id in self._uncertain:
            raise SessionError(
                "Reload the session before saving after an uncertain durability failure."
            )
        temporary: Path | None = None
        replaced = False
        try:
            payload = (
                json.dumps(
                    {
                        "version": 3 if session.task_links else 2,
                        "id": session.id,
                        "provider": session.provider,
                        "model": session.model,
                        "turns": [turn.to_dict() for turn in session.turns],
                        **(
                            {
                                "task_links": [
                                    {"store_id": link.store_id, "task_id": link.task_id}
                                    for link in session.task_links
                                ]
                            }
                            if session.task_links
                            else {}
                        ),
                    },
                    ensure_ascii=False,
                    allow_nan=False,
                    indent=2,
                )
                + "\n"
            ).encode("utf-8")
            if len(payload) > self._max_bytes:
                raise SessionError("Cannot save session: snapshot exceeds the byte limit.")
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            if path.exists() or path.is_symlink():
                self.load(session.id)
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=self.directory, prefix=".session-", delete=False
            ) as handle:
                temporary = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
            replaced = True
            self._sync_directory()
        except OSError as exc:
            if replaced:
                self._uncertain.add(session.id)
                raise SessionError(
                    "Session was replaced but durability is unconfirmed; reload before saving again.",
                    code="session_durability",
                ) from exc
            raise SessionError(
                "Cannot save session; the previous snapshot was not replaced."
            ) from exc
        except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
            raise SessionError("Cannot save malformed session data.") from exc
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def _sync_directory(self) -> None:
        if not hasattr(os, "O_DIRECTORY"):
            return
        descriptor = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            try:
                os.fsync(descriptor)
            except OSError as exc:
                if exc.errno not in {errno.EINVAL, errno.ENOTSUP}:
                    raise
        finally:
            os.close(descriptor)


def _reject_constant(value: str) -> None:
    raise ValueError("Non-finite JSON values are not supported.")
