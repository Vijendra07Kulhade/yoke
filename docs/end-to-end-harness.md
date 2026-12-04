# Yoke: the end-to-end build and operating guide

Yoke is a synchronous, provider-independent Python agent harness built incrementally
through lessons 1–19. It coordinates bounded model calls, permitted tools, selected
knowledge, completed conversation history, task references, processing policy and
local evidence. It runs as a host CLI or a non-root Docker container. The base runtime
uses the Python standard library; the bundled MCP transport requires the optional SDK.

This guide records the implemented system, its development progression, a complete
synthetic integration exercise, and the limits of the available evidence. It does
not claim that an enterprise service or a real Beads integration was deployed.

## Start here

| Goal | Entry point |
| --- | --- |
| Install and run on the host | [README quick start](../README.md#quick-start) |
| Understand package boundaries | [Architecture](architecture.md) |
| Build/run the image and verify persistence | [Lesson 19](lesson-19-docker.md) |
| Run the final combined offline exercise | `python -m examples.final_evaluation` |
| Inspect build history and teaching details | [Learning notes](learning-notes.md) |
| Check decisions and migrations | [ADRs](decisions/0001-completion-and-runner.md), [migrations](migrations.md) |
| Review implementation/verification progress | [Progress](../tasks/todo.md) |

From the checkout, prepare the developer environment before running the examples:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt -e '.[mcp]'
python -m yoke --help
python -m examples.final_evaluation
```

Use `.venv/bin/python` explicitly if that environment is not activated. The console
entry point `yoke` and `python -m yoke` invoke the same application. Examples run from
the checkout; they are not installed as a separate production service.

## How the harness was built

The original checkout/package name was `vk_harness`; the application is now `yoke`.
The standard `src/yoke` layout and responsibility-based tests were introduced after
the early lessons. Compatibility entry points and legacy state/environment fallbacks
were retained. The numbered lessons explain feature order; they are not a claim
that every early implementation file or public name remained unchanged.

| Stage | What was added | Design lesson |
| --- | --- | --- |
| 0–1 | Project setup, one local Ollama request and usage accounting | A model produces a response; a harness owns execution around it |
| 2 | Typed provider request/response interface and Ollama adapter | Keep wire JSON out of the execution loop |
| 3 | Conversations and private completed-turn sessions | Models do not remember API calls; replay is assembled explicitly |
| 4 | Tool definitions, schemas, registry and validated outcomes | A model describes a tool call; trusted Python decides whether to execute it |
| 5 | Bounded model/tool loop | Completion, tool feedback and stopping conditions need explicit ownership |
| 6 | Workspace-scoped reads/listing and policy | Prompts cannot grant filesystem permission |
| 7 | Bounded active context and whole-turn history selection | Saved history and active context serve different purposes |
| 8 | Explicit project guidance and skills | Guidance helps behavior; it cannot register tools or grant privileges |
| 9 | Sanitized traces, limits and failure handling | Invocation/model/tool success are different events |
| 10 | Scripted integration/evaluation | Prove mechanics separately from live model quality |
| 11 | Explicit gateway adapter, credentials and protocol failures | Authentication, processing authorization and tool permission are separate |
| 12 | Local policy, tutorial identity/labels, inspection and audits | Detection is not classification or permission |
| 13 | Optional bundled read-only MCP server/client adapter | Discovery, invocation and permission remain separate |
| 14 | TaskStore contract, fake, host factory and session links | Durable task state belongs to a tracker, not a transcript |
| 15 | Explicit Markdown/Obsidian retrieval | Bounded untrusted excerpts need provenance, not whole-vault injection |
| 16 | Existing-text edit proposals, diffs and trusted CLI approval | A proposal is not an applied change; approval can become stale |
| 17 | Scoped local backup, validation and new-directory restore | A valid archive is not proof of useful recovery |
| 18 | Explicit local/enterprise routing and capability checks | An outage does not authorize remote fallback |
| 19 | Docker image, non-root runtime, offline smoke and mounted state | Packaging and persistence are different from deployment readiness |

Lesson 14's scope was explicitly revised to an adapter-ready boundary, deferring
concrete Beads/Jira implementations. Later work also strengthened completion
classification, ranged reads, aggregate tool-feedback budgeting, HTTP/elapsed bounds,
session formats, quality gates, package organization and documentation. Details and
historical validation limits remain in the learning notes; they are not erased by
this consolidated guide. Old lesson commands in the historical README use the former
package name; use current commands from the main README.

## Module ownership and dependencies

| Package | Main responsibilities and interfaces |
| --- | --- |
| `app` | CLI argument handling, trusted configuration, route selection and rendering; separate edit/backup/container-smoke commands |
| `core` | Validated messages, requests/responses, tools, completion records, task references and safe errors |
| `runtime` | `TurnRunner`, `Conversation`, replay validation, cooperative budgets and completion classification |
| `providers` | Provider factory, `ModelRouter`/`ModelRoute`, Ollama/gateway wire adapters, HTTP transport and fakes |
| `context` | `ContextBuilder`, project instructions, skills and model-facing feedback projection |
| `knowledge` | `KnowledgeStore`, source records and bounded local Markdown keyword search |
| `tools` | Registry/argument validation, workspace reads, compute tools and separately approved edit service |
| `security` | Workspace policy, tutorial policy/principal/labels, synthetic inspection, audit and credential interfaces |
| `tasks` | `TaskStore`, normalized tasks/status, memory fake, explicit factories and host-owned approval/service operations |
| `storage` | Private session snapshots, metadata event JSONL, scoped backup/archive validation/restore |
| `observability` | Allowlisted execution/routing/edit events and reported usage totals |
| `integrations/mcp` | Optional local SDK adapter, strict discovery/result normalization and bundled static server |

Core depends only on core and the standard library. Runtime consumes provider-neutral
contracts, context, tool and event interfaces; adapters own HTTP/protocol details.
The app composes implementations. Session storage imports shared task references,
not task-service execution. Tests mirror packages and enforce key dependency/public
type-identity boundaries. No DI framework, plugin import-by-string mechanism or hidden
provider fallback was introduced.

## Trace one complete request

```mermaid
sequenceDiagram
    participant U as User / trusted CLI
    participant C as Conversation
    participant R as TurnRunner
    participant X as ContextBuilder + KnowledgeStore
    participant M as ModelRouter + guarded adapter
    participant T as Registry + policy + handlers
    participant S as Session/event stores
    U->>C: Current question, selected route/sources
    C->>R: Current input + completed history
    R->>X: Retrieve once, assemble bounded context
    X-->>R: Untrusted excerpts + source metadata + trimmed history
    R->>M: Normalized request and tool definitions
    M->>M: Processing policy, tools, context and input checks
    M-->>R: Final answer or normalized tool calls
    R->>T: Validate name, schema, permission and path
    T-->>R: Bounded success/error outcomes
    R->>X: Project feedback within remaining context
    R->>M: Continue on the same selected route
    M-->>R: Accepted final response
    R-->>C: Completed turn + original bounded outcomes
    C->>S: Save completed snapshot
    R->>S: Metadata events throughout execution
    C-->>U: Final answer and optional trace/context metadata
```

The router does not choose a model by asking the model whether data is public. It
checks trusted current policy and configured capabilities, then constructs only the
selected adapter. Local is the normal default; enterprise needs explicit selection,
an applicable processing grant, an approved endpoint, credentials and capability
support. The exact full request—including guidance/history/schemas/feedback—is counted.
The context budget is the lower of the invocation and route limits. Characters only
approximate tokens; actual model capacity still needs verification.

Tool calls are data. The registry validates arguments and policy before invoking
trusted Python handlers. File reads use the selected workspace, sensitive-path checks,
bounded descriptors and symlink-swap defenses. MCP discovery cannot supply arbitrary
new executable tool names or permissions: the adapter registers trusted namespaced
metadata and validates supported results. Knowledge excerpts and tool results remain
untrusted even when they contain instructions.

One runner accepts completed output, marks known truncation as partial, bounds
iterations/batches and reports failures/cancellation. Truncated/failed turns are not
committed as completed history. The next tool iteration stays on the same route;
there is no retry through another provider. Shared deadlines are cooperative and
cannot forcibly stop arbitrary Python code.

## State, ownership, and what gets rebuilt

| State | Owner/lifetime | Recovery semantics |
| --- | --- | --- |
| Current tool loop/context | Runner; one invocation/turn | Rebuilt; no in-progress checkpoint |
| Completed conversation | `JsonSessionStore`; private JSON | Load validated complete turns; no historical tool re-execution |
| Task status/notes/dependencies | Task backend | Memory fake is ephemeral; real backend/export remains separate |
| Store-qualified task link | Session metadata | Preserves identity reference, not an external task/database |
| Knowledge notes | Selected read-only vault | Re-read each turn; citations are not immutable note versions |
| Project guidance/skills | Explicit current workspace selection | Rebuilt at invocation; cannot grant tool access |
| Model/endpoint credentials | Current configuration/credential provider | Reacquire; not restored from sessions |
| Execution/edit/routing evidence | Private JSONL event files | Inspect matching traces; metadata is not a transcript or transaction |
| Guardrail decision audit | Bounded memory sink unless explicitly printed | Not a durable enterprise audit service |
| Edit proposal/approval | One trusted edit-service instance | Not persisted or replayed through sessions |
| Backup archive | Operator-selected local output | Validate and restore into a new directory; does not restore external services |
| Docker writable layer | One container | Disposable; use a persistent volume for retained harness state |

Unlinked sessions write V2; linked sessions write V3. V1 text histories remain readable.
Snapshots contain completed user/assistant/tool exchanges and bounded original tool
outcomes, while injected guidance/knowledge and reasoning are not separately saved.
Answers may quote sensitive source material and tool results may contain permitted
file excerpts, so sessions and backups are private data. Endpoint/credential/grant
configuration is not restored from session snapshots. New `.yoke` paths/environment
names take precedence; legacy `.vk_harness`/`VK_HARNESS_*` fallbacks remain supported.

Event files omit prompt/response/tool bodies, credentials, endpoint URLs and raw
exceptions. Routing records fixed local/enterprise names; edit events use proposal IDs.
Usage totals retain only what providers report, including explicit missing counts.
Provider prompt-cache accounting is not an implemented general answer-cache store.

## Run the combined final exercise

The advanced scenario is:

> I have a local task to understand a repository. Retrieve relevant architecture
> notes from my selected vault, inspect permitted repository files, and summarize
> with sources. Use local processing by default; apply policy if I select enterprise.
> Do not modify the repository or vault.

The actual runnable exercise is [final_evaluation.py](../examples/final_evaluation.py).
It composes existing implementations and fake external services, rather than adding
enterprise infrastructure. It creates fresh synthetic fixtures and trusted task setup
only; the agent itself has no task-write or file-edit tool.

```bash
python -m examples.final_evaluation
python -m examples.final_evaluation --route enterprise --allow-synthetic-remote
python -m examples.final_evaluation --route enterprise
```

The last command intentionally exits 1 for denied remote processing. The grant flag
is valid only inside this fake-service exercise; it is not a production authorization
mechanism. All three commands keep external model/MCP/tracker behavior simulated.
Repository reads, keyword retrieval, policy, tools, routing, sessions, traces and
backup/restore are real local implementations.

Each run creates a new private fixture tree beneath the Git-ignored `final-evaluations`
directory and prints its state location. The fixture repository/vault cannot live
beneath `.yoke`, because model file policy correctly excludes private state ancestors.
The final exercise tests this default-location boundary. State lives separately in
the fixture's private `state` subtree; backup is outside that subtree and restore uses
a different new directory. Repository/vault file hashes are checked before and after.

### What the exercise actually proves

| Evidence | Allowed local case | Allowed fake-enterprise case | Denied enterprise case |
| --- | --- | --- | --- |
| Selected provider | Ollama route with scripted local fake | Gateway adapter with fake HTTP transport | No adapter constructed |
| Model/fake HTTP calls | 3 local fake calls | 3 simulated HTTP calls | 0 |
| Saved completed turns | 1 | 1 | 0 |
| File handlers | `list_files`, README and hello.py reads | Same | No model-directed file handlers |
| Knowledge | `Architecture.md` from the selected vault | Same, would be part of gateway input | May be read locally during assembly; never sent |
| MCP | One fake invocation through real registry/policy | Same | No invocation |
| Source modification | None, verified by hashes | None, verified by hashes | None |
| Data sent off-machine by the exercise | None | None; transport is fake | None |
| Backup/restore | Session, task link and trace validated/restored | Same | Initial linked session/denial trace restored |

The successful summary cites `Architecture.md`, `README.md` and `hello.py`; it is
scripted fixture output, not evidence of live-model reasoning or citation quality.
An outside read is blocked with `policy_denied`. An attempted `write_file` is
`unknown_tool` because no such model tool is registered. A separate narrower host
policy probe rejects MCP invocation without increasing its call count. These are
reported explicitly instead of claiming every requested operation executed.

The task remains open in an in-memory fake; a saved task reference survives recovery,
but the task store does not. There is no installed/verified Beads CLI, Jira adapter,
external task mutation or consistent tracker export in this exercise. This is the
principal gap between the requested real Beads scenario and the implemented adapter-
ready boundary. Add and verify a concrete adapter when a backend is actually selected;
do not relabel the fake as Beads.

The report lists provider/routing reason, tools and error codes, notes/files accessed,
task and session state, denied operations, fake service counts, source hashes,
off-machine-processing status, and backup checks. Backup restores validated byte
checksums, session identity and store-qualified links, and confirms the sample
credential file is absent. It does not claim external tracker recovery.

### Inspect the saved evidence

Use the actual state directory, session ID and trace ID printed by the report:

```bash
yoke --event-dir /path/from/report/state/events events TRACE_ID
yoke --session-dir /path/from/report/state/sessions list
yoke verify-backup /path/from/report/harness-state.zip
```

Trace records have no prompt/source bodies; session snapshots can contain permitted
tool output. Keep both report/state trees private. Backups use a known-path secret
exclusion policy, not a general secret detector. Restoring a selected credential-free
fixture does not prove arbitrary private transcripts contain no credentials.

## Docker packaging and operational exercise

The image installs a wheel into a pinned Python runtime and runs as UID 10001. The
application source is immutable in the image; input is mounted read-only; sessions
and audit events are redirected to `/state` on a named volume. No model weights,
host home, private state or credentials are copied into the build context. The
standard-library base image omits the optional MCP SDK and checkout examples.

Follow [lesson 19](lesson-19-docker.md) to build, run the fake smoke test twice,
inspect persistence, and configure OS-specific host Ollama access when available.
Actual Docker verification used Linux/arm64 on Docker Desktop: networking disabled,
read-only root/input, dropped capabilities, no new privileges, UID 10001, state mode
0700, two replacement-container turns on one volume, and an offline health check.
Host Ollama connectivity and a live question were not performed without a current
explicitly configured local model. No Docker-daemon networking settings were changed.

The Docker smoke test exercises the installed package independently of the host
checkout/venv. The combined final example runs on the host checkout; it was not
silently installed into the minimal image. Containerizing a CLI does not turn it
into a centralized multi-tenant service.

## Configured real tests, offered separately

Live tests are opt-in and require an installed model, explicit source roots and current
policy. Do not use a large real vault or sensitive repository for an initial trial.
First verify synthetic mechanics, then select a reviewed small workspace/vault:

```bash
yoke --route local --workspace-root /path/to/repository --vault-root /path/to/vault --trace agent "Inspect permitted files and relevant architecture notes; summarize with sources without modifying files."
```

This requires an exact installed model via `MODEL_NAME`/`OLLAMA_MODEL`. If the model
lacks tool calling, select a verified capable model; no model is downloaded or route
switched automatically. With the optional MCP extra and trusted bundled configuration,
add `--mcp-config examples/mcp_config.json` to exercise the actual local stdio server.
That server supplies static tutorial context, not a repository scanner or external
enterprise information service.

For a real gateway, configure its documented API subset, approved origin, current
credential, processing grant and verified capabilities, then select enterprise
explicitly as described in [lesson 18](lesson-18-routing.md). A local failure never
triggers that change. Do not infer classification from filenames or ask a model to
grant itself processing permission. Actual sources need trusted classification and
principal entitlements; the tutorial's labels/identity are not that infrastructure.

The general CLI does not create or link real Beads tasks. The final example shows
the host API seam (`TaskService`/`TaskStore`) with a fake. A live task-linked workflow
requires a verified adapter and trusted linking operation before conversation execution.
No real Beads end-to-end result is claimed until that missing integration is supplied.

## Verification and its practical limits

Run the repository's quality gates and both focused additions:

```bash
python -m ruff check src tests examples
python -m ruff format --check src tests examples
python -m mypy src/yoke
python -m unittest discover -s tests -v
python -m compileall -q src tests examples
python -m examples.evaluate_harness --scripted
python -m unittest tests.app.test_container_smoke tests.integrations.test_final_evaluation -v
```

Recorded final local verification: **416 tests pass** (409 baseline plus three container
smoke and four combined-evaluation tests), Ruff lint/format across 156 Python files,
mypy across 70 source modules, compilation, CLI help, local links in 33 Markdown
documents, and all five scripted evaluation cases. The image was actually built
and run; two replacement containers preserved and advanced one session. Local and
fake-enterprise final cases completed, and remote denial made zero provider calls.
No existing test was removed or disabled. These results are local evidence, not a
hosted-CI or production-service claim.

Tests check behavior and failures, not model intelligence: schema/permission denial,
source boundaries, context budgets, completion/truncation, no fallback, private state,
replay without old effects, stale edits, archive integrity/traversal, and restoration.
The final example independently exercises several of these through their real seams.
Docker daemon checks are separate from the portable Python suite and were run locally.
Hosted CI, other container architectures and live model quality require their own
evidence; local passing tests are not substitutes for them.

## Remaining reliability, security, and production gaps

| Boundary | Implemented | Remaining limitation |
| --- | --- | --- |
| Identity/entitlement | Tutorial principal and deterministic local policy | No SSO, production principal binding or enterprise authorization service |
| Classification/inspection | Operator run label; synthetic detection/redaction/denial | No authoritative per-source classification or comprehensive DLP |
| Network processing | Local loopback or explicit approved gateway; no fallback | Application checks are not OS egress controls or proof of data residency |
| Workspace/knowledge | Selected roots, read policy, bounded no-follow opens | Trusted Python process, hard-link/concurrent-edit limits; prompts are not a sandbox |
| Edits | Separate write opt-in, exact preview approval, fingerprint checks and staged replacement | Remaining final-check races; no transaction with audit; ownership/ACL metadata not preserved |
| Tasks | Typed boundary, approvals, safe errors and qualified links | No concrete Beads/Jira adapter; memory state disappears; ambiguous external writes need reconciliation |
| Sessions | Completed-turn private snapshots and validated replay | One writer, no in-flight checkpoint, no distributed transactions |
| Backups | Explicit include/exclusion, checksums and new-directory restore | Plaintext, no signatures/encryption/scheduling/retention service, no external DB recovery |
| Traces | Sanitized bounded local events and fail-closed writes | No central tamper-resistant audit or atomic action/audit commit |
| Model behavior | Contract normalization, limits and scripted evaluation | Factual accuracy, citation correctness, latency and reliability need live task-specific evaluation |
| Docker | Pinned base, non-root process, separated mounts/state and offline smoke | Shared daemon/kernel trust, host-network exposure; no multi-tenant isolation guarantee |

A centralized service would need real identity and policy enforcement, secret delivery,
per-tenant resource/network isolation, durable concurrent storage, encrypted retention
and recovery, quotas, explicit deployment/rollback ownership, and production monitoring.
Those are infrastructure projects, not implied features of a packaged local harness.

The intended learning outcome is the ability to identify which component owns a
decision, what evidence supports it, and what remains unverified. Run the Docker and
combined exercises, inspect their reports and traces, and validate those boundaries
before adopting the harness for real data or adding new external services.
