# Yoke implementation plan

Status: implemented and locally verified, 2026-11-22.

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
