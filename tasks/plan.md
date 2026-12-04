# Yoke implementation plan

Status: lessons 1–19 implemented and locally verified; final learner validation pending (2026-11-29).

## Lesson 19 and final end-to-end documentation

Sources: `.codex/prompts/lesson_19.md`, `.codex/prompts/final_lesson.md`; learner
requested Docker implementation followed by a final account of the full build.
Teach images/containers, reproducibility, input binds/state volumes, container
localhost, OS-specific host Ollama access, secret exclusion and isolation limits.
Learner correctly identified the mounted state volume as the recovery location
after container replacement. Use host networking where supported instead of weakening
the existing loopback-only Ollama policy; do not change daemon settings automatically.

Add a digest-pinned multi-stage Dockerfile, allowlisted build context, installed wheel,
non-root runtime and private persistent paths. Supply side-effect-free fake health
checks and a fake-provider/session smoke that reads actual mounted input, checks
EROFS without writing bytes, and reloads a dedicated session. Build/run the actual
image locally with no runtime networking, dropped capabilities, read-only root/input
and persistent state. Verify a new container increments the existing completed turn.

Compose a final fake-external-service exercise through existing task, knowledge,
workspace/MCP, routing, event, session and backup interfaces. Preserve source hashes,
show citations/denials and whether data left the machine, and verify restored session/
task references without claiming tracker recovery. Keep synthetic fixtures outside
private `.yoke` ancestors so model file policy remains intact; add a regression for
the default CLI location. Beads/Jira stay deferred rather than inventing an integration.

Write lesson 19 guidance and a consolidated repository guide covering lessons 0–19,
actual module/dependency/state ownership, a request trace, real versus fake components,
commands, evidence and limitations. Use official Docker sources for platform guidance.
Do not deploy a centralized service or claim live host-model verification without
configuration. Preserve earlier lesson work and stop for learner validation.

Final verification: 416 tests pass, plus lint/format, mypy, compilation, CLI help,
documentation links and scripted evaluation. The actual Docker build, non-root/read-only
offline checks and replacement-container persistence passed. Local/fake-gateway final
workflows completed and remote denial produced zero provider calls. End-to-end build
documentation is written; real Ollama/enterprise/tracker validation remains explicit
future configured work rather than an implementation claim.

## Lesson 18 — explicit local and enterprise model routing

Source: `.codex/prompts/lesson_18.md`. Inspect existing Ollama loopback/tool probing,
gateway origin/auth/tool gates, processing policy, context assembly and trace schema.
Teach routing versus user intent/permission/capability, silent-fallback exposure,
model/context/tool/latency/reliability differences, and trusted production classification
and entitlements. Model self-classification and filenames confer no processing grant.

Implement immutable `ModelRoute` declarations and `ModelRouter` behind ModelProvider,
with fixed local/enterprise selection, local default, current deterministic egress
policy, pre-dispatch tool/context checks, one lazily constructed adapter, no fallback
or retry, and sanitized selection/denial/failure events. Reuse guarded input/output,
the provider factory and one canonical normalized-context measure. Add trusted bounded
JSON configuration and CLI selection while preserving legacy provider settings and
saved session provider/model bindings. Keep credentials/grants separate from routes.

Verify local selection, permitted/denied enterprise, restricted labels, outages without
fallback, missing tools/context capacity, policy revocation, event/audit safety and
configuration/resume behavior. Demonstrate the same synthetic tool task via a local
fake and real gateway adapter with injected fake transport, then deny remote processing
with zero adapter calls and inspect persisted events. No live model, production
classifier/identity/entitlement service, cost/latency optimizer, automatic retry/fallback,
new dependency or session-format change is introduced. Stop before lesson 19 for validation.

Verified 2026-11-29: 409 offline tests pass, plus lint/format, mypy, compilation,
CLI help, documentation links, scripted evaluation, offline routing demo and actual
CLI inspection of the three saved traces. Learner understanding/exercise validation
remains pending; no production inference or entitlements were verified.

## Lesson 17 — explicit local backup and recovery

Source: `.codex/prompts/lesson_17.md`. Teach backup/checkpoint/version-control
distinctions, RPO/RTO, paused-writer consistency, path-based secret exclusions,
task-reference versus external-system recovery, and why archive success does not
prove restoration. Learner correctly distinguished a restored reference from recovery
of the external tracker database. Stop for exercise validation before lesson 18.

Inspect existing environment/configuration, session V1/V2/V3 state, task references,
JSONL events versus in-memory audit, workspace skills/code, and credential boundaries.
Implement trusted maintenance CLI commands with explicit root/includes and additional
secret exclusions. Reuse descriptor walking with a dedicated backup scope, not a
model-facing read permission expansion. Exclude known credentials and operational/
external stores, require operator quiescence, bound reads and inventories, detect
changes, and record timestamps/checksums/selection/skips/scope in a versioned manifest.

Validate strict stored-ZIP membership, schemas, paths, links, sizes, CRCs and hashes
before creating a restore destination. Refuse existing archive/destination paths and
archive output within the source root. Restore exclusively into a new private tree,
without executing contents or restoring source permissions. Report partial-restore
failure; never silently merge. No encryption, scheduling, retention, cloud upload,
credential restoration or consistent external Beads capture is implemented.

Exercise a synthetic completed session/task link, trace, skill, policy/code and absent
sample credential; verify restored bytes and usability and continue a scripted session.
Run scoped security/failure tests and repository-wide quality gates. Preserve lesson
15/16 working-tree changes and existing session/event formats.

Verified 2026-11-26: 390 offline tests pass, plus lint/format, mypy, compilation,
CLI help, local documentation links, scripted evaluation and the usable-state recovery
drill. The understanding check passed; learner exercise validation remains pending.

## Lesson 16 — controlled existing-text workspace edits

Source: `.codex/prompts/lesson_16.md`. The learner specifically requested teaching
alongside implementation. Explain proposal/application separation, unified diffs,
trusted CLI approval versus model text, stale-preview preconditions, descriptor
boundary checks, atomic replacement, and local/platform limitations in conversation
and in the lesson guide. Add a disposable rejection/approval/event exercise and an
understanding check; stop for validation before lesson 17.

Use `WorkspaceEdits` separately from model tool dispatch. Reuse read policy and bounded
descriptor access, inspect source/replacement/path, bind proposals to bytes and file/
parent identity, and reject traversal, symlinks, private paths, hard links and nontext.
Keep writes disabled by default. The `edit` CLI reads an explicit workspace draft,
shows the exact proposal, and requires both --allow-writes and the answer apply.
Revalidate before staged same-directory replacement; sync and report uncertain
post-replacement outcomes without retry. Record content-free events for each lifecycle
stage using the existing event store. Keep old traces readable and sessions unchanged.

No shell, arbitrary execution, model-callable write tool, Git push, PR, deployment,
new-file feature or new dependency is part of this lesson. Preserve the existing
lesson 15 working-tree changes. Verify with temporary workspaces, real CLI subprocess
demonstration, full offline tests, quality gates, and documentation checks.

Verified 2026-11-26: 372 offline tests pass, along with lint/format, mypy, compilation,
CLI help, local documentation links, scripted evaluation and the real CLI demo.
Learner answered the stale-preview check correctly; exercise validation remains pending.

## Lesson 15 — read-only Markdown knowledge retrieval

Source: `.codex/prompts/lesson_15.md`. Implemented with a typed `KnowledgeStore`
boundary and one explicitly selected local Markdown vault. Reuse guarded workspace
I/O for source authorization, descriptor-relative access, bounded reads, and inspection.
Rank name/content keyword matches, select one bounded chunk per note, and retain
relative paths, source lines, and scores. Freeze retrieval once per turn and inject
excerpts as untrusted evidence within the existing overall context budget.

CLI `--vault-root` opts in for ask/agent/start/resume independently of workspace tools.
Do not persist a vault selection or injected evidence as separate session fields.
Provide three synthetic notes, an offline cited-answer demo, and a guide teaching
task/session/knowledge distinctions, RAG, keyword versus vector search, chunking,
provenance, privacy, and relevance/citation validation limits. Keep embeddings,
database/cloud integrations, vault writes, and unconfigured scanning out of scope.
Stop after this lesson for learner validation; lesson 16 is not authorized here.

Verified 2026-11-26: all 352 tests pass (338 baseline plus 14 new cases), along with
lint/format, mypy, compilation, CLI help, local documentation links, scripted
evaluation, and the offline knowledge demo. Live relevance/citation validation is pending.

## Package organization — 2026-11-23

Status: implemented and verified. The learner requested a standard, understandable
directory structure before further feature work. Use src/yoke for installation and
responsibility-based packages; mirror them in tests and keep demos/docs/specs separate.
Preserve CLI commands, session formats and established shared-type/entry-point imports.
Document migration of private module paths. Split task records from policy, adapter,
service and factory, allowing storage to import shared core references without loading task execution code.

Baseline: 333 tests passed. Implemented source moves, canonical imports, explicit
compatibility re-exports, src packaging, grouped suites and shared test support.
Updated CI/check targets, README, current lesson links, architecture map, migration
table and ADR 0004. Five added architectural tests enforce the intended seams.
All 338 tests pass, plus lint/format, mypy, compilation, wheel/editable packaging,
non-checkout CLI/MCP, and local documentation links. No live model service was used.
No Git metadata exists in this workspace, so no commits or branch operations were made.

## Lesson 14 — pluggable task tracking

Status: revised adapter-ready scope complete and verified offline.
The learner requested a backend-neutral boundary ready for Beads, Jira, or another
tracking system, with concrete integrations deferred. This replaces the earlier
setup approval request; do not install Beads or initialize a database.

TaskStore defines typed task operations independent of backend clients. TaskService
retains source permission, mutation policy, explicit approvals, inspection, and
sanitized audit. create_task_store selects a built-in memory fake or an explicitly
supplied host factory; unknown/unconfigured backends fail with no fallback.
task_store_identity provides stable backend/scope-qualified identifiers for future
persistent adapters. V3 session links and resume require no backend-specific fields.

Future integrations must normalize fields/statuses, implement bounded operations and
safe error handling, and verify their actual installed CLI/API. No Beads/Jira client,
backend-specific commands, credentials, database initialization, or issue mutations
were added. The fake demonstration and contract tests verify the current boundary;
external compatibility remains deferred and is not claimed.

## Lesson 13 — local MCP server

Status: implemented and verified offline; learner understanding check passed.
Source: `.codex/prompts/lesson_13.md`. The learner accepted lesson 12's permission
versus detection explanation and explicitly requested this lesson.

Inspect and reuse ToolRegistry, ToolPolicy, guardrails, model/runner, and events.
Use the maintained official MCP Python SDK as an optional pinned extra. Support one
explicitly configured bundled stdio server, static read-only lookup_project_info,
strict discovery validation, trusted namespaced metadata, and registry invocation.
No arbitrary third-party server or remote transport is selected or started.

Completed test-first slices: discovery/normalization and safe errors; real SDK stdio
with separate connection/call deadlines; CLI registration and policy/agent integration;
scripted-model demonstration, docs, packaging, and CI installation. Keep all current
source, tool, result, egress, output, and persistence checks. SDK session lifetime is
one operation, with cleanup on success/error/timeout. Stop for lesson 13 validation.

## Lesson 12 — guardrails and privacy

Status: implemented and verified offline; learner understanding check passed.
Source: `.codex/prompts/lesson_12.md`. The current prompt supersedes the earlier
proposal to add a retention CLI: retention/deletion limits are documented, and no
background or manual cleanup feature was added. No enterprise identity is simulated
as verified authentication.

Delivered a small provider-neutral policy/inspection module with explicit principal,
resource, decision, evaluator, inspector, and audit contracts. Integrated it with CLI
source loading, provider calls/output, tool dispatch/results, and new conversation
persistence. Whole-run labels are operator supplied; local processing is permitted,
remote labels require explicit grants, and restricted remote data is always denied.

Completed synthetic tests and fake-provider exercises in thin slices. Audit records
are bounded in memory and optionally printed without content; infrastructure identity,
centralized policy/audit, authoritative classification, retention automation,
encryption, and process/network isolation remain documented gaps. Stop at lesson 12.

### Updated lesson 11 prerequisites

The learner requested rereading the revised lesson 11 prompt. Its new explicit
requirements add a credential-provider protocol, environment and fake implementations,
configurable headers, distinct unauthorized/forbidden outcomes, and explicit header
redaction tests. Complete that delta on the existing adapter first. The draft egress
test created before this steering was removed; no previously passing test was removed
or disabled. Lesson 12's test cases remain specified by the plan above.

Request the actual gateway's documented protocol for real integration; continue to
label the existing Chat Completions format as a sample. Add the missing tutorial
concepts, compatibility checklist, fake-service exercises, and validation status,
then stop as the revised lesson 11 prompt requests.

Updated lesson 11 implementation is complete and verified offline. Credential
acquisition is injected into the existing adapter; runner and workspace enforcement
remain shared. The revised guide documents the sample contract and asks for the
organization's non-sensitive protocol documentation. The learner subsequently authorized lesson 12 implementation; see its status above.

## Lesson 11 — enterprise gateway adapter

Status: implemented and verified offline, 2026-11-22; learner/real-gateway validation pending.
Source: `.codex/prompts/lesson_11.md`.
The prior reliability specifications are complete; a source/factory inspection
confirmed that the gateway adapter is not implemented. Reuse the existing runner,
transport, policy, storage, usage, and event interfaces rather than rebuilding them.

Implement an explicitly selected `gateway` provider for the non-streaming,
OpenAI-compatible Chat Completions subset. API-base prefix, approved HTTPS origins,
bearer credential, and tool capability come from explicit configuration. Keep gateway
secrets/configuration in the adapter, not generic model settings or saved transcripts.
The response boundary normalizes text, calls/IDs, finish reason, and reported usage.

Verify with injected fake transports and existing provider contracts, then integrate
with the real runner/CLI and metadata events. Provide an entirely offline demo and
manual real-gateway exercises, without making a real remote inference request.
Update the README and append the lesson's concepts, trust boundaries, validation
status, and limitations to learning notes. Stop after this lesson for learner feedback.

Source: [capability map](../spec/capability-map.md). Implementation authorized by
the request to rename the project to Yoke and implement the specifications in order.

## Approach

Rename the distribution, package, imports, examples, and operational documentation
first. Keep existing persisted data and legacy environment settings usable without
moving or rewriting them. The enclosing checkout directory remains the workspace
provided by the user. No Git metadata is present; do not invent commits.

Deliver each capability through behavioral tests and a passing full offline suite.
Establish reproducible developer checks, implement execution-core, trace-inspection,
tool-context, execution-limits, and agent-sessions, then reconcile documentation.
Quality gates and documentation evolve alongside the capabilities they verify.

## Architecture and risks

- Shared contracts must not import execution implementations.
- One runner owns completion classification and tool dispatch. Persistence and CLI
  rendering remain outside it. Preserve compatibility imports within `yoke`.
- Each turn receives independent limits. Deadlines remain cooperative.
- Session V2 is a forward write migration; old V1 data remains readable.
- Existing `.vk_harness` data and `VK_HARNESS_*` settings are compatibility inputs;
  new installations use `.yoke` and `YOKE_*` settings, with new settings taking precedence.
- Numerical defaults and explicit exclusions follow the approved implementation request
  and the proposed defaults recorded in the capability map.

## Verification

Run focused `unittest` tests before and after each behavioral change, then the full
suite. Run compilation, CLI help, Ruff, and mypy when configured. Offline tests make
no model/network calls. Opt-in live evaluations must be reported as unperformed
unless actually run. Detailed progress and evidence live in [todo.md](todo.md).
