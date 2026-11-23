# Spec: Execution core — V1

Status: implemented, 2026-11-22. Module ID: `execution-core`.
Inherits [shared conventions and commands](capability-map.md).

Baseline descriptions below refer to the pre-implementation review. Current behavior
and verification limits are documented in [the evaluation guide](../docs/evaluation.md).

## Objective and review baseline

Apply one completion policy across one-shot requests, text conversations, and tool
runs. Currently `AgentLoop.run`, `Conversation.send`, and the CLI classify completion
separately; the absence of tool calls is enough to declare success. A `LENGTH`
response is consequently saved as a completed turn.

## Contracts and module structure

- Add `contracts.py` for provider-neutral messages, responses, usage, tool metadata,
  and the provider protocol. It must not import CLI, policy, registry, storage, or
  adapter implementations. Keep `policy.py` responsible for authorization.
- Add `errors.py`: `HarnessError` is the safe-to-display base. Provider, context,
  storage, and execution errors are distinct subclasses. Preserve existing fixed
  error codes. Invalid tool requests remain model-visible `ToolResult` failures.
- Add `runner.py` containing `TurnRunner` and the run result/status records.
- `TurnRunner` receives provider, registry, context builder, limits, and optional
  observation dependencies. It does not print, read environment variables, or save.
- `Conversation` owns persistence. The CLI owns dependency assembly and rendering.
  Existing `AgentLoop` may temporarily delegate to the runner for import compatibility;
  do not keep two implementations of the loop.
- Preserve old public import locations using explicit re-exports during this release.

Proposed public interface:

```python
runner.run(request: ModelRequest, *, history: Sequence[Message] = ()) -> RunResult
```

`RunResult` contains status, optional final/partial response, new-turn messages,
tool results, model-call count, and an optional fixed error code. Historical messages
and injected guidance are not returned as newly generated transcript entries.
Statuses are `COMPLETED`, `TRUNCATED`, `FAILED`, and `CANCELLED`.
Expected operational failures return a result; invalid caller configuration raises
`ValueError`, and unexpected programming failures remain exceptions. Observation
storage failure stops dispatch and is reported without leaking its raw exception.
`COMPLETED` requires a final response and no error code; `TRUNCATED` requires the
partial response and `output_truncated`; other terminal statuses require a fixed
error code and may carry the last safely available response. Configuration failures
are not converted into synthetic model responses.

## Completion policy

| Response condition | Behavior |
| --- | --- |
| `LENGTH`, with or without tool calls | `TRUNCATED`; preserve partial text; execute no calls from that response |
| Valid tool calls, reason `TOOL_CALLS`, `STOP`, or absent | Continue through validated dispatch while budget remains |
| No calls and reason `STOP` or absent | `COMPLETED`; absent reason remains supported for existing adapters |
| `OTHER`, or `TOOL_CALLS` without calls | `FAILED`, code `unsupported_finish_reason`; no tool execution |

Empty assistant text remains valid; this proposal does not infer truncation from
text length or emptiness. Do not concatenate an automatic continuation or retry.
Provider adapters must preserve a reported length limit even if calls are present;
in particular, Ollama normalization must not overwrite `LENGTH` with `TOOL_CALLS`.
In text-only mode, unsolicited calls fail with `tool_calls_disabled` and never
execute; a reported `LENGTH` still takes precedence as truncation. In tool mode,
unknown names continue to receive bounded `unknown_tool` feedback through the
advertised-tool gate, allowing the model to recover.

CLI exit status: completed `0`, failure `1`, argument usage `2`, truncated `3`,
cancelled `130`. Partial answer text may print on stdout, accompanied by a concise
stderr status. Interactive mode reports a partial/failed turn and accepts another
input without committing it. Existing completed history remains unchanged.

Events keep model-request success distinct from run success: a returned truncated
response may complete the model-call event, but its turn finishes unsuccessfully
with `output_truncated`. Add explicit turn lifecycle events inside interactive
invocations; session lifecycle events continue to describe the whole invocation.
Add new error codes to the existing allowlist, never arbitrary provider text.

## Acceptance criteria

- The same scripted response has the same status through `ask`, `agent`, `start`,
  and `resume`; `LENGTH` never changes completed session history.
- A truncated tool response causes zero executions from that response.
- Ollama preserves `LENGTH` when its response also contains structured tool calls.
- Unreported finish reason preserves current adapter compatibility. Unknown reasons
  fail explicitly. Invalid combinations have deterministic safe diagnostics.
- Existing tool ordering, advertised-tool gate, policy checks, batch limits, and
  final-iteration prohibition remain enforced through the shared runner.
- One usage record is produced per returned provider response, including truncation;
  moving orchestration must not double-wrap tracking or observation.
- Core contracts import without importing registry, policy, CLI, or adapters.
- Each attempted turn emits one terminal turn event when tracing is enabled and
  the sink remains writable. Events contain no prompt, answer, or tool payload.
- Cancellation yields no further dispatch or completed save; provider failures
  remain safely classified without suppressing unexpected programming exceptions.

## Verification and exclusions

Use `unittest` parameterized subtests across entry points and finish reasons, plus
adapter-normalization and import-compatibility tests. Run the shared suite commands.
No new workflow framework, automatic continuation, or provider-specific branches
belong in the runner. The richer `Conversation.send` result is a documented Python
interface change; CLI compatibility is defined above.
