"""Lesson 11: a fake gateway transport driving Yoke's real tool loop, with no network."""

import argparse
import json
from collections.abc import Mapping
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from yoke.app.config import Settings
from yoke.security.credentials import BearerCredential, FakeCredentialProvider
from yoke.core.contracts import ExecutionContext, ModelRequest
from yoke.storage.event_store import JsonEventStore
from yoke.observability.events import EventRecorder, ObservedProvider
from yoke.providers.gateway import GatewayProvider
from yoke.providers.gateway_config import GatewayConfig
from yoke.runtime.runner import TurnRunner
from yoke.tools.builtin import create_builtin_registry
from yoke.providers.transport import HttpResponse
from yoke.observability.usage import UsageTracker, UsageTrackingProvider


class DemoGatewayTransport:
    """A scripted service substitute, not a server or evidence of enterprise readiness."""

    def __init__(self, scenario: str) -> None:
        self.scenario = scenario
        self.attempts = 0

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
        if context is not None:
            context.check()
        self.attempts += 1
        if self.scenario == "unauthorized":
            return HttpResponse(401, b'{"error":"simulated denied credential"}')
        if self.scenario == "forbidden":
            return HttpResponse(403, b'{"error":"simulated denied permission"}')
        if self.scenario == "rate-limit":
            return HttpResponse(429, b'{"error":"simulated rate limit"}')
        if self.scenario == "malformed":
            return HttpResponse(200, b'{"choices":[]}')
        if self.scenario == "timeout":
            raise TimeoutError("simulated timeout")
        request = json.loads(body)
        final = request["messages"][-1]["role"] == "tool"
        message: dict[str, object] = {"role": "assistant", "content": "3 words." if final else None}
        if not final:
            message["tool_calls"] = [
                {
                    "id": "demo-call-1",
                    "type": "function",
                    "function": {"name": "count_words", "arguments": '{"text":"one two three"}'},
                }
            ]
        response = {
            "model": "demo-model",
            "choices": [
                {"index": 0, "message": message, "finish_reason": "stop" if final else "tool_calls"}
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 3},
        }
        return HttpResponse(200, json.dumps(response).encode())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario",
        choices=(
            "success",
            "unauthorized",
            "forbidden",
            "expired",
            "rate-limit",
            "malformed",
            "timeout",
        ),
        default="success",
    )
    parser.add_argument("--event-dir", type=Path, default=Path(".yoke/lesson11-demo/events"))
    parser.add_argument(
        "--show-redacted-headers",
        action="store_true",
        help="Show header names with every value masked",
    )
    args = parser.parse_args(argv)
    origin = "https://gateway.example.invalid"
    transport = DemoGatewayTransport(args.scenario)
    expiry = datetime.now(UTC) - timedelta(seconds=1) if args.scenario == "expired" else None
    credentials = FakeCredentialProvider(
        [BearerCredential("synthetic-demo-token", expires_at=expiry)]
    )
    provider = GatewayProvider(
        Settings("demo-model", origin + "/v1", "gateway"),
        config=GatewayConfig(
            (origin,), supports_tools=True, headers={"X-Tutorial-Tenant": "synthetic-tenant"}
        ),
        transport=transport,
        credentials=credentials,
    )
    tracker = UsageTracker()
    with EventRecorder(JsonEventStore(args.event_dir), entry_point="agent") as trace:
        observed = ObservedProvider(UsageTrackingProvider(provider, tracker), trace)
        result = TurnRunner(observed, create_builtin_registry(), trace=trace).run(
            ModelRequest.from_prompt("Count 'one two three' using count_words.")
        )
        if result.error is not None:
            trace.record_failure(result.error)
    report = {
        "scenario": args.scenario,
        "status": result.status,
        "error_code": result.error_code,
        "answer": result.response.content if result.response is not None else None,
        "model_calls": result.iterations,
        "tool_calls": len(result.tool_results),
        "http_attempts": transport.attempts,
        "usage": asdict(tracker.totals),
        "trace_id": trace.trace_id,
        "credential_requests": credentials.calls,
    }
    if args.show_redacted_headers:
        report["headers"] = dict(provider.redacted_headers)
    print(json.dumps(report, indent=2))
    return result.exit_status


if __name__ == "__main__":
    raise SystemExit(main())
