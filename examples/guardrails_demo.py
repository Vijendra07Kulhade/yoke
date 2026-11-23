"""Lesson 12 synthetic guardrail exercise; fake providers only, no network."""

import argparse
import json
from dataclasses import replace

from yoke.core.contracts import ModelRequest, ModelResponse
from yoke.security.guardrails import (
    DemoInspector,
    GuardedProvider,
    GuardrailDenied,
    Guardrails,
    Label,
    LocalPolicy,
    MemoryAuditSink,
)
from yoke.providers.fake import FakeProvider


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario",
        choices=(
            "local-restricted",
            "remote-restricted",
            "remote-allowed",
            "redact",
            "deny-sensitive",
            "unavailable",
            "output",
        ),
        default="local-restricted",
    )
    args = parser.parse_args(argv)
    restricted = args.scenario in {"local-restricted", "remote-restricted"}
    policy = LocalPolicy(
        label=Label.RESTRICTED if restricted else Label.INTERNAL,
        remote_labels=frozenset({Label.INTERNAL}),
    )
    if args.scenario == "redact":
        policy = replace(policy, inspection_action="redact")
    audit = MemoryAuditSink()
    guard = Guardrails(None if args.scenario == "unavailable" else policy, DemoInspector(), audit)
    local = args.scenario == "local-restricted"
    provider_name = "ollama" if local else "gateway"
    output = "person@example.test" if args.scenario == "output" else "Synthetic note processed."
    raw = FakeProvider([ModelResponse(output, "fake-model", provider_name)])
    provider = GuardedProvider(raw, guard, provider_name)
    prompt = "Synthetic restricted note." if restricted else "Synthetic internal note."
    if args.scenario in {"redact", "deny-sensitive"}:
        prompt += " YOKE_TEST_KEY_abcdefgh12345678"
    error = None
    answer = None
    try:
        answer = provider.complete(ModelRequest.from_prompt(prompt)).content
    except GuardrailDenied as exc:
        error = str(exc)
    report = {
        "scenario": args.scenario,
        "answer": answer,
        "error": error,
        "model_calls": len(raw.requests),
        "audit": audit.records,
    }
    if raw.requests and args.scenario == "redact":
        report["sent_text"] = raw.requests[0].messages[0].content
    print(json.dumps(report, indent=2))
    return 1 if error else 0


if __name__ == "__main__":
    raise SystemExit(main())
