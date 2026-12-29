"""Isolated opt-in PostgreSQL tests. Live mode also uses configured models."""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

from yoke.memory.config import Settings, database_url
from yoke.memory.infrastructure import compose, initialize_local
from yoke.memory.state import MemoryState
from yoke.storage.sessions import JsonSessionStore
from yoke.core.contracts import Message
from yoke.core.transcript import CompletedTurn
from yoke.storage.sessions import Session


class ModelProbe(BaseHTTPRequestHandler):
    """Scripted SDK contract responses, explicitly separate from live inference."""

    def _send(self, payload: dict[str, object], status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self._send(
            {"models": [{"name": "nomic-embed-text:latest", "model": "nomic-embed-text:latest"}]}
        )

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        if self.path == "/api/embed":
            inputs = request.get("input", "")
            count = len(inputs) if isinstance(inputs, list) else 1
            self._send({"embeddings": [[1.0] + [0.0] * 767 for _ in range(count)]})
        elif self.path == "/api/chat":
            text = json.dumps(request)
            # Fail the contract test if the actual SDK request loses either section.
            if not all(
                value in text
                for value in ("previous_context", "latest_exchange", "pytest", "that project")
            ):
                self._send({"error": "Missing session sections in SDK request"}, 400)
                return
            memories = [
                {"text": "[semantic] The Atlas project uses pytest for tests."},
                {
                    "text": "[preference] For the Atlas project, prefer concise bullet points in release notes."
                },
            ]
            self._send(
                {
                    "model": request["model"],
                    "done": True,
                    "message": {"role": "assistant", "content": json.dumps({"memory": memories})},
                }
            )
        else:
            self._send({"model_info": {}})

    def log_message(self, *args: object) -> None:
        pass


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", action="store_true")
    mode.add_argument("--external", action="store_true")
    inference = parser.add_mutually_exclusive_group()
    inference.add_argument("--live", action="store_true")
    inference.add_argument(
        "--contract",
        action="store_true",
        help="Exercise the SDK and database using scripted model responses",
    )
    parser.add_argument(
        "--llm-model", default=os.environ.get("MEM_BASE_LIVE_LLM_MODEL", "mistral:latest")
    )
    parser.add_argument("--embedder-model", default="nomic-embed-text:latest")
    parser.add_argument("--base-url", default="http://localhost:11434")
    args = parser.parse_args()
    profile = "test-" + uuid4().hex[:12]
    with tempfile.TemporaryDirectory(prefix="yoke-memory-integration-") as directory:
        root = Path(directory)
        state = MemoryState(root / "memory")
        environment = {
            **os.environ,
            "YOKE_MEMORY_HOME": str(state.root),
            "PYTHONPATH": "",
            "MEM0_DIR": str(root / "mem0"),
        }
        policy = root / "policy.json"
        policy.write_text('{"label":"internal","remote_labels":["internal"]}')
        workspace = root / "project-a"
        workspace.mkdir()
        other = root / "project-b"
        other.mkdir()
        sessions = root / "sessions"
        probe = ThreadingHTTPServer(("127.0.0.1", 0), ModelProbe)
        thread = threading.Thread(target=probe.serve_forever, daemon=True)
        thread.start()
        model_url = args.base_url if args.live else f"http://127.0.0.1:{probe.server_port}"
        settings = Settings(
            port=free_port(),
            llm_model=args.llm_model,
            embedder_model=args.embedder_model,
            llm_url=model_url,
            embedder_url=model_url,
            timeout=120,
        )
        fixture_profile = profile + "-fixture" if args.external else profile
        started = False
        common = [
            "--profile",
            profile,
            "--policy-file",
            str(policy),
            "--workspace-root",
            str(workspace),
        ]

        def cli(action: str, *extra: str, expect: int = 0) -> object:
            result = subprocess.run(
                [sys.executable, "-m", "yoke", "memory", action, *common, *extra],
                env=environment,
                cwd=root,
                capture_output=True,
                text=True,
                timeout=600,
            )
            if result.returncode != expect:
                try:
                    outcome = json.loads(result.stdout)
                    diagnostic = {
                        key: outcome.get(key) for key in ("status", "error_code", "operation_id")
                    }
                except (ValueError, AttributeError):
                    diagnostic = {}
                raise RuntimeError(
                    f"{action} failed ({result.returncode}): {result.stderr} {diagnostic}"
                )
            if action in {"extract", "search", "list", "show", "update", "forget", "doctor"}:
                return json.loads(result.stdout)
            return result.stdout

        try:
            if args.external:
                # The fixture owns this service. Yoke is configured only with its DSN.
                started = True
                initialize_local(state, fixture_profile, settings)
                environment["YOKE_MEMORY_DATABASE_URL"] = database_url(
                    state, fixture_profile, settings
                )
                cli(
                    "init",
                    "--external",
                    "--llm-model",
                    settings.llm_model,
                    "--embedder-model",
                    settings.embedder_model,
                    "--llm-url",
                    model_url,
                    "--embedder-url",
                    model_url,
                    "--timeout",
                    "120",
                )
                cli("stop", expect=1)
            else:
                started = True
                cli(
                    "init",
                    "--local",
                    "--port",
                    str(settings.port),
                    "--llm-model",
                    settings.llm_model,
                    "--embedder-model",
                    settings.embedder_model,
                    "--llm-url",
                    model_url,
                    "--embedder-url",
                    model_url,
                    "--timeout",
                    "120",
                )
                cli(
                    "init",
                    "--local",
                    "--port",
                    str(settings.port),
                    "--llm-model",
                    settings.llm_model,
                    "--embedder-model",
                    settings.embedder_model,
                    "--llm-url",
                    model_url,
                    "--embedder-url",
                    model_url,
                    "--timeout",
                    "120",
                )
                cli("stop")
                cli("start")
            assert all(value == "ready" for value in cli("doctor").values())
            cli("enable")
            if args.live or args.contract:
                project_name = "Atlas"
                saved = Session(
                    id=uuid4().hex,
                    provider="ollama",
                    model="fixture",
                    turns=(
                        CompletedTurn(
                            (
                                Message(
                                    "user", f"The {project_name} project uses pytest for tests."
                                ),
                                Message("assistant", "Understood."),
                            )
                        ),
                        CompletedTurn(
                            (
                                Message(
                                    "user",
                                    "For that project, I prefer concise bullet points in release notes.",
                                ),
                                Message("assistant", "Understood."),
                            )
                        ),
                    ),
                )
                JsonSessionStore(sessions).save(saved)
                receipt = cli("extract", "--session", saved.id, "--session-dir", str(sessions))
                assert receipt["status"] == "confirmed" and receipt["changes"]
                hits = cli("search", f"{project_name}", "--limit", "20")
                texts = " ".join(hit["record"]["content"] for hit in hits).lower()
                assert "pytest" in texts and ("concise" in texts or "bullet" in texts), texts
                assert any(
                    project_name.lower() in hit["record"]["content"].lower()
                    and (
                        "concise" in hit["record"]["content"].lower()
                        or "bullet" in hit["record"]["content"].lower()
                    )
                    for hit in hits
                ), "Latest-exchange reference was not resolved using previous context: " + texts
                # Verify provider request construction through the installed code as well as CLI search.
                from yoke.app.memory_cli import open_project
                from yoke.context.builder import ContextBuilder
                from yoke.core.contracts import ModelRequest
                from yoke.memory.recall import MemoryRecall
                from yoke.security.guardrails import load_guardrails

                previous_home = os.environ.get("YOKE_MEMORY_HOME")
                previous_dsn = os.environ.get("YOKE_MEMORY_DATABASE_URL")
                previous_sdk_home = os.environ.get("MEM0_DIR")
                os.environ["MEM0_DIR"] = environment["MEM0_DIR"]
                os.environ.update(
                    {k: v for k, v in environment.items() if k.startswith("YOKE_MEMORY_")}
                )
                try:
                    guard = load_guardrails(policy)
                    memory = open_project(workspace, guard)
                    try:
                        request = ContextBuilder(recall_source=MemoryRecall(memory, guard)).build(
                            ModelRequest.from_prompt(f"What is used for {project_name} tests?")
                        )
                        assert "pytest" in str(request.request).lower()
                    finally:
                        memory.close()
                finally:
                    for key, old in (
                        ("YOKE_MEMORY_HOME", previous_home),
                        ("YOKE_MEMORY_DATABASE_URL", previous_dsn),
                        ("MEM0_DIR", previous_sdk_home),
                    ):
                        if old is None:
                            os.environ.pop(key, None)
                        else:
                            os.environ[key] = old
                original_common = common[:]
                common[common.index(str(workspace))] = str(other)
                cli("enable")
                assert cli("search", f"{project_name}") == []
                common[:] = original_common
                record_id = hits[0]["record"]["id"]
                cli("update", record_id, f"{project_name} uses unittest for validation.")
                assert "unittest" in cli("show", record_id)["content"]
                if args.local:
                    cli("stop")
                    cli("start")
                else:
                    compose(state, fixture_profile, settings, "stop")
                    compose(state, fixture_profile, settings, "up")
                assert cli("show", record_id) is not None
                cli("forget", record_id)
                assert cli("show", record_id) is None
                print(
                    "SDK contract lifecycle with scripted model responses passed; live inference SKIPPED."
                    if args.contract
                    else "Live extraction, both sections, recall, isolation, restart, update and deletion passed."
                )
            else:
                print("Database setup and readiness passed. Live extraction SKIPPED (use --live).")
        finally:
            probe.shutdown()
            probe.server_close()
            thread.join(timeout=3)
            if started:
                # Only this script's uniquely named service and volume are removed.
                from importlib.resources import files

                credentials = state.read("credentials", fixture_profile)
                if credentials is not None:
                    subprocess.run(
                        [
                            "docker",
                            "compose",
                            "--project-name",
                            "yoke-memory-" + fixture_profile,
                            "--project-directory",
                            str(state.root),
                            "-f",
                            "-",
                            "down",
                            "--volumes",
                        ],
                        input=files("yoke.memory").joinpath("resources/compose.yaml").read_text(),
                        text=True,
                        check=True,
                        capture_output=True,
                        timeout=120,
                        env={
                            **os.environ,
                            "YOKE_MEMORY_PASSWORD": credentials["password"],
                            "YOKE_MEMORY_PORT": str(settings.port),
                        },
                    )


if __name__ == "__main__":
    main()
