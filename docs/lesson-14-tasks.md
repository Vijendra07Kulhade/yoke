# Lesson 14: task state and session links

Status: backend-neutral adapter boundary implemented and verified offline. The learner
requested keeping adapters ready for Beads, Jira, or another tracker and deferring
concrete integrations. No tracker installation, database initialization, or external
issue mutation is part of the revised scope. No Beads CLI or Jira API compatibility
is claimed.

## Conversation versus task state

A conversation stores what the user and model said and which tools were used. A task
store tracks a durable item independently: its identity, current status, dependencies,
and notes. A transcript saying “done” does not reliably change the task status.
One task may span several conversations; one conversation may discuss several tasks.
Resuming a conversation must not replay past task mutations.

[`TaskStore`](../src/yoke/tasks/models.py) is a typed boundary with `list`, `get`, `create`, and
`update_status`. `Task` validates an ID, title, status (`open`, `in_progress`, `closed`),
notes, and dependency IDs. The fake checks dependencies exist before creation.
Dependencies are recorded relationships, not a scheduler or automatic status gate.
Notes are stored data, never authorization or instructions to the harness.

`MemoryTaskStore` is a fake held in one process. It is not a Beads database or a
persistent replacement. Future tracker adapters implement the same interface;
the runner and session store must not know CLI flags, raw backend JSON, or database
internals. The host exposes typed operations, never arbitrary Beads commands.
Task mutation is deliberately not registered as a model-callable tool.

```mermaid
flowchart LR
    U[Trusted user operation and approval] --> S[TaskService]
    S --> P[Source policy and task mutation policy]
    P --> I[Input inspection]
    I --> T[TaskStore typed boundary]
    T --> F[In-memory fake]
    T -. host-supplied adapter .-> B[Beads, Jira, or another tracker]
    T --> O[Output inspection]
    S --> A[Sanitized decision audit]
    S --> L[Session link: store identity and task ID]
    L --> J[Private session JSON]
```

## Policy, approval, and privacy

`TaskService` checks source read permission and a separate `TaskAccessPolicy`.
`allow_writes` defaults to false. Create, status update, and session linking also
require the explicit trusted `approved=True` argument for that operation. Both gates
must pass; approval alone does not override policy. The principal is still the
simulated lesson 12 tutorial identity, not enterprise authentication.

In a real host, approval must come from a trusted UI/control path after reviewing the
actual operation and parameters. A model response, task note, retrieved document, or
model-provided `approved` field must never set it. The demonstration approves only
its fixed synthetic operations; no real task has been created or updated here.

Input titles/notes and returned task data pass through the lesson 12 inspector.
Detected identifier/dependency changes are denied rather than silently relinking
another task. Audit records contain fixed operation, decision, reason, and policy
version, not titles, notes, task IDs, database paths, or backend exception text.
Missing policy or failed audit blocks a mutation before the store is called.
Auditing a permitted decision is not proof that the backend committed it.

Privacy failure scenario: task notes contain a synthetic key or an instruction to
send a confidential source to a gateway. Input/output inspection and source policy
still apply. Linking does not inject notes into model context, and a task's wording
cannot grant remote egress, workspace access, or mutation approval. Detector misses,
plaintext storage, backups, and bounded in-memory audit limitations from lesson 12
remain. No Jira integration or issue mutation is included.

## Session linking and migration

A `TaskLink` records store identity plus task ID, so equal IDs from different stores
are distinct. It stores no credentials, backend command, title, notes, or database
path. Linking verifies that the task exists in the selected store. Duplicate links
are idempotent metadata updates; a session supports at most 32 links. Saving the
returned linked `Session` is a separate explicit session-store operation.

Unlinked sessions continue to write V2. Linked sessions write V3, adding validated
`task_links`; V1/V2 remain readable. The current version reads V3. Older versions
cannot read V3 and will reject it rather than silently discard references. Appending
turns preserves links. CLI resume displays task IDs and preserves them without
accessing/updating the task store or replaying task actions. A link is not proof that
its store is available or its task still exists. Fake-store links become unresolved
when that fake instance is discarded.

## Synthetic exercise now available

Run the complete fake workflow without installing or initializing Beads:

```bash
.venv/bin/python -m examples.tasks_demo
```

The demo performs these typed operations in one process:

1. Create a synthetic task through `TaskService.create(..., approved=True)`.
2. Link a newly created session using `service.link(session, task.id, approved=True)`
   and save it through `JsonSessionStore`.
3. Read the task through `service.get(task.id)`.
4. Set `TaskStatus.IN_PROGRESS` using the approved `update_status` path.
5. Reload the session, resume with a scripted model, and verify the link remains while
   the task's status stays unchanged.
6. Print the synthetic task/result and sanitized audit. Temporary session files are
   removed on exit; the task store itself was always in memory.

## Adding a tracking backend

[`create_task_store`](../src/yoke/tasks/factory.py) selects an explicit adapter factory.
Only `memory` is built in. Host code can supply a replacement mapping; unknown or
unconfigured backends fail with `task_backend_unavailable`, without fallback,
installation, or initialization. Credentials and backend clients belong inside the
adapter, not generic session/model settings. The factory is a Python composition
hook, not a configuration field accepting arbitrary imports or executable commands.

This runnable example demonstrates swapping the implementation with a fake:

```python
from yoke.tasks.factory import create_task_store
from yoke.tasks import MemoryTaskStore

store = create_task_store(
    "custom_tracker",
    adapters={"custom_tracker": lambda: MemoryTaskStore()},
)
# Pass store into the existing TaskService with its guard and TaskAccessPolicy.
```

For a concrete implementation, replace that fake factory with one returning your
adapter. Implement `store_id`, `list`, `get`, `create`, and `update_status` according
to `TaskStore`, returning validated `Task` records. The service and runner do not
change. Existing tests inject fakes under different tracker names and verify the
same approval, status, and linking behavior; they do not exercise external services.

An adapter owns these details:

- Explicit mapping of provider fields and workflow states to `TaskStatus`; unsupported
  transitions must fail rather than silently choosing another state.
- A stable store identity. `task_store_identity(backend, scope)` hashes the backend
  name and a canonical, non-secret database or tenant/project scope. Persistent
  adapters reuse it across restarts. Include enough scope to distinguish accounts,
  endpoints, projects, or databases; never use a credential. Hashing is neither
  encryption nor verified identity. The in-memory fake remains intentionally ephemeral.
- Backend ID mapping into validated task IDs, dependency relationships, authentication,
  pagination/listing semantics, and bounded connection/call/output handling.
- Fixed safe error codes; never leak credentials, raw CLI stderr, or response bodies.
  Ambiguous writes must report `task_outcome_unknown` and must not retry automatically.
- Side-effect-free construction. Installation, database initialization, migrations,
  and remote task creation are separate explicitly authorized operations. Verify a
  real installed CLI or documented API before implementing that integration.

There are no placeholder Beads/Jira classes pretending to work. Add and validate a
concrete adapter when you choose a backend; the extension boundary is ready now.

## Failure and crash ambiguity

A task operation and saving a session are separate transactions. If a tracker commits a
status change and Yoke crashes before receiving the response or saving the session,
the caller cannot infer the outcome from missing transcript data. A creation retry
might produce a duplicate. A repeated status assignment may have backend side effects
or race with another actor even when the value looks idempotent.

Unexpected mutation errors return `task_outcome_unknown`; there is no automatic
retry or exactly-once claim. Read current task/list state and reconcile before any
new approved operation. Read failures use `task_store_failed`; unknown IDs use
`task_not_found`. Safe error messages do not copy backend diagnostics. A test store
commits a creation and then raises: one task exists, the caller gets an unknown
outcome, and the service makes no retry. Backend-provided explicit failures must
accurately describe whether they guarantee no mutation; each concrete adapter
must establish those guarantees against its actual backend.

Fake-store and session tests cover CRUD subset, status, dependencies, unknown tasks,
permission/approval denial, sensitive input, store failure, audit failure, commit-then-
error, store-qualified links, V3 validation, and CLI resume. External compatibility and
live backend validation are deferred by the learner. The revised adapter-ready scope
is complete; no concrete backend compatibility is claimed. Understanding check: why can't a missing
session response prove that a task update did not happen?
