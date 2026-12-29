# tool-context

## Purpose

Keep model-facing tool feedback within the configured character budget while preserving execution outcomes and complete exchanges.

These requirements carry forward the implemented V1 baseline. The original detailed
contract and its dated verification limits are retained below. Later features and
current operational guidance are described in [the evaluation guide](../../../docs/evaluation.md).

## Requirements

### Requirement: Bounded ordered feedback
Yoke SHALL reserve minimal feedback before dispatch, project oversized results into valid bounded envelopes and retain matching call IDs, order and original execution outcomes.

#### Scenario: Impossible batch budget
- **WHEN** minimal envelopes for a batch cannot fit
- **THEN** the runner stops with context_budget before any handler in that batch executes

### Requirement: Whole-turn history and guidance
Yoke SHALL trim history only by whole completed turns, retain all active call/result pairs and avoid persisting injected guidance in user messages.

#### Scenario: History exceeds budget
- **WHEN** completed tool-assisted history exceeds available context
- **THEN** whole turns are omitted from the model request while disk history remains intact

### Requirement: Ranged reads and repeated batches
Yoke SHALL preserve file policy for ranged reads and rebalance owned feedback from original outcomes across later batches without rerunning handlers. Projection metadata MUST identify truncation and partial lines honestly.

#### Scenario: Later tool batch
- **WHEN** another tool batch needs space after earlier feedback filled the budget
- **THEN** owned feedback is reprojected within budget with intact call order and original outcomes

## Detailed V1 contract and historical context

# Spec: Tool feedback and context budgets — V1

Status: implemented, 2026-11-22. Module ID: `tool-context`. Depends on `execution-core`.
Inherits [shared conventions and commands](../../capability-map.md).

Baseline descriptions below refer to the pre-implementation review. Current behavior
and verification limits are documented in [the evaluation guide](../../../docs/evaluation.md).

## Objective and review baseline

A permitted read must not force the next model request over its context budget.
Today full file results are mandatory active context; a 13,000-byte ASCII file
can be read successfully but cannot be consumed under the 12,000-character default.

## Ownership and interfaces

Keep `ContextBuilder` responsible for actual serialized context accounting and
whole-turn selection. Add model-feedback projection in the runner's implementation;
keep registry execution outcomes separate from their bounded model-facing encoding.
Policy and trusted handlers continue to own file access authorization.

Extend the small tool parameter model only with optional fields, defaults, integer
type, and integer minimum/maximum. Existing required string fields retain their
behavior. Reject booleans as integers, unknown fields, and out-of-range values before
dispatch. Provider wire schemas and registry validation must use the same metadata.

`read_file(path, start_line=1, max_lines=100)` returns UTF-8 text with one-based
start/end lines, EOF and truncation flags, and an optional next-line cursor.
The existing `max_file_bytes` remains a maximum whole source-file size in V1;
files larger than it still fail before content is returned. Page selection does
not bypass policy, NUL checks, descriptor-relative access, or growing-file bounds.
An empty file is a successful empty page; a start beyond EOF returns an empty EOF
page. Invalid ranges are `invalid_arguments`.

## Context policy

1. Assemble system/project/selected-skill guidance, tool schemas, user input, and
   existing active tool exchanges. Fail before dispatch if mandatory input alone
   exceeds the configured budget.
2. Before executing a batch, reserve enough space for one minimal result envelope
   per call and the assistant tool-call message. If that cannot fit, stop with
   `context_budget` before any execution in the batch.
3. Divide remaining feedback space equally among calls, accounting for serialization
   overhead; use returned call order for deterministic rounding. Unused allowances
   may be redistributed in that order. Recheck the final assembled request.
4. For file text, emit a bounded prefix with explicit omitted-content metadata and
   a next-line cursor when truncation ends at a line boundary. A single overlong
   line may be clipped, but must be labelled partial with no false line cursor.
5. For other oversized JSON results, return a small `output_too_large` feedback
   envelope. Do not slice raw JSON or turn malformed data into apparent success.
6. Keep a result for every requested call, including failed calls; never remove
   individual tool messages from a batch. Active-turn exchanges remain mandatory.

The final model-facing envelope identifies any truncation or projection error.
The original `ToolResult.success` continues to describe handler execution; it must
not be rewritten as a failed execution merely because feedback required projection.
Full results may be exposed only through the existing explicit output path and
bounded private transcript storage; execution events remain metadata-only.

Completed historical turns, including tool exchanges, are selected newest first
and removed only as whole turns. Guidance is injected into active context without
being repeatedly inserted into persisted user messages. The character count is an
approximation of tokens, not a model context-window guarantee.

## Acceptance criteria

- A scripted default-budget run reads a 13,000-byte ASCII file and reaches a final
  answer through at least two model calls; the second request stays within budget.
- Repeated ranged reads can reconstruct an unchanged policy-permitted file, including
  a final short page, Unicode, and empty lines, when no partial-line clipping occurs.
- Eight large results in one batch cannot exceed the aggregate budget. Each call
  receives valid, matched, ordered JSON feedback with honest truncation metadata.
- Impossible minimal envelopes fail before executing any handler in that batch.
- Overlong lines, JSON escaping, Unicode, and large error envelopes are covered;
  final checks use serialized characters rather than raw file-byte estimates.
- Later active-turn exhaustion stops safely with a classified failure; no promise
  is made that an arbitrarily long current turn can always fit.
- History trimming preserves complete tool-call/result pairs and leaves disk history
  intact. Project and skill guidance appears once per assembled request.
- Direct tool CLI users receive the new page metadata and documented default range;
  the changed default full-file behavior is called out in migration documentation.

## Verification and exclusions

Add behavioral tests in context, workspace, registry, adapter-schema, and runner test
modules. Retain all symlink, private-path, file-growth, and read-limit tests.
Deferred: files larger than the source-byte policy, artifact retrieval, summarization,
exact tokenization, and automatic rereading of truncated content.

## Follow-up correction: feedback across multiple batches

A user run with successful listing and reads exposed a gap: one batch could consume
the remaining context, leaving no room for a later assistant/tool-call message.
Before dispatching each subsequent batch, reserve the minimum envelopes across all
owned feedback in this run and rebalance it from original outcomes. Apply those
projections to earlier tool messages and append the new batch without changing any
call IDs, order, instructions, or assistant continuation. Do not rerun handlers or
rewrite earlier input for which no original outcome is available. Persisted original
outcomes remain complete; projected transcript metadata must disclose truncation.

Acceptance: listing, two large reads (separate or combined batches), and another
tool exchange can reach a final answer within the default 12,000 characters, with
no repeated handler execution, intact original outcomes, valid saved tool pairs,
and every actual model request within budget. Truly oversized mandatory messages
still fail before the next batch executes and identify the configurable limit.
