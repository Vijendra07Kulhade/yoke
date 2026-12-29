# agent-sessions

## Purpose

Preserve completed tool-assisted conversations across restarts with explicit replay authorization and private atomic storage.

These requirements carry forward the implemented V1 baseline. The original detailed
contract and its dated verification limits are retained below. Later features and
current operational guidance are described in [the evaluation guide](../../../docs/evaluation.md).

## Requirements

### Requirement: Completed conversation persistence
Yoke SHALL save only completed turns and preserve ordered messages, tool definitions and bounded execution outcomes. Snapshots MUST exclude reasoning and injected guidance.

#### Scenario: Interrupted turn
- **WHEN** a turn is truncated, cancelled or failed
- **THEN** previous completed history remains unchanged and no partial turn is saved

### Requirement: Explicit replay authorization
Yoke SHALL require explicit tool mode for tool-assisted history, validate current tool compatibility and replay saved exchanges without executing their calls.

#### Scenario: Resume tool history
- **WHEN** a session contains completed tool exchanges
- **THEN** resume requires tool mode and validates definitions before model access

### Requirement: Private versioned storage
Yoke SHALL validate snapshot versions, call/result matching, file type and the 8 MiB byte limit. Writes MUST use private permissions and atomic replacement. V1 reads MUST preserve originals and upgrade only on a successful save.

#### Scenario: Invalid snapshot
- **WHEN** a snapshot is malformed, unsupported or oversized
- **THEN** loading fails without overwriting the original

## Detailed V1 contract and historical context

# Spec: Persisted agent conversations — V1

Status: implemented, 2026-11-22. Module ID: `agent-sessions`.
Depends on `execution-core` and `tool-context`.
Inherits [shared conventions and commands](../../capability-map.md).

Baseline descriptions below refer to the pre-implementation review. Current behavior
and verification limits are documented in [the evaluation guide](../../../docs/evaluation.md).

## Objective and review baseline

Allow local interactive conversations to execute permitted tools and replay their
completed exchanges after restart. Current version-1 sessions permit only alternating
user/assistant text; agent runs are separate and their tool exchanges are not saved.

## CLI behavior

`start` remains text-only by default. Add `--tools` to `start` and `resume` to enable
the current registered read-only tools. File tools still require explicit current
workspace configuration. One-shot `agent PROMPT` remains available without persistence.
Model-requested tools never implicitly enable interactive tool mode.

Resuming without `--tools` is allowed for text-only history. If any saved turn contains
tool exchanges, require `--tools` before making a model request. Revalidate every
historically advertised tool used in those exchanges against current registry
metadata and the allowed-tool/access policy; unavailable or incompatible definitions
fail before model access, with a safe diagnostic. Historical unknown-tool attempts
with matching failure results remain replayable and do not become required registry
entries. Do not reauthorize historical file arguments or execute saved calls during
replay; an old file may no longer exist. Tool history authorizes no future operation.

## Session format and migration

Version 2 stores session ID, provider/model selection, and explicit completed turns.
Each turn contains one original user message, ordered assistant/tool messages,
completion finish reason, and the tool definitions used in its exchanges. The final
message must be an assistant response accepted as `COMPLETED` by execution-core.
Tool result records preserve model-facing projection metadata and the bounded JSON
execution outcome; validate matching call IDs, names, and order on load.

The wire structure is the following; fields abbreviated by comments here are
required to be fully encoded in actual JSON:

```text
{
  "version": 2,
  "id": "<32 lowercase hexadecimal characters>",
  "provider": "ollama",
  "model": "<selected model>",
  "turns": [
    {
      "messages": [/* user, assistant calls, tool feedback, final assistant */],
      "finish_reason": "stop",
      "tool_definitions": [/* advertised definitions referenced in this turn */],
      "tool_results": [/* bounded original outcomes in execution order */]
    }
  ]
}
```

Message records use `role`, `content`, and role-appropriate `tool_calls`, `tool_name`,
and `tool_call_id`; reasoning is rejected in V2 snapshots. Call records contain
`name`, JSON `arguments`, and an optional `call_id`. Tool-definition and result
records follow the shared contracts. Omit absent optional fields; reject unknown
fields, mismatched calls/results, non-JSON values, and incomplete turns. A migrated
V1 turn uses null `finish_reason` and empty tool arrays.

Store the transcript supplied by the runner, not its assembled request: system
instructions, injected project/skill bodies, and selected historical turns must not
be duplicated into new turns. Do not save reasoning. Tool-enabled replay therefore
starts from completed semantic history, not private continuation state. Adapters
requiring saved reasoning for such replay must reject that mode explicitly.

Version-1 files remain readable and map to completed text turns. Reading never rewrites
a file. The next successful completed save writes V2 atomically; no extra backup is
created because it would duplicate potentially sensitive history. Older releases
cannot resume V2 files; document this forward-only write migration. Unknown versions
and malformed originals are never overwritten. V1 turns lack a recorded finish
reason; preserve this uncertainty rather than inventing `STOP`.

Keep mode 0600 files and mode 0700 newly created directories, symlink/non-regular-file
rejection, and same-directory atomic replacement. Enforce an 8 MiB actual file-byte
limit on load and before replacement; overflow leaves the prior snapshot intact.
Flush and fsync the temporary file before replacement. On platforms supporting it,
fsync the directory after replacement; a failure at that point is reported as
durability unconfirmed, not as proof that the previous snapshot remains installed.
Multi-writer coordination remains unsupported and must be documented.

Project guidance and skills are rebuilt from current explicit configuration on resume.
Do not add configured credentials, endpoints, or absolute workspace paths as session
metadata. User and tool content can itself contain sensitive text; private storage
is required and is not content-based secret detection. Display that workspace
configuration must be supplied again when file tools are needed. A configuration
fingerprint is deferred; this release does not promise identical replay context.

## Acceptance criteria

- An interactive tool turn saves only after a final completed response and replays
  all ordered exchanges to a fresh provider without re-executing any saved calls.
- Unknown/invalid arguments and handled policy denials survive as legitimate tool
  results when the model subsequently completes the turn.
- Truncation, interruption, limit exhaustion, and provider failure save no partial
  turn. Previously completed history remains readable.
- A failed atomic save does not advance the in-memory session. A post-replacement
  durability error reports uncertainty and stops subsequent writes until reload.
- V1 text fixtures load unchanged and upgrade only on successful save. Unsupported
  versions and malformed/oversized snapshots are rejected without replacement.
- Tool mode is explicit, current tool compatibility is checked, and current workspace
  policy controls every new call. Missing workspace configuration never reuses an
  old implicit root.
- History selection trims whole tool-assisted turns while full bounded disk history
  remains unchanged. Reasoning and injected guidance do not appear in snapshots.
- `/history` distinguishes user, assistant, and tool entries and preserves the existing
  explicit full-tool-output option for payload display. Ordinary output avoids dumping
  saved file contents by default.

## Verification and exclusions

Use V1/V2 fixtures, temporary private stores, fake providers, save-failure injection,
and CLI start/resume integration tests. Run shared commands.
Deferred: durable in-progress checkpoints, action idempotency, external side-effect
tools, multi-writer locks, database migration, and exact configuration replay.
