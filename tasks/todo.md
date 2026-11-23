# Yoke implementation progress

## Package organization — 2026-11-23

- [x] Capture 333-test baseline; map imports and responsibility groups.
- [x] Move implementation to src/yoke with explicit setuptools discovery/build config.
- [x] Group execution, context, security, storage, observability, providers and MCP.
- [x] Split task models/protocol, memory adapter, policy, service and factory.
- [x] Retain established public imports with explicit compatibility re-exports.
- [x] Mirror responsibility groups in tests and extract shared gateway fixtures.
- [x] Update examples, optional server path, CI targets, guides and import migration.
- [x] Add package map and ADR 0004; verify behavior, distribution and isolated entry points.

Verified: 338 tests pass, including all 333 baseline cases plus five architecture
checks. Ruff lint/format pass across 128 Python files; mypy passes across 59 source
modules. Compilation, editable install, wheel build/content checks, isolated wheel
CLI/type identity without site packages, installed CLI and actual bundled MCP server
outside the checkout, and documentation links pass. No new runtime dependency or
session-format change. Hosted CI and live inference were not performed.

## Lesson 14 — pluggable task tracking

The learner revised scope to an adapter-ready boundary; concrete integrations are
explicitly deferred. The former Beads setup approval request is superseded.

- [x] Add typed TaskStore interface, task/status records, and in-memory fake.
- [x] Add source permission, task write policy, explicit approval, inspection, and audits.
- [x] Add store-qualified session links, V3 persistence, and resume preservation.
- [x] Verify unknown tasks, denied writes, sensitive input, audit/store failures, and
  commit-then-error ambiguity without automatic retry.
- [x] Add explicit host factory selection for built-in or custom adapters, safe backend
  errors without fallback, and stable store-identity construction.
- [x] Verify injected fakes under alternative backend names use unchanged service,
  permissions, operations, and session links.
- [x] Document adapter responsibilities and the synthetic create/read/update/link/resume demo.

No tracker was installed or initialized, and no external issue was created/updated.
Beads, Jira, and other concrete adapters remain future integrations, not pending
mandatory work for this revised scope.

## Lesson 13 — local MCP server

- [x] Inspect existing registry, policy, and guardrail integration; verify no MCP adapter exists.
- [x] Add optional official MCP SDK 2.3.0 extra and CI installation for full checks.
- [x] Add trusted single-server configuration and bundled static read-only stdio server.
- [x] Discover and validate the supported contract; register a trusted namespaced tool.
- [x] Invoke through registry/source/tool permissions and argument/result inspection.
- [x] Add connection/call timeouts, safe error codes, sanitized trace/audit behavior.
- [x] Test unknown tools, denials, unavailable server, malformed responses, and timeouts.
- [x] Exercise real SDK stdio and CLI with a scripted model; document ownership and limits.

Verification on 2026-11-22: **312 tests pass**, including 12 new lesson tests. Ruff
lint/format (90 files), mypy (39 modules), compilation, and base CLI without site
packages pass. Success/denial demos used the real bundled server with a scripted
model and readable metadata traces. Existing tests remain enabled. SDK installation
and the only server launched are documented; no third-party server or live remote
model service was used. Hosted CI and enterprise integration remain unperformed.
Stop at lesson 13 for learner validation.

## Lesson 12 — guardrails and privacy

Implemented and verified offline, 2026-11-22; learner understanding check passed.
The reread lesson 12 prompt calls for a small policy/inspection layer and documentation
of retention gaps. This supersedes the earlier proposed retention CLI scope.

- [x] Add principal/resource/decision/evaluator/inspector/audit interfaces.
- [x] Add local simulated identity, trusted labels, explicit remote grants, tool/read
  permissions, and approval-required write denials.
- [x] Enforce source, assembled context, tool, result, input/history, and output checks.
- [x] Add synthetic key/email/configured-ID inspection with allow/redact/deny actions.
- [x] Preserve sanitized tool outcomes and input in newly saved conversations.
- [x] Add fail-closed missing/evaluator/inspector/audit behavior and fixed reasons.
- [x] Add seven fake-provider scenarios, synthetic injection fixtures, and lesson guide.
- [x] Document private plaintext stores, audit lifetime, retention/deletion, backups,
  detector limits, identity/classification gaps, and Python API composition.

Verification: **300 offline tests pass**, including 14 new lesson tests. Ruff lint,
format, mypy (37 modules), compilation, and changed documentation links pass.
Existing fake/remote CLI tests now supply an explicit synthetic-data policy grant;
no passing tests were removed or disabled. No runtime dependency was added.
All seven fake scenarios pass without network access. Live service integration,
enterprise enforcement, and learner validation remain pending. Stop at lesson 12.

## Updated lesson 11 requirements

- [x] Add the credential-provider interface, environment implementation, and fake.
- [x] Support validated extra headers and explicit secret/header redaction.
- [x] Distinguish unauthorized (401) and forbidden (403) responses.
- [x] Test credential rotation/expiry and injection failures without real services.
- [x] Update concepts, compatibility checklist, and exercises; request the actual
  gateway contract without requesting secrets, then wait for learner validation.

Implementation complete; revised lesson understanding check and real-service
validation remain pending. See [the revised guide](../docs/lesson-11-gateway.md).

Verified on 2026-11-22: 286 offline tests pass; Ruff lint and formatting (83 files),
mypy (36 application modules), compilation, and changed documentation links pass.
All seven fake scenarios were executed and their saved trace endings inspected:
success used two HTTP attempts; known expiry used zero; other failures used one.
Header diagnostics contained neither the synthetic token nor tenant value.
No real gateway was contacted, and no organization-specific compatibility is claimed.

## Lesson 11 — gateway adapter

- [x] Validate explicit HTTPS gateway destinations and environment credentials.
- [x] Add the gateway adapter and normalize the Chat Completions subset.
- [x] Register only the new provider; verify contracts, tools, CLI, usage, and events.
- [x] Add an offline demo and document real integration exercises and limitations.

The learner requested an existing-implementation check: only Ollama and the scripted
fake were present, so no lesson 11 implementation was reverted or duplicated.

## Previously completed reliability work

- [x] Rename package/distribution/commands; preserve legacy state/settings.
  - Verify: branding tests, full offline suite, `python -m yoke --help`.
- [x] Establish quality gates (tool pins, lint, formatting, typing, provider contracts).
  - Verify: gates run locally; no runtime dependencies or weakened checks.
- [x] Implement execution-core contracts, errors, completion policy, runner, CLI integration.
  - Verify: finish-reason matrix, unchanged policy/batch guards, persistence, turn events.
- [x] Implement resilient trace inspection and CLI partial-result reporting.
  - Verify: unrelated corrupt traces cannot block healthy session inspection.
- [x] Implement ranged reads and aggregate tool-feedback projection.
  - Verify: default-budget 13 KB file run completes; every tool batch remains valid.
- [x] Implement bounded HTTP responses and cooperative turn deadlines.
  - Verify: byte boundaries, shared deadline, late calls, cancellation, configuration.
- [x] Implement version-2 persisted agent conversations and explicit tool mode.
  - Verify: V1 migration, tool replay without execution, failed/partial saves, privacy.
- [x] Complete quality-gates live evaluation fixture/reporting and CI configuration.
  - Verify: offline evaluation mechanics and supported CI setup; live runs opt-in.
- [x] Reconcile README, architecture, migrations, evaluations, ADRs, and spec status.
  - Verify: local links, help/default consistency, preserved lessons, full final gates.

## Evidence

- Baseline: 211 offline tests passed before implementation.

- Rename verified: 213 tests passed; `python -m yoke --help` succeeds.

## Final verification — 2026-11-22

- Local environment: macOS, Python 3.12.16. Full suite: **252 tests passed**.
- Ruff check and format check passed across 75 Python files; mypy passed across all
  33 application modules. Compilation and `python -m yoke --help` passed.
- Package metadata names the distribution `yoke`, exposes the `yoke` console entry
  point, and declares no runtime dependencies. Installed console-script packaging
  was not exercised; the module entry point was verified.
- The five scripted evaluation cases passed using real workspace and compute tools,
  with a private metadata-only report under `.yoke/evaluations-scripted/`.
- Temporary-copy mutations were detected: removing truncation classification,
  inverting the advertised-tool gate, and overwriting a length finish reason in
  the Ollama adapter. Shared source files were not mutated for those checks.
- All 21 Markdown documents had valid local links outside fenced examples.
- Added a final regression for mid-turn trace-write failure: interactive execution
  now stops before another model call instead of silently continuing without tracing.
- V1 migration, full tool-turn replay without historical execution, unknown-tool
  recovery, byte bounds, late responses, incomplete trace inspection, and uncertain
  post-replacement durability are covered by offline tests.
- GitHub Actions is configured with pinned official action refs for Linux/Python
  3.11 and 3.12 plus macOS/Python 3.12. Hosted CI, branch protection, and live Ollama
  evaluation were not performed. No Git metadata exists here, so no commits were made.
- Existing `.vk_harness` session/event files were not moved or rewritten by this work.

## Lesson 11 verification — 2026-11-22

- Existing-implementation check found no gateway adapter; earlier reliability work
  was preserved. Gateway-specific files were added, with factory registration and
  four fixed event codes as the only runtime changes to shared modules.
- Full offline suite: **274 tests passed** on macOS/Python 3.12.16. Ruff check and
  formatting passed across 81 Python files; mypy passed across 35 application modules;
  compilation and lesson documentation link checks passed.
- Actual offline demo runs passed for success, unauthorized, rate-limit, malformed,
  and timeout scenarios. Success used two model calls and one real compute-tool call;
  failures used one HTTP attempt, no tool execution, and no retry. Traces are private
  local files under `.yoke/lesson11-demo/events/`; all were inspected successfully.
- Temporary-copy mutations of the destination allowlist gate and length-finish
  preservation were detected by gateway tests. Shared source was not mutated.
- No real gateway or Ollama inference call was performed. The service outcomes are
  simulated by injected Python transports. Organization-specific API compatibility,
  learner manual validation, and enterprise identity/network controls remain pending.
- Stop at lesson 11 for learner feedback; no later lesson was started.

- Lesson 11 learner understanding check passed: gateway authentication does not
  expand `read_file` access beyond workspace policy. Real-gateway integration
  validation remains pending; no later lesson has started.

## Editable installation repair — 2026-11-22

- Reproduced `PermissionError` while resolving `yoke/tools`: the package directory
  existed, but its owner lacked the directory search bit (mode 0667). Restored only
  owner search permission with `chmod u+x yoke`; child directories were already
  accessible. No package source or discovery configuration needed changing.
- Editable installation completed successfully in the existing `.venv`. From a
  separate temporary project, verified the installed `yoke --help` console command,
  tool-module discovery, and a workspace-scoped read of that project's README.
- All 274 offline tests passed after the repair. Added editable installation and
  an installed-command/subpackage smoke check outside the checkout to CI, and
  documented installation for use in other projects. Hosted CI remains unperformed.
- This supersedes the earlier note that installed console-script packaging had not
  been exercised. No model inference was needed for the installation checks.

## Context budget repair after repeated tools — 2026-11-22

- Reproduced a failure after listing and two successful reads: feedback from the
  latest batch could fill the 12,000-character budget, and later assistant/call
  overhead was counted on top of those fixed earlier projections.
- Rebalanced all feedback produced by the current run from its original tool
  outcomes before each later batch. Preserve call/result order and IDs, user and
  assistant content/reasoning, original outcomes, and supplied earlier input without
  owned originals. No handler is repeated to compact its feedback.
- Regressions cover separate and combined read batches followed by another tool,
  preexisting feedback, genuinely oversized mandatory arguments, and V2 persistence
  of complete original results alongside truncated model-facing feedback.
- All 278 offline tests passed, plus Ruff lint/format, mypy, and compilation. A
  temporary-copy mutation disabling prior-feedback budgeting was detected. No live
  inference was needed. README, architecture, and the tool-context spec now describe
  rebalancing and the `--context-budget-chars` override.
- Editable installations use the updated source after restarting Yoke. Existing
  running processes must restart to load it; no reinstallation is necessary.

- Learner reported verification after the recommended restart with
  `--max-iterations 12 --context-budget-chars 32000`. Provider and exact task were
  not specified, so real-gateway integration validation remains unconfirmed.

Lesson 13 packaging check: editable installation completed successfully; optional
MCP dependency metadata and real isolated-server invocation from a separate temporary
working directory were verified. No real model request was made.


### Lesson 14 revised scope — backend-neutral adapter readiness

The learner requested keeping the adapter ready for Beads, Jira, or another tracker,
deferring concrete integrations. This supersedes the earlier Beads installation/
initialization approval request. No installation, database initialization, external
API call, or issue mutation was performed.

Added create_task_store with explicit host factory injection and a built-in memory
fake. Unconfigured backends fail safely without fallback. Added stable backend/scope
store identity construction and made backend-unavailable errors neutral. TaskService,
policy/approval, and session links remain backend-independent; the demo now selects
its fake through the factory. Tests inject fakes under alternative backend names;
no actual Beads/Jira implementation or compatibility is implied. The lesson guide
documents status mapping, store scope, credentials, timeouts, safe errors, and verified
interface requirements for future implementations. Revised scope is complete.

Verification: all 333 tests pass, including five factory/identity cases. Ruff lint/
format (95 files), mypy (41 modules), compilation, changed documentation links, and
the fake task workflow pass. No existing test was disabled.
