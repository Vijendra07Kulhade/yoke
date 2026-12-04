"""Compare local/fake-gateway routing and denial without live model/network calls."""

import argparse
import json
from pathlib import Path

from examples.gateway_demo import DemoGatewayTransport
from yoke.app.config import Settings
from yoke.core.contracts import ModelRequest, ModelResponse, ToolCall
from yoke.observability.events import EventRecorder, ObservedProvider
from yoke.providers.fake import FakeProvider
from yoke.providers.gateway import GatewayProvider
from yoke.providers.gateway_config import GatewayConfig
from yoke.providers.router import ModelRoute, ModelRouter
from yoke.runtime.runner import TurnRunner
from yoke.security.guardrails import DemoInspector, Guardrails, Label, LocalPolicy, MemoryAuditSink
from yoke.storage.event_store import JsonEventStore
from yoke.tools.builtin import create_builtin_registry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-dir", type=Path, default=Path(".yoke/lesson18-demo/events"))
    args = parser.parse_args(argv)
    events = JsonEventStore(args.event_dir)
    question = "Count 'one two three' using count_words."
    origin = "https://gateway.example.invalid"
    token = "synthetic-routing-token"
    routes = {
        "local": ModelRoute("local", Settings("demo-local"), True),
        "enterprise": ModelRoute(
            "enterprise", Settings("demo-enterprise", origin + "/v1", "gateway"), True
        ),
    }
    reports = []
    for scenario, selected, grant in (
        ("local", "local", False),
        ("fake-gateway", "enterprise", True),
        ("remote-denied", "enterprise", False),
    ):
        guard = Guardrails(
            LocalPolicy(remote_labels=frozenset({Label.INTERNAL}) if grant else frozenset()),
            DemoInspector(),
            MemoryAuditSink(),
        )
        local = FakeProvider(
            [
                ModelResponse(
                    "",
                    "demo-local",
                    "ollama",
                    tool_calls=(ToolCall("count_words", {"text": "one two three"}, "demo-call-1"),),
                ),
                ModelResponse("3 words.", "demo-local", "ollama"),
            ]
        )
        transport = DemoGatewayTransport("success")
        constructed = []

        def factory(settings):
            constructed.append(settings.provider)
            if settings.provider == "ollama":
                return local
            return GatewayProvider(
                settings,
                config=GatewayConfig((origin,), token, supports_tools=True),
                transport=transport,
            )

        with EventRecorder(events, entry_point="agent") as trace:
            router = ModelRouter(routes, guard, selection=selected, factory=factory, trace=trace)
            result = TurnRunner(
                ObservedProvider(router, trace),
                create_builtin_registry(guard=guard),
                guard=guard,
                trace=trace,
            ).run(ModelRequest.from_prompt(question))
            if result.error is not None:
                trace.record_failure(result.error)
        inspected = events.inspect(trace.trace_id)
        decisions = [
            event.to_dict() for event in inspected.events if event.event_type.startswith("route_")
        ]
        if inspected.incomplete:
            raise RuntimeError("Routing trace is incomplete.")
        if any(
            secret in json.dumps([event.to_dict() for event in inspected.events])
            for secret in (question, token, origin)
        ):
            raise RuntimeError("Routing trace leaked payload or configuration.")
        if scenario == "remote-denied":
            if result.error_code != "guardrail_denied" or constructed or transport.attempts:
                raise RuntimeError("Remote denial dispatched work.")
        elif (
            result.exit_status != 0
            or result.response is None
            or result.response.content != "3 words."
        ):
            raise RuntimeError("Allowed route did not complete the synthetic task.")
        reports.append(
            {
                "scenario": scenario,
                "selected_route": selected,
                "status": result.status,
                "error_code": result.error_code,
                "answer": result.response.content if result.response else None,
                "constructed_providers": constructed,
                "local_calls": len(local.requests),
                "fake_http_attempts": transport.attempts,
                "tool_calls": len(result.tool_results),
                "trace_id": trace.trace_id,
                "routing_events": decisions,
            }
        )
    print(
        json.dumps(
            {"question": question, "event_directory": str(events.directory), "scenarios": reports},
            indent=2,
        )
    )
    print("All processing was scripted. No local model server or real gateway was contacted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
