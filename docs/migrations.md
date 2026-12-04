# Migrating to Yoke

## Name and state

The distribution and Python package are `yoke`. Use `python -m yoke` and update
`vk_harness` imports to `yoke`. The installed console entry point is `yoke`.
The enclosing checkout directory may retain its original name.

| New setting | Legacy fallback |
| --- | --- |
| `YOKE_SESSION_DIR` | `VK_HARNESS_SESSION_DIR` |
| `YOKE_EVENT_DIR` | `VK_HARNESS_EVENT_DIR` |
| `YOKE_WORKSPACE_ROOT` | `VK_HARNESS_WORKSPACE_ROOT` |
| `YOKE_RUN_TIMEOUT` | `VK_HARNESS_RUN_TIMEOUT` |

Explicit CLI flags override environment settings. An explicitly set new variable,
even if empty, takes precedence over a legacy value; invalid empty paths fail clearly.
With no explicit store configuration, each store uses `.yoke/KIND`, falling back to
an existing `.vk_harness/KIND` only when the corresponding new store does not exist.
The rename does not move or rewrite existing state. Generic `MODEL_*` variables and
the Ollama aliases keep their existing precedence.

## Completion and Python interfaces

`TurnRunner.run(request, history=...)` and `Conversation.send(text)` return a
`RunResult`, with `status`, optional `response`, new `messages`, original `tool_results`,
advertised `tool_definitions`, `iterations` (attempted model calls), and an optional
operational `error`/`error_code`. Check `status` before consuming a final answer:

```python
from yoke.provider import ModelRequest
from yoke.runtime.runner import RunStatus, TurnRunner

result = TurnRunner(provider).run(ModelRequest.from_prompt("hello"))
if result.status is RunStatus.COMPLETED:
    print(result.response.content)
```

`AgentLoop.run` keeps its exception-based interface and delegates to the same runner.
Provider-neutral types remain importable from `yoke.provider` and tool metadata from
`yoke.tools.registry`; new code may import them directly from `yoke.core.contracts`.
Malformed `ModelResponse` fields now fail construction. Use normalized enum members
for finish reason and response source. `HarnessError` is the common operational
base; context, storage, and execution errors are no longer subclasses of `ModelError`.

Custom provider implementations must accept the optional keyword
`complete(request, *, context: ExecutionContext | None = None)`. Honor context checks
before/after blocking operations and carry the same budget into capability probes.
There is no compatibility retry on `TypeError`. Custom transports must also accept
`max_response_bytes` and `context`, enforce bounded reads, and close on every exit.
Ollama rechecks returned body length but cannot undo an allocation made by an
unbounded custom transport.

## Tool parameters and file pages

Tools support required string arguments and optional bounded integer arguments.
Booleans are not integers. Unknown fields and invalid ranges fail before execution.

`read_file(path, start_line=1, max_lines=100)` replaces default whole-file tool output.
Responses include `path`, `content`, whole-source `bytes`, one-based `start_line`,
nullable `end_line`, `eof`, `truncated`, and nullable `next_line`. For files larger
than the source-byte policy, paging still fails; raise that policy explicitly if
appropriate. Follow `next_line` for further pages. A line clipped by context projection
is marked partial and has no safe line continuation cursor.

Model feedback may be smaller than the actual tool outcome. Check feedback projection
metadata; do not interpret `output_too_large` as proof that the handler failed.

## Saved conversations

Use `start --tools` and `resume ID --tools` to enable tool-assisted conversations.
File tools require a current workspace root. Histories containing tool exchanges
require explicit tool mode and compatible registered definitions before inference.
Replaying a history never executes its old calls. Unknown-tool failure attempts remain
valid history; missing known definitions or denied current capabilities prevent resume.

V1 snapshots load without a write and migrate to V2 on the next successful save.
Unlinked snapshots are V2. Linked snapshots use V3 with validated store/task ID
references in `task_links`; old releases cannot read V3. V1/V2 remain readable,
and links survive new completed turns without replaying task mutations. See
[lesson 14](lesson-14-tasks.md) for the current fake-store and Beads setup status.
V2 stores complete tool turns and original outcomes, but no
reasoning. Old releases cannot read V2; no automatic backup or downgrade is created.
Export/copy a private V1 snapshot yourself before upgrading if old-release access
is required. Unknown versions and malformed files are never overwritten.

Use `session.append(CompletedTurn(...))` to append a structured turn. The legacy
`Session(..., messages=...)` constructor accepts completed text pairs only. Supplying
both structured turns and conflicting flat messages fails instead of discarding metadata.
The 8 MiB store limit rejects an oversized new snapshot without pruning history.

After a post-replacement directory-sync failure, the new file may already be installed.
The store blocks further saves for that ID until a successful reload. A completed
operation is not retried automatically, and no partial turn is committed on truncation,
cancellation, deadline exhaustion, or provider failure.

## CLI statuses and events

| Exit code | Meaning |
| --- | --- |
| 0 | Completed one-shot turn, normal interactive exit, or complete inspection |
| 1 | Configuration/operational failure or no inspectable match |
| 2 | Argument usage error |
| 3 | Truncated one-shot answer; partial text may be on stdout |
| 4 | Incomplete trace inspection with valid events on stdout and warnings on stderr |
| 130 | Cancellation |

Interactive failed or truncated turns leave the prompt open; they do not dictate the
eventual invocation exit code. Storage failure stops the invocation.

Events now include `turn_started`, `turn_finished`, and `turn_failed`, plus `turn_id`.
New fixed error codes describe truncation, unsupported completion/capability, disabled
tool mode, oversized feedback/HTTP output, deadline expiry, and uncertain durability.
Older strict event readers may reject the extended schema. Current readers accept
old records without a turn ID. `JsonEventStore.read` stays strict; `inspect` exposes
valid events plus safe diagnostics for partial session lookup.


## Package organization

Implementation now lives under `src/yoke/`. Refresh an existing editable installation
once so its import path points at `src/`:

```bash
python -m pip install -e .
# Or, when using the optional local MCP integration:
python -m pip install -e '.[mcp]'
```

`yoke`, `python -m yoke`, and `python -m yoke.tools` retain their commands. Session
V1/V2/V3 data and `.yoke`/legacy store paths are unchanged. No task backend was added.
The existing `yoke.provider`, `yoke.contracts`, `yoke.errors`, `yoke.agent.AgentLoop`,
and `yoke.cli.main` public imports remain explicit re-exports of the same classes
and functions. `yoke.context` and `yoke.tasks` remain public package interfaces.

Internal module imports move as follows. Use these canonical locations for new code;
private monkeypatch targets likewise need their implementation's new module path.

| Previous implementation | Canonical location |
| --- | --- |
| `yoke.config`, `yoke.cli` | `yoke.app.config`, `yoke.app.cli` |
| `yoke.contracts`, `yoke.errors`, `yoke.transcript` | `yoke.core.contracts`, `yoke.core.errors`, `yoke.core.transcript` |
| `yoke.runner`, `yoke.agent`, `yoke.conversation`, `yoke.limits` | Corresponding module under `yoke.runtime` |
| `yoke.context` | `yoke.context.builder` (public builder exports remain on `yoke.context`) |
| `yoke.feedback`, `yoke.instructions`, `yoke.skills` | Corresponding module under `yoke.context` |
| `yoke.policy`, `yoke.guardrails`, `yoke.credentials` | Corresponding module under `yoke.security` |
| `yoke.sessions`, `yoke.event_store` | Corresponding module under `yoke.storage` |
| `yoke.events`, `yoke.usage` | Corresponding module under `yoke.observability` |
| `yoke.factory`, `yoke.transport` | `yoke.providers.factory`, `yoke.providers.transport` |
| `yoke.mcp_adapter`, `yoke.mcp_server` | `yoke.integrations.mcp.adapter`, `yoke.integrations.mcp.server` |
| `yoke.task_factory` | `yoke.tasks.factory` (also exported by `yoke.tasks`) |
| Task records, fake, policy and service previously in `yoke.tasks` | `yoke.tasks.models`, `.memory`, `.policy`, `.service`; public exports preserved |

Tests are grouped by responsibility under `tests/`; discovery remains
`python -m unittest discover -s tests -v`. Lint/compile targets now use `src`, and
mypy uses `src/yoke`. Demos still run from the checkout as `python -m examples.NAME`
after installation. Shared synthetic gateway builders moved to `tests.support`.

## Lesson 16 edit events

Execution events add optional `proposal_id` and the `edit` entry point with
`edit_proposed`, `edit_approved`, `edit_rejected`, `edit_applied`, and `edit_failed`.
Old events without `proposal_id` remain readable (the value defaults to null).
Older readers may reject new event fields/types. Session formats remain unchanged;
proposals and approvals are not saved or replayed through sessions. Existing tool
policy stays read-only. Workspace editing uses the explicit CLI `edit` command and
its separate write-policy opt-in and per-proposal approval.

## Lesson 18 route configuration and events

The CLI composes model adapters through `ModelRouter`. Existing provider/model
environment settings remain supported; a trusted `--routing-config` file supplies
explicit route settings instead, with local as the default for new commands. Resume
retains its saved provider/model and rejects conflicting route configuration. Existing
session versions remain unchanged; route capability files, labels/grants, endpoints
and credentials are not persisted into a session.

Execution events add optional `route_name` (`local`/`enterprise`) and `route_selected`,
`route_denied`, `route_failed` types. Old events without this field remain readable;
older software may reject new fields/types. Routing is metadata only: no request text,
model name, endpoint or credential is recorded. See [lesson 18](lesson-18-routing.md).
