# execution-limits

## Purpose

Bound HTTP response allocation and apply a cooperative elapsed-time budget to each user turn.

These requirements carry forward the implemented V1 baseline. The original detailed
contract and its dated verification limits are retained below. Later features and
current operational guidance are described in [the evaluation guide](../../../docs/evaluation.md).

## Requirements

### Requirement: Response allocation bound
Yoke SHALL enforce the configured actual-byte response limit on probes and chat, reject excessive bodies with response_too_large and close connections on all exit paths.

#### Scenario: Misleading length header
- **WHEN** a response exceeds the byte limit despite an absent or misleading Content-Length
- **THEN** bounded reading detects overflow without buffering the entire body

### Requirement: Cooperative turn deadline
Yoke SHALL share one monotonic deadline across operations in a turn and check it before and after dispatch. Expired turns MUST fail with run_deadline without committing history or beginning another operation.

#### Scenario: Late handler result
- **WHEN** a synchronous handler returns after the deadline
- **THEN** the turn fails without a completed save and no subsequent operation starts

### Requirement: Validated limits and cancellation
Yoke SHALL validate positive response and timeout settings before network access, apply CLI overrides before environment defaults and stop further dispatch on cancellation.

#### Scenario: Cancelled turn
- **WHEN** the user interrupts execution
- **THEN** owned connections close, no unfinished turn is saved and no subsequent calls start

## Detailed V1 contract and historical context

# Spec: Execution limits — V1

Status: implemented, 2026-11-22. Module ID: `execution-limits`. Depends on `execution-core`.
Inherits [shared conventions and commands](../../capability-map.md).

Baseline descriptions below refer to the pre-implementation review. Current behavior
and verification limits are documented in [the evaluation guide](../../../docs/evaluation.md).

## Objective and review baseline

Bound successful HTTP response allocation and prevent further work after a turn's
elapsed-time budget. Existing socket timeouts bound inactivity, not total runtime;
`StdlibHttpTransport` currently reads a successful response without a byte limit.

## Configuration and ownership

| CLI option | Environment | Default | Validation |
| --- | --- | --- | --- |
| `--max-response-bytes` | `MODEL_MAX_RESPONSE_BYTES` | 4,194,304 | Positive integer; exclude bool in Python interfaces |
| `--run-timeout` | `YOKE_RUN_TIMEOUT` | 300 seconds | Positive finite number |
| `--request-timeout` | `MODEL_REQUEST_TIMEOUT` | 120 seconds | Existing positive finite inactivity limit |

CLI overrides environment. Provider settings expose the response limit; a runner-owned
budget holds a monotonic absolute deadline. Reset the run budget for each user turn,
not for each model call or the entire interactive session. User input time is excluded.

Add an optional keyword execution context to `ModelProvider.complete` and transport
calls, carrying deadline/cancellation state. Existing calls without context continue
to work. Update all bundled adapters, decorators, fakes, and documented custom-adapter
examples; third-party implementations must adopt the optional keyword to run under
the runner. Do not detect compatibility by retrying a call after `TypeError`.

## Required behavior

- Read at most `max_response_bytes + 1` body bytes, through bounded reads, before
  rejecting an oversized successful response with `response_too_large`.
- Reject a declared excessive `Content-Length` early, but enforce the actual-byte
  bound even when the header is absent, invalid, or misleading. Chunked responses
  have the same bound. Close the connection on every exit path.
- Apply the cap to both capability probes and chat responses. Do not include
  oversized bodies or provider error bodies in diagnostics/events.
- Check the turn deadline before and after each provider/tool operation and between
  transport body chunks. Capability probes and chat share the same turn budget.
- Cap socket inactivity timeouts by the positive remaining turn time where the
  transport can do so. Do not start a new operation once the deadline expires.
- Return `FAILED` with `run_deadline` when elapsed time is exhausted, even if the
  last operation returned an answer after the deadline. Do not commit that turn.
- Ctrl+C returns `CANCELLED`, closes owned connections, saves no unfinished turn,
  and produces no subsequent calls. No automatic retries are introduced.

This is a cooperative deadline. An in-progress synchronous handler, DNS operation,
header read, or other blocking operation can overrun it until control returns or
its own timeout fires. Help text and docs must state this limitation. Hard wall-clock
termination of arbitrary handlers requires isolation and is outside V1.

## Acceptance criteria

- Exact-size bodies succeed; one-byte-over bodies fail without buffering the whole
  response. Cover missing length, false length, chunked output, and capability probes.
- Connections close after success, limit failure, timeout, malformed response, and
  interruption. Custom transports have an explicit conformance contract.
- Injected monotonic clocks prove that capability probing consumes the same budget
  as generation, and an expired turn never begins another model or tool call.
- A handler returning after deadline has its outcome classified as late; no completed
  turn is saved. Documentation does not claim the handler was forcibly interrupted.
- Timeout/cancellation events contain fixed codes and no response content. Usage
  remains honest: count reported returned responses, never invent failed-call tokens.
- Invalid settings fail before network access; default and override precedence are
  tested through the CLI.

## Verification and exclusions

Use fake HTTP responses, scripted clocks, and interrupting handlers with `unittest`;
do not use timing-sensitive sleeps for acceptance tests. Run shared commands.
Deferred: process sandboxing, hard preemption, streaming UI, exact output-token
reservation, cost budgets, and retries.
