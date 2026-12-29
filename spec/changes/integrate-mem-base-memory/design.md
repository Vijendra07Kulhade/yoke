# Design

## Context

See proposal.md for motivation. Both packages support Python 3.11+. Yoke has no base runtime dependencies and already provides an optional MCP extra. The sibling ../memory-svc package offers MemoryService with in-memory and self-hosted Mem0 backends. Its add operation always uses infer=True and accepts messages plus metadata, without separate latest/context arguments.

Conversation stores completed turns after successful execution. ContextBuilder.for_turn currently retrieves Markdown knowledge once and freezes it for tool iterations. The session-memory spec adds behavior without changing session serialization, replay authorization or tool result pairing.

## Goals / Non-Goals

Provide installation and provisioning as an independently verifiable milestone, followed by explicit whole-session extraction and bounded recall. Keep mem-base unchanged.

Defer automatic extraction, SQLite memory storage, hosted Mem0, offline recall, distributed writers and native PostgreSQL bundling. A normal session exit has no memory side effects.

## Decisions

### Optional installation and configuration

Add the mem-base extra depending on a tested compatible range of mem-base[mem0]. Import it lazily. Package a pinned Compose template through setuptools package data and load it with package resources. Do not run setup during pip installation.

Maintain private user database profiles and explicit project enablement. Use a stable project ID as MemoryScope.account_id and leave run_id unset for cross-session recall. Search with combine_scopes=False. Scope-check records before ID-based inspection, updates and deletion. Do not use the working-directory basename as identity.

Store database mode, model IDs, dimensions and collection names separately from secrets. External credentials come from YOKE_MEMORY_DATABASE_URL. Local credentials are generated once into private state. Tests override the state directory. Profile changes must not silently rebind existing project memories.

Extraction and embedding providers are configured independently of the main agent model. Use existing Ollama or OpenAI-compatible mem-base configuration. Disclose extraction, embedding and query destinations. Changing embedding model or dimensions requires a new compatible collection.

### Local and external PostgreSQL

Proposed commands are memory init --local, init --external, start, stop, status and doctor. Local init checks Docker Compose, starts a loopback-bound pinned pgvector image with a persistent named volume and a bounded health wait, provisions vector support and saves configuration atomically. Repeated init reuses the volume and credentials. Stop never removes data.

External mode performs no Docker calls. Diagnose connectivity, vector extension and privileges before constructing the backend. Mem0 may create tables and indexes, so document those permissions. Administrators install vector where necessary. Failures preserve previous settings. Doctor reports database and provider readiness separately and never prints secrets.

### Whole-session extraction

Provide memory extract --session ID and an interactive /memory extract command. The latter selects the current saved snapshot. A command is user authorization to process and persist that snapshot. Display session identity, turn count and destinations before dispatch. Report resulting adds, updates and deletes afterward. No separate post-extraction approval gate is introduced.

Create a harness-owned extraction envelope from original saved completed turns.

```json
{
  "session_id": "source-session",
  "latest_exchange": {
    "turn_index": 3,
    "user": "latest user message",
    "assistant": "latest final answer"
  },
  "previous_context": [
    {"turn_index": 1, "user": "earlier message", "assistant": "earlier answer"},
    {"turn_index": 2, "user": "another message", "assistant": "another answer"}
  ]
}
```

Both sections are extraction sources. Chronology and the latest section help resolve references and changed preferences, but their labels confer no tool authority. This avoids both latest-only extraction and an undifferentiated transcript.

Proposed V1 boundary uses the original user and final assistant text in each completed turn. It excludes intermediate tool messages, reasoning and injected guidance. Assistant claims remain claims, with no assertion that a completed turn proves verification.

Keep the two-part envelope as Yoke's neutral input contract and receipt digest. The adapter serializes it into ordered native user/assistant messages for MemoryService.add, labeling user messages with previous_context or latest_exchange and their turn index. Initial one-message JSON serialization produced unreliable extraction in live tests. Native roles preserve the SDK's conversation handling without changing the public input contract. Never splice conversation text into executable configuration or trusted instructions. Retain session ID, terminal turn index, payload digest and operation ID in metadata. This avoids a second extraction model call or changes to mem-base. Verify behavior live, because the existing extraction prompt was written for ordinary messages.

Use a configurable extraction character ceiling, initially 64,000 serialized characters, in addition to session file limits. Reject an oversized envelope before submission with guidance to increase the ceiling within model capacity. Preserve the entire history. Do not silently trim or summarize it. Backend context errors remain explicit failed extractions. The ceiling is an operational bound and does not promise model token compatibility.

### Mutation lifecycle

Keep lightweight private operation receipts for scope, source digest, submitted/confirmed/failed/unknown state and returned record IDs. Receipts contain no transcript body. Network failure after dispatch leaves an unknown outcome and requires inspection before another submission. Do not promise idempotency or exact-content persistence. Repeated user requests may reprocess the session through Mem0.

Expose memory list, search, show ID, update ID TEXT and forget ID. Use current backend results as authoritative. Forget deletes active backend records and does not erase session history or backups. Re-extracting retained session content can recreate a forgotten fact. Strong source suppression is deferred and must be documented.

### Recall integration

Assemble the adapter in app/cli.py and close it on CLI teardown. Extend ContextBuilder.for_turn independently of whether knowledge_store is configured. Search once using the guarded current question. Freeze candidates across tool iterations and rank within the selected project.

Start with five hits and 2,000 serialized characters. Treat recall as optional evidence and trim it as mandatory tool context grows. Apply output filtering to retrieved text and include IDs and source references where available. Preserve original session messages. Bound database and provider timeouts within the turn budget. If memory fails, emit a safe diagnostic and continue without it.

### Installation and integration testing

For development, install ../memory-svc[mem0] and .[mem-base] as editable packages into one fresh environment.

For release verification, build both packages into an empty artifact directory, install Yoke's wheel extra in a clean environment outside both checkouts and constrain mem-base to the local wheel. Do not request mem-base directly in this check, so a missing dependency declaration is detected. Verify import origins, pip check, memory help and Compose resource loading. Also exercise the base install and combined MCP extra.

Use deterministic backend doubles and the in-memory service for ordinary CI. Test that the extraction envelope covers every eligible exchange exactly once in the correct section, excludes tool data and fails before dispatch on oversize. Test unknown outcomes and no background writes.

Opt-in integration uses isolated configuration, ports, volumes and collections. A second independently started container simulates external PostgreSQL without giving Yoke lifecycle ownership. Live tests use configured models, synthetic facts in both latest and prior sections, explicit extraction and cross-process recall. Check restart persistence, project isolation, updates, deletion and outages. Cleanup touches only test resources.

## Risks / Trade-offs

- Inferred writes can rewrite or delete existing facts. Display actual mutations and require explicit extraction commands.
- Full-session input grows with session length and consumes model context. Reject oversized requests transparently and document the configurable bound.
- A structured envelope can affect extraction quality. Test facts found only in previous_context and reference resolution across both sections with live models.
- Stored assistant text can contain mistakes or instructions. Preserve provenance and treat recalled text as untrusted evidence.
- Deletion does not prevent later explicit re-extraction. State this limit rather than promising permanent suppression.

## Migration Plan

Ship package installation and both database modes first. Add the session extraction adapter and commands, then context recall. Existing users stay disabled until explicit project enablement. No session-file migration is needed. Rollback disables memory and preserves receipts, volumes and external data.

## LLD contract for review

This contract refines the decisions above. It is a Brownfield design because it affects context assembly, CLI dispatch and installed-package behavior. Approval of this delta is required before source implementation.

### 1. Existing contract audit

| Existing boundary | Verified consumers and constraints |
| --- | --- |
| src/yoke/context/builder.py, ContextBuilder.for_turn(request) and build(request, history=()) | TurnRunner calls for_turn once. FeedbackBudget.prepare also calls build. Guidance must not enter saved original messages. |
| src/yoke/context/builder.py, ContextReport | CLI context rendering and tests consume to_dict(). Existing fields and keys must remain compatible. |
| src/yoke/runtime/runner.py, TurnRunner.run(request, history=()) | AgentLoop and Conversation share the runner. Input filtering precedes context retrieval. RunBudget provides check() and remaining(). |
| src/yoke/runtime/conversation.py, Conversation.send(text) | Saves completed turns only. No extraction hook belongs in send or its save path. |
| src/yoke/storage/sessions.py, Session and SessionStore | Session.turns provides ordered CompletedTurn values. Legacy text messages normalize to turns. Session schema and disk limits remain unchanged. |
| src/yoke/app/terminal.py, interactive(conversation, show_tool_output=False) | Handles /history and /exit directly. A new optional callback can handle extraction without adding persistence to Conversation. |
| src/yoke/tasks/factory.py, create_task_store(backend, adapters=None) | Demonstrates explicit host-owned factory injection. Reuse this pattern for memory without modifying task stores. |
| ../memory-svc/src/mem_base/client.py, MemoryService | add accepts messages/scope/metadata. search and list accept scope. get/update/delete accept only ID. Adapter must verify scope before exposing or mutating records. |

Existing regression anchors include tests/knowledge/test_markdown.py for once-per-turn retrieval, tests/context/test_context.py for whole-turn and mandatory budgets, and tests/context/test_tool_feedback.py for result reservation. Existing session and CLI suites must continue to pass. No external consumers beyond the repository were verified.

### 2. Current contract review

- Preserve the synchronous runner, completed-only persistence, immutable records and explicit dependency injection.
- Preserve KnowledgeStore as file-oriented retrieval. Its path/line DTO cannot represent memory mutations or provenance cleanly.
- Fix the for_turn early return when no knowledge vault exists, so memory-only recall works.
- Avoid adding memory as mandatory guidance. It would displace tool feedback and could turn a successful read into context_budget.
- Keep SDK imports out of core, context and runner. Importing mem_base there would make the optional extra effectively mandatory.
- Existing mem-base configuration does not expose every transport timeout uniformly. The adapter must document cooperative bounds and test configured database/model timeouts rather than promise hard preemption.

### 3. Change strategy options

| Option | Benefits | Drawbacks | Blast radius | Migration effort |
| --- | --- | --- | --- | --- |
| Direct SDK calls from CLI and ContextBuilder | Few initial types | SDK DTOs and lifecycle leak into core consumers | High | Low initially |
| Yoke protocol with one mem-base adapter | Explicit scope, replaceable provider, shared conformance tests | Adds neutral DTO translation | Medium | Low |
| General plugin discovery framework | Automatic discovery of third-party packages | More startup behavior and configuration to secure and maintain | High | Medium |

Recommend the Yoke protocol and explicit factory map. Adding another provider requires a new adapter and configuration translator, with no changes to the runner, session format or context contracts.

### 4. Proposed design delta

#### File and dependency plan

```text
src/yoke/memory/
  models.py                    [NEW] Frozen neutral DTOs, errors and protocols
  service.py                   [NEW] Project binding, receipts and lifecycle
  extraction.py                [NEW] Session --> two-part envelope
  recall.py                    [NEW] Bound service --> read-only recall source
  config.py                    [NEW] Validated profiles and secret references
  state.py                     [NEW] Private JSON bindings and operation receipts
  factory.py                   [NEW] Explicit backend factory selection
  adapters/mem_base.py          [NEW] Only module importing mem_base
  infrastructure.py            [NEW] Explicit PostgreSQL provisioning/diagnostics
  resources/compose.yaml       [NEW] Managed PostgreSQL template
src/yoke/app/memory_cli.py      [NEW] Memory arguments, commands and rendering
src/yoke/app/cli.py             [MODIFY] Early memory dispatch and dependency assembly
src/yoke/app/terminal.py        [MODIFY] Optional extraction callback
src/yoke/context/builder.py     [MODIFY] Optional recall and evidence budget
src/yoke/context/feedback.py    [MODIFY] Exclude optional recall from reservation
src/yoke/runtime/runner.py      [MODIFY] Pass existing ExecutionContext to preparation
pyproject.toml                 [MODIFY] Extra and resource inclusion
tests/memory/                  [NEW] Shared provider contract and lifecycle tests
tests/app/test_memory_cli.py    [NEW] Commands and default-off behavior
scripts/check_memory_distribution.py [NEW] Clean wheel installation
scripts/check_memory_integration.py  [NEW] Opt-in database/model tests
```

Dependency direction is app --> service --> MemoryBackend, with adapters implementing MemoryBackend.
ContextBuilder depends only on the read-only RecallSource protocol and neutral DTOs.
Infrastructure is called only by setup/lifecycle commands. Runner imports no SDK.
No changes to providers, ToolRegistry, KnowledgeStore or session serialization.

#### Neutral types and provider signatures

All proposed signatures are synchronous. Frozen dataclasses use standard-library types.
The following are signatures only. Validation occurs at construction and service boundaries.

```python
# memory/models.py
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal, Protocol
from yoke.core.contracts import ExecutionContext
from yoke.core.errors import HarnessError

@dataclass(frozen=True)
class MemoryScope:
    profile_id: str
    project_id: str

@dataclass(frozen=True)
class Exchange:
    turn_index: int
    user: str
    assistant: str

@dataclass(frozen=True)
class ExtractionInput:
    session_id: str
    latest_exchange: Exchange
    previous_context: tuple[Exchange, ...]

@dataclass(frozen=True)
class Provenance:
    session_id: str
    through_turn: int
    input_digest: str

@dataclass(frozen=True)
class MemoryRecord:
    id: str
    scope: MemoryScope
    content: str
    kind: Literal["semantic", "episodic", "preference"]
    sources: tuple[Provenance, ...] = ()

@dataclass(frozen=True)
class MemoryHit:
    record: MemoryRecord
    score: float

@dataclass(frozen=True)
class MemoryMutation:
    id: str
    event: Literal["add", "update", "delete", "none"]
    content: str | None

@dataclass(frozen=True)
class MutationResult:
    operation_id: str
    status: Literal["confirmed", "failed", "unknown"]
    changes: tuple[MemoryMutation, ...]
    error_code: str | None = None

class MemoryError(HarnessError): ...
class MemoryUnavailable(MemoryError): ...
class MemoryScopeError(MemoryError): ...
class MemoryUnsupported(MemoryError): ...

class MemoryBackend(Protocol):
    def extract(self, scope: MemoryScope, source: ExtractionInput, *,
                operation_id: str, context: ExecutionContext) -> MutationResult: ...
    def search(self, scope: MemoryScope, query: str, *, limit: int,
               context: ExecutionContext) -> tuple[MemoryHit, ...]: ...
    def list(self, scope: MemoryScope, *, limit: int,
             context: ExecutionContext) -> tuple[MemoryRecord, ...]: ...
    def get(self, scope: MemoryScope, record_id: str, *,
            context: ExecutionContext) -> MemoryRecord | None: ...
    def update(self, scope: MemoryScope, record_id: str, content: str, *,
               operation_id: str, source: Provenance | None,
               context: ExecutionContext) -> MutationResult: ...
    def delete(self, scope: MemoryScope, record_id: str, *,
               operation_id: str, context: ExecutionContext) -> MutationResult: ...
    def close(self) -> None: ...

class RecallSource(Protocol):
    def search(self, query: str, *,
               context: ExecutionContext | None) -> tuple[MemoryHit, ...]: ...

# memory/config.py
@dataclass(frozen=True)
class MemoryProfile:
    id: str
    backend: str
    settings_path: str  # adapter-owned private configuration, never a session field

# memory/factory.py
MemoryBackendFactory = Callable[[MemoryProfile], MemoryBackend]
def create_memory_backend(
    profile: MemoryProfile, *,
    adapters: Mapping[str, MemoryBackendFactory] | None = None,
) -> MemoryBackend: ...

# memory/extraction.py
from yoke.storage.sessions import Session
def extraction_input(session: Session, *, max_characters: int) -> ExtractionInput: ...

# memory/service.py
class ProjectMemory:
    def extract(self, session: Session, *,
                context: ExecutionContext) -> MutationResult: ...
    def search(self, query: str, *, limit: int,
               context: ExecutionContext) -> tuple[MemoryHit, ...]: ...
    def list(self, *, limit: int, context: ExecutionContext) -> tuple[MemoryRecord, ...]: ...
    def get(self, record_id: str, *,
            context: ExecutionContext) -> MemoryRecord | None: ...
    def update(self, record_id: str, content: str, *,
               context: ExecutionContext) -> MutationResult: ...
    def forget(self, record_id: str, *,
               context: ExecutionContext) -> MutationResult: ...
    def close(self) -> None: ...
```

ProjectMemory is constructed from the resolved scope, profile, backend and state repository.
Its scope is fixed for its lifetime. It creates operation IDs and records transitions.
The factory is the sole backend selector. Unknown providers fail explicitly.
All methods above are mandatory for a full V1 provider. Unavailable capabilities raise
MemoryUnsupported before dispatch. No in-memory fallback follows a remote failure.

#### Existing signature deltas

```python
# context/builder.py, additive keyword parameters
ContextBuilder.__init__(..., recall_source: RecallSource | None = None,
                        memory_max_characters: int = 2000)
ContextBuilder.for_turn(request: ModelRequest, *,
                        context: ExecutionContext | None = None) -> ContextBuilder
ContextBuilder.build(request: ModelRequest, *, history: Sequence[Message] = (),
                     include_memory: bool = True) -> ContextResult
# ContextReport appends memory_ids: tuple[str, ...] = ()
# to_dict adds IDs/counts only, without content or source transcript text.

# runtime/runner.py
# Pass context=budget to for_turn. Public run signature remains unchanged.

# context/feedback.py
# Reservation calls build(..., include_memory=False).
# Actual requests select optional memory only after mandatory content fits.

# app/terminal.py
interactive(conversation: Conversation, *, show_tool_output: bool = False,
            extract_memory: Callable[[Session], MutationResult] | None = None) -> None
```

Default arguments preserve existing callers. for_turn freezes filtered hits once.
build adds memory only in space remaining after mandatory content and selected history.
Feedback reservation omits memory so it cannot consume space reserved for results.
Programming exceptions still surface. Expected memory failures become safe diagnostics.
Cancellation and an exhausted turn deadline propagate through the existing runner policy.

#### Data and storage contract

No Yoke PostgreSQL DDL or session schema change is required. Mem0 owns its vector
tables and indexes. Adapters own backend schema and metadata translation.

Local state uses versioned private JSON with atomic replacement, following session storage.
State roots have mode 0700 and files mode 0600 where supported. Reject symlinks.

```text
profiles/<profile-id>.json
  version=1, id, backend, settings_path
  unique filename by profile ID; settings_path references private adapter configuration
projects/<project-id>.json
  version=1, project_id, canonical_workspace, profile_id, enabled
  project_id generated once; workspace matches the selected binding
operations/<operation-id>.json
  version=1, operation_id, profile_id, project_id,
  action=extract|update|delete, target_id?, session_id?, through_turn?, input_digest?,
  state=submitted|confirmed|failed|unknown, record_ids[], error_code?
  operation_id is UUID; extract requires session_id, through_turn and input_digest
```

Receipts contain no transcript or credentials. No indexes or background receipt scan
is needed for normal lookup by operation ID. Unknown outcomes report that ID to users.
A per-profile exclusive writer lock serializes mutations. Reads remain available.
Interrupted locks require explicit inspection/recovery and never imply safe retries.
Initial writes create version 1. Reject unsupported versions without overwriting.
Rollback disables memory and leaves this separate state intact. No backfill or dual write.

#### Invariants, adapter translation and failures

- ProjectMemory checks enablement and project/session selection before submission.
  A deliberately selected saved session is authorized input for the active project.
  Existing sessions have no project ownership field, so do not imply automatic ownership.
- The mem-base adapter maps project_id to account_id and fixes the profile connection.
  get/update/delete verify returned scope before access. This protects Yoke callers,
  while database credentials and dedicated collections define the backend trust boundary.
- The adapter alone encodes latest_exchange and previous_context for mem-base.
  Another provider can receive the same neutral ExtractionInput through its own encoding.
- Search validates matching scope, finite scores, positive limits and bounded records.
  Preserve optional provenance honestly when provider merges do not retain all sources.
- SHA-256 input_digest is an audit identifier, not an idempotency guarantee.
  Persist submitted before dispatch. Crash or uncertain response means unknown.
  Confirm only after a backend result; failed means known rejection without uncertain writes.
- Remote write and local receipt commit cannot share a transaction. If the receipt save
  fails after remote success, report durability/outcome uncertainty and do not retry.
- Check ExecutionContext before and after I/O. Configure database connect/statement and
  HTTP timeouts where supported. Synchronous third-party calls can exceed cooperative
  bounds. No hard-preemption guarantee or detached background write is introduced.
- Contracts require shared tests against a fake adapter and MemBaseAdapter. A replacement
  provider must pass scope, envelope, mutation-state, error, close and recall tests.
  Live provider tests establish structured extraction quality separately.

### 5. Human review gate

Recommend approving the explicit adapter option and signatures above. Proposed defaults
are synchronous operations, explicit factory injection and private JSON control state.
No additional product decision is needed to review this delta. Implementation and any
task revisions wait for approval of this LLD contract.


Implementation verification and the remaining live acceptance blocker are recorded in [memory verification](../../../docs/memory-verification.md).
