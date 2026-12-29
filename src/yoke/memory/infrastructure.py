"""Explicit database setup. Importing this module starts no services."""

import importlib
import json
import math
import os
import secrets
from contextlib import closing
import subprocess
from importlib.resources import files
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from yoke.memory.config import Settings, database_url
from yoke.memory.models import MemoryError
from yoke.memory.state import MemoryState, valid_name


def bounded_dsn(dsn: str, timeout: float) -> str:
    parsed = urlsplit(dsn)
    query = dict(parse_qsl(parsed.query))
    query.update(
        connect_timeout=str(max(1, math.ceil(timeout))),
        options=f"-c statement_timeout={int(timeout * 1000)}",
    )
    return urlunsplit(parsed._replace(query=urlencode(query, quote_via=quote)))


def compose(state: MemoryState, profile_id: str, settings: Settings, command: str) -> str:
    if settings.mode != "local":
        raise MemoryError("External PostgreSQL is user-managed; local lifecycle commands refused.")
    if command not in {"up", "stop", "ps", "down"}:
        raise ValueError("Unsupported memory infrastructure operation.")
    credentials = state.read("credentials", profile_id)
    if credentials is None:
        raise MemoryError("Local credentials are missing.")
    resource = files("yoke.memory").joinpath("resources/compose.yaml").read_text()
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"COMPOSE_FILE", "COMPOSE_PROJECT_NAME", "COMPOSE_PROFILES"}
    }
    environment.update(
        YOKE_MEMORY_PASSWORD=credentials["password"], YOKE_MEMORY_PORT=str(settings.port)
    )
    arguments = [
        "docker",
        "compose",
        "--project-name",
        "yoke-memory-" + valid_name(profile_id),
        "--project-directory",
        str(state.root),
        "-f",
        "-",
        command,
    ]
    if command == "up":
        arguments += ["-d", "--wait", "--wait-timeout", "90"]
    try:
        result = subprocess.run(
            arguments,
            input=resource,
            text=True,
            capture_output=True,
            env=environment,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise MemoryError(
            "Docker Compose unavailable or timed out. Check Docker and retry."
        ) from None
    if result.returncode:
        # Docker output may include secrets or interpolated configuration.
        raise MemoryError(
            "Docker Compose failed. Check Docker, image access and port availability."
        )
    return "running" if command == "up" else ("stopped" if command == "stop" else "checked")


def initialize_local(state: MemoryState, profile_id: str, settings: Settings) -> None:
    with state.writer(profile_id):
        if state.read("credentials", profile_id) is None:
            state.write("credentials", profile_id, {"password": secrets.token_hex(24)})
        compose(state, profile_id, settings, "up")
        _database(database_url(state, profile_id, settings), settings, provision=True)


def _database(dsn: str, settings: Settings, *, provision: bool = False) -> None:
    psycopg2 = importlib.import_module("psycopg2")
    sql = importlib.import_module("psycopg2.sql")

    try:
        with closing(psycopg2.connect(bounded_dsn(dsn, settings.timeout))) as connection:
            with connection.cursor() as cursor:
                if provision:
                    cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
                cursor.execute("SELECT 1 FROM pg_extension WHERE extname='vector'")
                if cursor.fetchone() is None:
                    raise MemoryError("pgvector extension missing; ask the database administrator.")
                cursor.execute("SELECT has_schema_privilege(current_user, 'public', 'CREATE')")
                if not cursor.fetchone()[0]:
                    raise MemoryError("Memory database requires CREATE privilege in public schema.")
                # A rollback-only probe tests the same DDL and vector type as the SDK.
                cursor.execute("SAVEPOINT memory_probe")
                cursor.execute("CREATE TEMP TABLE yoke_memory_probe (embedding vector)")
                cursor.execute("ROLLBACK TO SAVEPOINT memory_probe")
                cursor.execute("SELECT to_regclass(%s)", (settings.collection,))
                if cursor.fetchone()[0] is not None:
                    cursor.execute(
                        "SELECT format_type(a.atttypid, a.atttypmod) "
                        "FROM pg_attribute a WHERE a.attrelid=to_regclass(%s) "
                        "AND a.attname='vector' AND NOT a.attisdropped",
                        (settings.collection,),
                    )
                    row = cursor.fetchone()
                    if row is None or row[0] != f"vector({settings.dimensions})":
                        raise MemoryError(
                            "Existing collection embedding dimensions are incompatible."
                        )
                    cursor.execute(
                        "SELECT has_table_privilege(current_user, %s, 'SELECT,INSERT,UPDATE,DELETE')",
                        (settings.collection,),
                    )
                    if not cursor.fetchone()[0]:
                        raise MemoryError(
                            "Memory collection requires SELECT, INSERT, UPDATE and DELETE privileges."
                        )
                    cursor.execute(
                        "SELECT pg_has_role(current_user, relowner, 'USAGE') FROM pg_class "
                        "WHERE oid=to_regclass(%s)",
                        (settings.collection,),
                    )
                    if not cursor.fetchone()[0]:
                        raise MemoryError(
                            "Memory collection requires an owning role for SDK index management."
                        )
                    cursor.execute(
                        sql.SQL("SELECT vector FROM {} LIMIT 0").format(
                            sql.Identifier(settings.collection)
                        )
                    )
            if provision:
                connection.commit()
    except psycopg2.Error as exc:
        code = exc.pgcode or "connection"
        raise MemoryError(
            f"Database connectivity or permissions check failed ({code}); credentials hidden."
        ) from None


def check_database(dsn: str, settings: Settings) -> None:
    _database(dsn, settings)


def _model(settings: Settings, *, embedding: bool) -> None:
    provider = settings.embedder_provider if embedding else settings.llm_provider
    base = (settings.embedder_url if embedding else settings.llm_url).rstrip("/")
    model = settings.embedder_model if embedding else settings.llm_model
    data: dict[str, Any] | None
    if provider == "ollama":
        path = "/api/embed" if embedding else "/api/show"
        data = {"model": model, **({"input": "dimension check"} if embedding else {})}
    elif embedding:
        path, data = "/embeddings", {"model": model, "input": "dimension check"}
    else:
        path, data = "/models", None
    headers = {"Content-Type": "application/json"}
    if provider == "openai_compatible" and os.environ.get("YOKE_MEMORY_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["YOKE_MEMORY_API_KEY"]
    request = Request(
        base + path, data=json.dumps(data).encode() if data else None, headers=headers
    )
    try:
        with urlopen(request, timeout=settings.timeout) as response:
            body = response.read(2097153)
        if len(body) > 2097152:
            raise ValueError()
        value = json.loads(body)
        if embedding:
            vector = (
                value["embeddings"][0] if provider == "ollama" else value["data"][0]["embedding"]
            )
            if len(vector) != settings.dimensions:
                raise MemoryError("Embedding endpoint dimensions do not match the collection.")
        elif provider != "ollama" and model not in {item["id"] for item in value["data"]}:
            raise MemoryError("Extraction model was not found at the configured endpoint.")
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise MemoryError(
            "Configured model endpoint is unavailable or returned invalid data."
        ) from None


def doctor(state: MemoryState, profile_id: str, settings: Settings) -> dict[str, str]:
    checks = {}
    for name, check in (
        ("database", lambda: check_database(database_url(state, profile_id, settings), settings)),
        ("extraction_model", lambda: _model(settings, embedding=False)),
        ("embedding_model", lambda: _model(settings, embedding=True)),
    ):
        try:
            check()
            checks[name] = "ready"
        except MemoryError as exc:
            checks[name] = str(exc)
    return checks
