# trace-inspection

## Purpose

Allow partial session trace inspection despite invalid neighboring files while retaining strict direct lookup.

These requirements carry forward the implemented V1 baseline. The original detailed
contract and its dated verification limits are retained below. Later features and
current operational guidance are described in [the evaluation guide](../../../docs/evaluation.md).

## Requirements

### Requirement: Resilient session lookup
Yoke SHALL isolate invalid trace candidates during session inspection and return healthy matching traces in deterministic order with safe diagnostics and an incomplete flag.

#### Scenario: Malformed neighbor
- **WHEN** a session has healthy traces beside a truncated or unsafe candidate
- **THEN** healthy matching events remain inspectable and the result is incomplete

### Requirement: Strict lookup and safe output
Yoke SHALL reject corrupt direct trace lookups, keep stdout parseable JSONL and emit only safe warnings on stderr. CLI exit statuses SHALL distinguish complete, incomplete and failed inspection.

#### Scenario: Incomplete matching events
- **WHEN** inspection returns matching events while skipping an invalid candidate
- **THEN** the CLI exits with status 4 and warnings reveal no arbitrary filenames or payloads

## Detailed V1 contract and historical context

# Spec: Resilient trace inspection — V1

Status: implemented, 2026-11-22. Module ID: `trace-inspection`.
Inherits [shared conventions and commands](../../capability-map.md).

Baseline descriptions below refer to the pre-implementation review. Current behavior
and verification limits are documented in [the evaluation guide](../../../docs/evaluation.md).

## Objective and review baseline

Inspect valid traces for a session even when another file in the event directory
is malformed, partially written, oversized, or unsafe. Currently session lookup
fully parses every candidate, and the first bad trace aborts inspection.

## Interface and behavior

Add `JsonEventStore.inspect(identifier) -> TraceInspection`, containing validated
events, safe per-candidate diagnostics, and an `incomplete` flag. Diagnostics include
only validated hexadecimal trace IDs and fixed codes, never arbitrary paths or content.
Retain `read(identifier)` as the strict compatibility interface; document that callers
needing partial recovery should use `inspect`. The CLI switches to `inspect`.

- Direct trace lookup stays strict: a requested corrupt trace produces an error,
  not a silent empty success. Existing schema, sequence, ID, regular-file, and size
  checks remain in force.
- Session lookup catches validation/read failures per candidate, continues with
  other files, and reports all skipped valid-ID candidates. It cannot assume a
  corrupt candidate belongs to a different session; mark the result incomplete.
- Return complete healthy matching traces ordered by their starting timestamp and
  trace ID, then event sequence. Do not salvage partially valid traces in V1.
- An unterminated but otherwise valid trace may be inspected; report it as incomplete.
  A missing terminal event after a crash must not become apparent run success.
- Emit valid event JSONL on stdout and safe warnings on stderr. CLI status is `0`
  for complete inspection, `4` for incomplete inspection with matching events, and
  `1` when no matching events can be returned or direct lookup fails.
- No match plus unreadable candidates is reported as indeterminate, rather than
  asserting that the session has no events.

## Acceptance criteria

- A healthy session remains inspectable with an unrelated truncated JSONL file,
  invalid schema, oversized file, unreadable file, or symlink candidate present.
- Direct lookup of each invalid trace fails and never exposes its contents.
- Missing terminal events produce an incomplete report without inventing events.
- Multiple valid session traces keep deterministic ordering and original sequences.
- Warning output cannot contain arbitrary filenames, prompts, tool data, or exception
  messages; stdout remains parseable JSONL.
- Existing strict `read` tests remain valid; new tests cover tolerant inspection,
  CLI exit codes, and no-match/indeterminate distinctions.

## Verification and exclusions

Use temporary event directories and fake traces; no network is needed. Run shared
commands. Defer indexing, rotation, concurrent writers, automatic repair, and deletion.
Per-trace limits remain enforced; directory-wide indexing and pagination become a
separate requirement if local trace volume makes scans impractical.
