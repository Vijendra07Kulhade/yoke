# Yoke architecture

Yoke runs synchronously in one local process. Model adapters normalize external
payloads; one turn runner controls completion and dispatch; conversations save
completed turns. The CLI assembles dependencies and renders their results.

## Package map

Yoke uses a `src/` layout: install the package before running it, so checkout files
do not accidentally shadow an installed distribution. The repository keeps product
code, tests, executable examples, specs, and documentation in separate directories.

```text
src/yoke/
├── app/             # CLI composition and environment settings
├── core/            # Shared records, errors and transcript validation
├── runtime/         # Turn runner, conversations, agent loop and time budget
├── context/         # Context builder, guidance, skills and feedback projection
├── security/        # Workspace policy, credentials and guardrails
├── storage/         # Private JSON sessions and event files
├── observability/   # Metadata events and usage tracking
├── providers/       # Provider selection, HTTP transport, Ollama/gateway/fake
├── tools/           # Registered local tools, schemas and workspace I/O
├── integrations/
│   └── mcp/         # Optional stdio adapter and bundled read-only server
└── tasks/           # Backend-neutral task tracking
    ├── models.py    # Task records, IDs, errors and TaskStore protocol
    ├── memory.py    # Ephemeral adapter
    ├── policy.py    # Task permissions and explicit approvals
    ├── service.py   # Authorized typed operations and session linking
    └── factory.py   # Explicit backend factory selection

tests/               # Same responsibility groups, plus support/ and fixtures/
examples/            # Runnable demonstrations and synthetic workspaces
spec/                # Capability specifications
docs/                # Architecture, migrations, decisions and lesson guides
```

The few top-level Python files are entry points and explicit compatibility imports:
`__main__`, `cli`, `provider`, `contracts`, `errors`, and `agent`. They contain no
parallel implementation or dynamic import hooks. `yoke.context` and `yoke.tasks`
expose small public interfaces through their package initializers.

Dependency direction is explicit. Core imports only core and the standard library.
Runtime depends on contracts, context, tools and observability, and receives providers
and stores through interfaces. Provider wire formats remain in adapters. App composes
the parts. Storage imports task link records from `core/task_refs.py`, so importing it does not
load the task service or adapter package.
Task factories depend on the task protocol and adapters; records do not import the
factory, service, session store, or backend client. Five architecture tests protect
core/record independence, canonical internal imports, and public type identity.

Use package names rather than generic `utils` or `helpers` directories. Add a module
to its owning package; add an adapter at an existing protocol seam. This reorganization
does not introduce a DI framework, additional runtime dependency, or behavior change.

```mermaid
flowchart TD
    CLI[CLI: configuration and rendering] --> Conversation[Conversation: completed-turn saves]
    CLI --> Runner[TurnRunner]
    Conversation --> Runner
    Runner --> Context[ContextBuilder and feedback projection]
    Runner --> Provider[ObservedProvider and UsageTrackingProvider]
    Provider --> Adapter[Ollama or injected adapter]
    Adapter --> Transport[Bounded HTTP transport]
    Runner --> Registry[ToolRegistry]
    Registry --> Policy[ToolPolicy]
    Registry --> Handler[Trusted tool handler]
    Conversation --> Store[Private JSON session store]
    Runner --> Events[Metadata execution events]
```

## CLI ownership

The application separates three responsibilities:

- `app/arguments.py` builds the parser and resolves invocation-time defaults.
- `app/cli.py` validates command combinations, composes providers, context, tools,
  tracing and stores, and dispatches commands.
- `app/terminal.py` renders results, history, usage and tool feedback, and owns the
  interactive input loop. It receives an already configured `Conversation`.

Argument and terminal modules do not import the CLI composition entry point.
Terminal code does not construct model adapters or choose routing, policy or
context settings. The existing provider-factory injection remains at `main`.
This keeps CLI presentation changes separate from model/runtime wiring without
introducing another execution path or a dependency-injection framework.

Parser construction stays per invocation: environment settings and state-directory
fallbacks must not freeze at import time. Output, exit codes, trace failure handling
and completed-turn persistence retain their existing behavior, covered by the
CLI and integration tests.

## Contracts and errors

`core/contracts.py` owns provider-neutral message, response, usage, tool metadata, and
execution-context interfaces. It imports no registry, policy, CLI, or adapter.
The public `provider.py` and `tools/registry.py` re-export their previous public types for callers
using those module paths within the renamed `yoke` package.

`HarnessError` is the safe operational-error base. Provider, context, execution,
session, and event-store failures have separate subclasses. `TurnRunner` returns
`RunResult` for expected execution failures; caller configuration and programming
errors remain exceptions. `AgentLoop` delegates to the same runner but retains its
exception-based compatibility interface. Storage failure in `Conversation.send`
raises `SessionError` and stops the interactive invocation.

## One turn

1. Validate current configuration and any replayed tool definitions before inference.
2. Start a fresh cooperative time budget and, if tracing, a turn event.
3. Assemble mandatory system, project, skill, current-user, and active-tool content.
   Select recent completed historical turns only as whole turns.
4. Call the observed/tracked provider. Each returned response contributes usage once.
5. Classify the finish reason. `LENGTH` is truncated, including when calls are present;
   `OTHER` and a call-free `TOOL_CALLS` response fail. `STOP` or an absent reason can
   complete a call-free response. An absent reason is not proof of model certainty.
6. For tool calls, check the advertised names and iteration/batch limits. Reserve the
   entire minimum feedback batch before executing any handler, validate arguments,
   enforce policy, and execute sequentially.
7. Preserve original outcomes separately; project model feedback into the remaining
   character budget. Repeat until completion, failure, cancellation, or a limit.
8. Save a completed turn when running a conversation. Never commit a partial turn.

The runner returns only new-turn transcript entries, not injected guidance or the
history selected for a model request. Reasoning may be replayed within an active
turn but is excluded from saved sessions and normal rendering.

## Context and tool feedback

The default 12,000-character budget measures normalized serialized request JSON;
it is not an exact tokenizer or a guarantee about a provider's context window.
Historical turns are expendable; current-turn tool pairs remain mandatory. Project
guidance and selected skill instructions are rebuilt from current configuration.

`read_file` returns at most 100 lines by default, with range/EOF/continuation metadata.
The default whole source-file size limit remains 65,536 bytes. Trusted instruction
and skill loaders use bounded whole-document reads instead of paginated tool reads.

Feedback space is allocated across the actual pending batch. File content may be
projected to a prefix with explicit metadata. Partial lines have no false next-line
cursor. Other oversized JSON outcomes become `output_too_large` feedback; their
original handler outcomes are retained. Yoke does not execute automatic follow-up reads.

When another tool batch arrives, the runner rebalances all feedback generated during
that turn against the new assistant/call overhead, using the original outcomes.
Earlier file excerpts can shrink while every call/result pair and its ID remains.
Feedback supplied in the initial request has no original outcome owned by this run
and is left unchanged. Instructions, user text, assistant text/reasoning, and tool
arguments stay mandatory; if their minimum envelopes cannot fit, the error suggests
raising `--context-budget-chars`. Saving a completed turn retains original outcomes
separately from its final projected transcript.

## Storage, tracing, and privacy

V2 session snapshots (and V3 snapshots with task links) contain completed turns, original user text, ordered tool
exchanges, finish reasons, used tool definitions, and bounded original tool outcomes.
They may contain permitted file contents and other sensitive conversation text.
They omit reasoning, injected instruction bodies, and configured endpoint/credential
metadata. Existing V1 text snapshots migrate in memory and upgrade on successful save.

Snapshots have an 8 MiB limit. A temporary private file is flushed and fsynced before
atomic replacement; directory fsync is attempted on supporting platforms. A failure
after replacement is reported as durability unconfirmed and requires reload before
another save through that store. Snapshots are not in-progress checkpoints or a
transaction with model inference. Only one writer per session is supported.

Events contain allowlisted metadata rather than conversation or tool bodies. Each
invocation has a trace ID; each runner turn has a turn ID. Model-call success, turn
success, and invocation success are distinct. A handled failed interactive turn can
be followed by a successful turn and a normal invocation exit. Tool success does not
prove the model finished, and turn completion does not prove the answer is factual.

Trace inspection preserves valid matching traces while reporting unreadable candidates
or missing terminal events as incomplete. Direct lookup of a malformed trace fails.
Writes remain fail-closed: a broken event sink stops further dispatch.

New files use mode 0600 and newly created private directories use mode 0700. Existing
directory permissions are not retroactively changed. There is no external telemetry.

## Resource and trust limits

- Model calls: 6 per turn; tool calls: 8 per response.
- Successful HTTP response: 4 MiB, including capability probes, using bounded reads.
- Socket inactivity: 120 seconds, capped by remaining turn time where possible.
- Cooperative elapsed budget: 300 seconds per turn, excluding user input time.

Deadline checks stop new work and reject late answers. Blocking handlers, DNS, and
header reads may overrun until control returns or a socket timeout fires. Arbitrary
Python handlers are trusted code; Yoke does not forcibly interrupt or sandbox them.

Workspace policy checks registered capabilities, paths, sensitive names, file types,
and byte/list limits. Descriptor-relative opens reduce symlink-swap races. Both
`.yoke` and `.vk_harness` state are private to file tools. This is not content-based
secret detection, hard-link provenance enforcement, or OS process isolation.

No automatic retries, automatic truncation continuation, external side-effect tools,
summarization, distributed execution, or multi-writer storage are implemented.
See [decisions](decisions/0001-completion-and-runner.md),
[migrations](migrations.md), and [evaluations](evaluation.md).


## Optional local MCP adapter

Lesson 13 adds an explicitly configured stdio SDK bridge behind ToolRegistry. The
bundled static read-only server exposes lookup_project_info, registered as
mcp_project_lookup_project_info with trusted local metadata. Discovery is separate
from invocation; registry, source/tool policy, argument/result inspection, model
egress checks, and output validation remain independent boundaries. Each operation
owns a short-lived SDK session and bounded connection/call waits, with SDK-managed
subprocess cleanup. No arbitrary server executable, remote MCP, or third-party
server is enabled. See [lesson 13](lesson-13-mcp.md) for optional installation,
configuration, lifecycle, audit behavior, and resource/isolation limits.
