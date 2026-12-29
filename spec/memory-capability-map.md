> Historical memory proposal, retained during specification consolidation.
> This document is planning history and does not describe shipped behavior.
> Subsequent decisions select the optional yoke[mem-base] installation, the existing
> mem-base library, Docker-managed PostgreSQL with pgvector, external PostgreSQL
> support, and extraction only on explicit user request. Those choices supersede
> the SQLite-first, hosted Mem0 Platform and automatic-extraction directions below.
> The extraction input boundary and inferred-write approval behavior remain unresolved.
> Proposed SPEC-memory-* filenames below were never implemented.

# Capability Map: Yoke Memory — V1

Status: proposed module boundaries; product decisions confirmed in conversation.
Branch: `feature/memory`. Baseline: `995c219` (416 offline tests passing).

## Objective

Recall approved project facts in new sessions, with supporting evidence,
correction, and forgetting. Offer SQLite local storage and an optional Mem0
Platform backend through one provider-independent lifecycle. Preserve Yoke's
existing session persistence, knowledge retrieval, and explicit skill selection.

## Agreed product decisions

- Semantic memory means reusable facts and preferences. Schemas structure records;
  they are not a separate memory subsystem. Supporting episodes retain source
  references and distinguish attempted, verified, and user-confirmed outcomes.
  A completed assistant turn does not prove a successful solution.
- Memory is enabled explicitly and isolated to an explicitly selected project.
  Approved relevant facts are recalled automatically within that scope. Changeable
  claims require current evidence when correctness depends on their freshness.
- The lifecycle is propose, approve, recall, correct, and forget. A correction can
  guide the current request immediately; durable changes still require approval.
  Approved replacements supersede older facts without silently overwriting them.
- Explicit proposal requests are available first. Automatic proposals after
  completed turns are opt-in per project. Disclose additional model calls and
  processing destinations. Proposal failure cannot invalidate a completed turn.
- The harness owns approval and persistence. Model statements and retrieved text
  cannot authorize durable changes. Commands expose proposals, approvals, saved
  facts, sources, corrections, and forgetting.
- One authoritative backend is selected per project: SQLite or Mem0 Platform.
  Switching authority requires an explicit migration, not silent fallback.
  Future providers use the same contract; unsupported guarantees are explicit.
- SQLite requires no separate database service or downloaded executable. Create
  private local state on first explicit memory enablement; verify SQLite support
  in supported Python distributions. Keep the base installation free of added
  third-party runtime dependencies; Mem0 integration is optional.
- Even with an external authority, local control records are durable: proposals,
  approval and operation receipts, and suppression of forgotten source material.
  These records are separate from disposable cached external results.
- External storage receives approved content and necessary provenance metadata.
  External search queries are also egress. Unapproved proposals remain local by
  default; external extraction of conversation content needs a separate opt-in.
  All configured processing remains subject to guardrails and project boundaries.
- External writes distinguish submitted, confirmed, failed, and unknown outcomes.
  Provider extraction must not silently change the content approved by the user.
  Provider-derived facts must return through the proposal lifecycle.
- The external cache contains only approved records actually retrieved. Bound its
  size and lifetime; label cached/offline recall and its freshness limits. Do not
  recall expired or locally suppressed entries. It is not a complete offline copy.
- Backend outages do not prevent ordinary conversation. Do not silently switch
  authorities or claim remote writes succeeded. Corrections and forgetting
  immediately suppress affected local recall; remote completion remains pending
  or unconfirmed until confirmed. Cache clearing preserves durable control state.
- Forgetting removes the selected active memory and derived recall entries and
  suppresses recreation from the same source. Original conversation history is
  retained. Explain deletion scope, backend limitations, and separate backup
  handling; do not claim historical or backup erasure without evidence.

## Module boundaries

Dependencies below refer to new memory modules; existing core contracts,
guardrails, sessions, providers, and context code remain integration foundations.
Module specifications will define boundary contracts before implementation.

| Module ID | Responsibility | Depends on | Planned specification |
| --- | --- | --- | --- |
| memory-core | Validated records, project identity, provenance, lifecycle and approval service, backend contract, operation outcomes and suppression rules | — | `SPEC-memory-core.md` |
| memory-local | Private SQLite backend and durable local control repository, atomic lifecycle changes, schema validation and explicit migrations | memory-core | `SPEC-memory-local.md` |
| memory-recall | Bounded relevant recall into ContextBuilder, authority labels, freshness handling, user inspection and lifecycle commands | memory-core, memory-local | `SPEC-memory-recall.md` |
| memory-proposals | Explicit extraction requests and optional post-turn proposals, evidence classification, processing disclosure and failure isolation | memory-core, memory-local | `SPEC-memory-proposals.md` |
| memory-mem0 | Optional Mem0 Platform adapter, explicit configuration, project mapping, approved-content writes, safe remote outcomes and shared contract verification | memory-core | `SPEC-memory-mem0.md` |
| memory-cache | Bounded external-result cache, expiry, offline recall, invalidation and suppression integration; cache clearing preserves local control state | memory-core, memory-local | `SPEC-memory-cache.md` |

Build order: memory-core → memory-local → memory-recall → memory-proposals →
memory-mem0 → memory-cache. This is capability order, not an implementation plan.
The cache wraps any external backend through the contract, without depending on
Mem0-specific behavior. The memory service owns decisions; adapters own storage
and provider translation. Neither memory nor cached text grants tool permissions.

## End-to-end acceptance scenario

In session A, approve a project fact with a source. In a fresh session B, recall
it with provenance. Another project cannot retrieve it. Correct the fact and
approve the replacement; subsequent recall uses the replacement. Forget it;
subsequent sessions neither recall it nor repropose it from the same source.

Exercise this lifecycle against local storage and an external adapter test double.
Also verify outages, pending/unknown mutations, stale/expired cached results,
local suppression before remote confirmation, and cache clearing. Offline tests
do not establish live Mem0 compatibility; record live verification separately.

## Deferred

- Automatic procedural promotion, skill rewriting, or system-prompt rewriting.
- Long-session summarization and context compaction.
- Global or automatically shared cross-project memory.
- Bidirectional synchronization, multi-device conflict resolution, full external
  replication, and transparent backend migration.
- Dolt bundling or a Dolt adapter; reconsider for explicit memory branching,
  diffing, or merging requirements.
- Self-hosted Mem0 integration and additional concrete cloud providers.

## Remaining specification work

After boundary review, specify each module in dependency order, including exact
commands, records, backend guarantees, resource limits, error and recovery
semantics, tests, and migration/deletion behavior. No implementation is authorized
by this map alone; proceed through the agreed spec review workflow.
