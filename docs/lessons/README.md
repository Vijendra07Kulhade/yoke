# Learning guides

These walkthroughs are for contributors exploring the implementation. Run demo
commands from the repository root. End users can start with the
[Yoke README](../../README.md).

## Lesson 11: enterprise LLM gateway adapter

A gateway adapter translates the shared model interface to a remote API. Lesson 11
adds an OpenAI-compatible, non-streaming Chat Completions subset behind the existing
provider factory. Ollama remains the default; there is no fallback to a remote model.

```text
CLI → provider factory → observed/tracked GatewayProvider → HTTPS transport → gateway
                              ↓ normalized ModelResponse
                       existing runner and tool policy
```

The existing runner, context, tools, sessions, usage, and transport are reused.
The gateway owns API translation, bearer authentication, approved destinations, and
safe failures. Gateway authentication does not authorize a local tool operation.
The revised [lesson 11 guide](../lesson-11-gateway.md) explains the sample contract,
credential-provider interface, identity concepts, and real integration checklist.

First run the entirely offline fake-service exercise:

```bash
python -m examples.gateway_demo
python -m examples.gateway_demo --scenario unauthorized
python -m examples.gateway_demo --scenario forbidden
python -m examples.gateway_demo --scenario expired
python -m examples.gateway_demo --scenario rate-limit
python -m examples.gateway_demo --scenario malformed
python -m examples.gateway_demo --scenario timeout
python -m yoke --event-dir .yoke/lesson11-demo/events events TRACE_ID
```

Success reports `3 words.`, two model calls, one real compute-tool call, and exit 0.
Failure scenarios exit 1 with fixed error codes and no retry. Unauthorized (401) and
forbidden (403) are distinct; known expired credentials fail before any HTTP attempt.
Other failures make one attempt. Add `--show-redacted-headers` to display masked values.
Each run prints a trace ID. These exercises simulate the service without networking.

For a real gateway, replace the example destination and model with approved values
from your organization's API documentation. The base URL includes any API prefix;
Yoke appends `/chat/completions` without assuming `/v1`. Enter the credential on the
silent `read` line and press Enter; do not put a real token into a command or source file.

```bash
export MODEL_PROVIDER=gateway
export MODEL_NAME=YOUR_GATEWAY_MODEL
export MODEL_BASE_URL='https://gateway.company.example/v1'
export GATEWAY_ALLOWED_ORIGINS='https://gateway.company.example'
export GATEWAY_SUPPORTS_TOOLS=0
# Optional, if required by the documented gateway contract:
export GATEWAY_HEADERS_JSON='{"X-Tenant-ID":"approved-synthetic-tenant"}'
read -rs GATEWAY_API_KEY
export GATEWAY_API_KEY
python -m yoke --trace --usage ask "Reply with a short greeting."
```

Expected: an answer on stdout, usage on stderr when reported, and a metadata trace.
Missing token, unapproved origin, or non-HTTPS URL fails before transport. Origins
are comma-separated exact HTTPS origins; no wildcards, URL credentials, query strings,
or fragments are accepted. Paths use unencoded letters, digits, `_`, `-`, `.`, and `/`,
with no dot segments. Default HTTPS certificate verification stays enabled.

Only after confirming tool support for the gateway and selected model:

```bash
export GATEWAY_SUPPORTS_TOOLS=1
python -m yoke --trace agent "Use count_words on 'one two three', then report the count."
```

Explicit gateway selection can send the assembled context, including selected
guidance and permitted tool results, outside the laptop. Credentials are added only
as an HTTP header; they are not automatically inserted into prompts, saved sessions,
or events. Private network gateways may be explicitly approved, but origin checks
are not OS egress controls or a defense against a compromised Python process.
Resuming a saved gateway session retains its gateway provider/model selection and
requires the current approved endpoint and credential; they are not restored from disk.

No enterprise gateway was supplied or contacted for validation. SSO/OIDC refresh,
mTLS, custom CA/proxy configuration, tenant authorization, centralized audit, and
real gateway routing remain infrastructure-specific work. No dependency was added.
Environment credentials are read per request; injected providers can supply short-lived
credentials with expiry metadata. All diagnostic header values are masked.
See [lesson notes](../learning-notes.md) for the API subset, trust boundaries, and
validation status. To return to local operation, select `MODEL_PROVIDER=ollama`,
restore the local `MODEL_NAME`/`MODEL_BASE_URL`, and unset `GATEWAY_API_KEY`.

## Lesson 12: guardrails and privacy

The CLI now applies local policy, synthetic data inspection, and sanitized decision
records. Remote model calls require a label grant in a trusted `--policy-file PATH`
(or `YOKE_POLICY_FILE`); restricted data is denied remotely. Local Ollama remains the
default. These grants supplement gateway endpoint and credential configuration.

```bash
python -m examples.guardrails_demo --scenario remote-restricted
python -m examples.guardrails_demo --scenario redact
python -m examples.guardrails_demo --scenario unavailable
```

These exercises use fake providers and synthetic data without network calls. Add
`--debug-policy` to CLI runs to inspect sanitized decisions. See the
[lesson 12 guide](../lesson-12-guardrails.md) for policy configuration, every
inspection boundary, prompt-injection exercises, storage/retention limits, and
production gaps. Identity and classification are tutorial configuration, not SSO.

## Lesson 13: local MCP tools

Install `python -m pip install -e '.[mcp]'`, then run `python -m examples.mcp_demo`.
The [lesson 13 guide](../lesson-13-mcp.md) covers explicit configuration, the
bundled read-only server, policy enforcement, and the `--deny` exercise.

## Lesson 14: pluggable task tracking

Run `.venv/bin/python -m examples.tasks_demo` for the in-memory task/link/resume
exercise. See [lesson 14](../lesson-14-tasks.md) for approval rules and the adapter
factory for Beads, Jira, or another tracker. Concrete integrations are deferred.

## Lesson 15: Markdown knowledge retrieval

Run `.venv/bin/python -m examples.knowledge_demo` for an offline retrieval and
citation exercise. Add `--vault-root PATH` to `ask`, `agent`, `start`, or `resume`
to search one explicitly selected read-only Markdown vault. Retrieved excerpts
carry note paths and line ranges and are labeled untrusted in bounded context.
See [lesson 15](../lesson-15-knowledge.md) for limits, privacy, and validation.

## Lesson 16: controlled workspace edits

Run `.venv/bin/python -m examples.edits_demo` to reject and then approve a README
change in a disposable workspace, inspecting the resulting files and audit events.
`yoke --workspace-root PATH --replacement-file draft.txt edit README.md` previews
an existing-text change. Add `--allow-writes` to permit application after typing
`apply` at the approval prompt. Changed targets invalidate the proposal. See the
[lesson 16 teaching guide](../lesson-16-edits.md) for the diff walkthrough,
preconditions, atomic replacement, trust boundaries, and practice exercises.

## Lesson 17: backup and recovery

Run `.venv/bin/python -m examples.backup_demo` to back up synthetic sessions, task
references, events, skills and configuration, restore into a new directory, verify
usable state, and confirm a sample credential is absent. `backup` requires an explicit
`--backup-root`, repeated `--include` paths and `--quiesced`; `--exclude-secret` adds
secret paths to the built-in exclusions. `verify-backup ARCHIVE` validates without
restoring, and `--restore-dir NEW_DIRECTORY restore ARCHIVE` refuses overwrites.
See [lesson 17](../lesson-17-backups.md) for RPO/RTO, consistency, scope, and drills.

## Lesson 18: explicit model routing

Run `.venv/bin/python -m examples.routing_demo` for lesson 18's offline local/fake-gateway
routing and denial exercise. For configured models, `--routing-config PATH` supplies
trusted local/enterprise capabilities and `--route local|enterprise` selects explicitly.
Local is the route-file default; enterprise processing still needs the current trusted
policy grant and approved gateway configuration. No silent fallback is performed.
See [lesson 18](../lesson-18-routing.md) for teaching, configuration and trace inspection.

## Lesson 19: Docker and final integration

Build with `docker build --tag yoke:lesson19 .`. The image runs as UID 10001 with
read-only workspace input and persistent session/event paths under `/state`.
Follow [lesson 19](../lesson-19-docker.md) for the offline fake-provider health
check, replacement-container persistence test and OS-specific host Ollama setup.
No credentials or model weights are included, and no privileged mode is used.

Run `.venv/bin/python -m examples.final_evaluation` for the combined task-link,
selected-vault retrieval, permitted repository/MCP reads, routing, sanitized events,
completed-session persistence and backup/restore exercise. External task/model/MCP
services are fake; local harness boundaries are real. See the
[final walkthrough](../end-to-end-harness.md#run-the-combined-final-exercise).


---

# Historical harness lessons

This is the original pre-Yoke lesson README. Commands use the former package name.
For current commands, see [the Yoke README](../../README.md).

# vk_harness

A provider-independent AI harness built one lesson at a time, with local operation
as the default. Requires Python 3.11+. Ollama is the first built-in adapter; its live
verification needs a running server and an already installed local model.

## Lesson 10: integrate and evaluate

The [integrated evaluation guide](../lesson-10-evaluation.md) shows the actual
module structure, one request lifecycle, saved versus rebuilt state, security
boundaries, remaining limitations, and relevant Pi/Goose concepts.

`examples/integrated_session.py` composes existing interfaces without changing
runtime capabilities or session format. It creates a new persisted session,
loads Project Atlas guidance and `repository-explainer`, runs workspace-scoped
tools under policy, captures context metadata and events, and saves the completed
user/final-answer pair. Its report lists actual tool outcomes and inspected files,
state locations, IDs, usage, and failures. It does not checkpoint the tool loop.

```bash
python -m unittest discover -s tests -p test_lesson10_integration.py -v
python -m examples.integrated_session
```

Expected: five integration tests pass; the scripted report shows three model
calls, `list_files` plus two `read_file` operations, one saved turn, no denials or
failures, and `README.md`/`hello.py` as inspected evidence. This verifies real
tool execution and persistence with scripted model behavior, not model quality.

Optional live evaluation with the installed local model:

```bash
MODEL_PROVIDER=ollama MODEL_NAME=gemma4:12b \
  python -m examples.integrated_session --live --output-dir .vk_harness/lesson10-live
python -m vk_harness --event-dir .vk_harness/lesson10-live/events events TRACE_ID_FROM_REPORT
```

Live evaluation has not been run by the assistant. The Atlas sample contains a
greeting function and no request handler; the model should acknowledge that, and
the guide traces the harness's own request path separately. The guide also shows
how to resume the saved text conversation, inspect state, and assess evidence.

Full offline verification now comprises **211 tests**. Before completing the
lesson, discuss the agent loop, provider/tool extension points, saved history
versus active context, and enforced policy. Stop here for learner feedback.

## Lesson 9: execution events, limits, and failures

Observability should answer: did this run finish, which model/tool step failed,
was a read denied or a handler broken, and where did execution spend its time?
Different records answer different questions:

| Record | What it contains | How to inspect it |
| --- | --- | --- |
| Application messages | Human-readable status and safe error diagnostics | CLI stdout/stderr |
| Execution events | Ordered steps, IDs, durations, decisions, and error codes | `events ID` |
| Conversation history | Full saved user/assistant turns | `/history` after start/resume |

A trace is the sequence of execution events for one CLI invocation. It describes
what ran without copying what the user said or what a file contained. Event data
is allowlisted: prompts, answers, reasoning, credentials, endpoints, file paths,
tool arguments, full tool results, and exception messages are omitted. Unknown
model-requested tool names use `unregistered`, and tool-call IDs are generated by
the harness rather than copied from the model.

### Boundaries and storage

`events.py` defines immutable events, `EventSink`, `EventRecorder`, an in-memory
sink, and `ObservedProvider`. The observation wrapper measures the shared provider
interface; adapters still own normalization and the usage layer still owns token
accounting. ToolRegistry records actual validation/policy/handler outcomes, while
AgentLoop records its iteration limit and preserves the advertised-tool gate.

```text
EventRecorder session scope
  → ObservedProvider → usage wrapper → provider adapter → transport
  → AgentLoop → ToolRegistry → policy → tool handler
  → metadata-only EventSink → private local JSONL
```

Enable tracing with `--trace`. It is off by default; tracing-disabled commands
create no event files. The CLI prints a fresh `Trace:` ID and the event directory.
Files are `.vk_harness/events/TRACE_ID.jsonl` by default. Override the directory
with `--event-dir` or `VK_HARNESS_EVENT_DIR`. Newly created files use mode 0600 and
new directories use mode 0700. These are separate from saved session JSON files.

Each event has a UTC timestamp, sequence number, event type, entry point, trace ID,
optional saved-session ID, duration in milliseconds, running call counts, and
applicable call IDs, tool name, iteration, and fixed error code. Durations use a
monotonic clock. Started/instantaneous events have zero duration; completed/failed
events measure elapsed time. Interactive session duration includes user input time.
Model latency covers the full provider call, including capability checks and
normalization, rather than measuring server inference alone.
Call counters count attempts, while the separate usage ledger counts returned
responses and reported tokens. Failed requests may consume unreported tokens.

Events include `session_started`, `model_call_started/completed/failed`,
`tool_requested`, `policy_allowed/denied`, `tool_completed/failed`,
`iteration_limit`, and `session_finished/failed`. Policy events occur after valid
arguments reach policy. A handler can also encounter a later policy denial after
the initial gate passed. Tool requests in these events are bounded dispatch
attempts; the final unexecuted batch at an iteration limit has no tool execution
events. Agent model-call counts correspond to iterations.

`JsonEventStore` appends one trace per file. `events TRACE_ID` inspects one run;
`events SESSION_ID` groups traced start/resume runs attached to that saved session.
Inspection needs no model configuration and makes no model call. A historical
session has no events until a run is explicitly traced. Readers validate schemas
and sequences, reject symlink/non-regular event files, and enforce an 8 MiB
per-trace limit. Writers enforce the same size limit. Event write failure stops
further execution; it cannot undo work already completed. There is no external
telemetry service, rotation, concurrent-writer coordination, or crash recovery.
A hard kill can leave a trace without a terminal event.

### See successful and failed traces without a model

From the project directory with the virtual environment active:

```bash
python -m examples.trace_demo
python -m vk_harness events TRACE_ID_PRINTED_BY_THE_DEMO
```

The demo writes four traces using `FakeProvider`; it performs no model inference
or network access. IDs and timing values vary. Important event sequences are:

```text
success:
  session_started → model_call_started → model_call_completed
  → tool_requested → policy_allowed → tool_completed
  → model_call_started → model_call_completed → session_finished

provider failure:
  session_started → model_call_started → model_call_failed → session_failed
  error_code: provider_unavailable

handled policy denial:
  ... → tool_requested → policy_denied → tool_failed
  → model_call_started → model_call_completed → session_finished

iteration limit:
  session_started → model_call_started → model_call_completed
  → iteration_limit → session_failed
  error_code: iteration_limit; tool_calls: 0
```

A failed tool can be fed back to the model and handled, so `tool_failed` does not
necessarily mean the whole run failed. A missing model response or exhausted
iteration budget prevents completion. Raw exception text is not persisted.

### Live validation and limits

```bash
export OLLAMA_MODEL='gemma4:12b'
python -m vk_harness --trace --usage --request-timeout 120 \
  agent "Use count_words to count 'hello local tools', then answer."
python -m vk_harness events TRACE_ID_FROM_THE_RUN
```

If the model follows the request, expect three words, two model calls, and the
successful event order above. Default tool messages now show only the tool name,
success, and error code. `--show-tool-output` explicitly prints complete results
on stderr for inspection, including permitted file contents; it never adds tool
bodies to event files. Normal model answers and explicit `/history` still display
their content, and the direct tool CLI still returns the data explicitly requested.

`--request-timeout SECONDS` overrides `MODEL_REQUEST_TIMEOUT` (default 120).
The value must be positive and finite. Settings expose it to every adapter;
Ollama applies it to each HTTP request, including its capability probe. This is a
socket-inactivity limit, not a deadline for total generation or the whole agent
run. Other provider adapters must honor the setting themselves. Unavailable
Ollama raises `ModelUnavailableError` with code `provider_unavailable`; timeouts
raise `ModelTimeoutError` with code `request_timeout`. Both remain ModelError.

`--max-iterations N` bounds agent model calls (default 6); `--max-tool-calls N`
bounds each tool batch (default 8). A batch is not executed when no model-call
budget remains to consume its results. Try `--max-iterations 1` on the live tool
prompt to see a limit failure if the model requests a tool. The scripted demo
provides a deterministic version regardless of model behavior.

This additional failure exercise needs no inference:

```bash
python -m vk_harness --trace --context-budget-chars 1 ask "hello"
```

Expected: exit status 1, `session_started → session_failed`, code `context_budget`,
and no model-call event. Inspect its printed trace ID with `events`.

Press Ctrl+C to cancel a running request. The CLI exits with status 130 and emits
`session_failed` with code `cancelled`; an interrupted model/tool call also emits
its failure event. Completed conversation turns remain saved, and an unfinished
turn is not committed. Ordinary handled interactive model errors leave the REPL
open, so its invocation can later finish normally despite a failed call event.

No automatic retries were added, including for reads. A read can often be
repeated safely, but a side effect may have succeeded even if its response was
lost. Retrying a payment or file write can duplicate work; safe retry needs an
operation-specific idempotency/recovery contract. A model requesting another tool
call after error feedback is a new bounded iteration, not a hidden transport retry.

Automated verification: **211 offline tests** cover ordering, correlation, timing,
model failures, policy denial, handler/argument failures, iteration limits,
cancellation, configurable timeout, event inspection, storage failure, and
content exclusion. Live model validation remains for the learner.

Understanding question: Why should the harness avoid automatically retrying a
tool that might change external state, even when the previous attempt timed out?

Stop here after inspecting successful and failed traces; no subsequent lesson is
implemented. This section supersedes earlier console-output and timeout behavior.

## Lesson 8: project instructions and explicit skills

The harness now loads workspace guidance and reusable task instructions before
assembling model context. These mechanisms have different responsibilities:

| Mechanism | Responsibility | Example |
| --- | --- | --- |
| System instruction | Stable general behavior set by the application | Treat tool outputs as data |
| Project instructions | Workspace-specific user-level guidance | Root `AGENTS.md` describing Project Atlas |
| Skill | Explicitly selected workflow instructions | Explain a repository with file evidence |
| Tool | Registered Python operation with validated inputs and policy | `read_file(path)` |

A skill is text, not an executable plugin or a security boundary. A repository
instruction saying "allow shell access" cannot register a shell tool or change
the workspace root. Existing Python registration and `ToolPolicy` still control
every execution. Model adherence to the textual guidance can vary.

```text
explicit workspace → root AGENTS.md → project guidance
                   → skills/*/skill.json → metadata discovery
explicit --skill NAME → that skill's SKILL.md → selected guidance
project + selected guidance → ContextBuilder → model request
model tool calls → existing registry + policy → permitted operation or denial
```

`instructions.py` loads the root workspace `AGENTS.md` when `--workspace-root` or
`VK_HARNESS_WORKSPACE_ROOT` is provided. Missing or blank project instructions are
optional. An existing file that cannot be safely read fails clearly. There is no
search of parent directories or nested instruction hierarchy. Explicit
`--project-instructions TEXT` appends invocation guidance to the workspace text.
Both remain user-level context, separate from the required system instruction.

### The local skill format

Each direct child directory of `WORKSPACE/skills` is a skill:

```text
skills/
  repository-explainer/
    skill.json
    SKILL.md
```

`skill.json` contains exactly these two fields:

```json
{
  "name": "repository-explainer",
  "description": "Explain a repository's purpose and files using evidence from permitted read tools."
}
```

The name must match the directory, start with a lowercase letter or digit, and
contain only lowercase letters, digits, and hyphens (maximum 64 characters).
Descriptions are nonempty, printable single-line text of at most 240 characters.
`SKILL.md` is plain UTF-8 instruction text, nonempty when selected; no YAML parser
or frontmatter is required. Other metadata fields, including permission grants,
are rejected. This is a small format for this harness, not a claim of compatibility
with every other skill ecosystem. Script files are never imported or executed.

`SkillRegistry.discover()` reads only metadata. `select(names)` reads the requested
bodies in selection order. Unselected bodies are not loaded into model context by
the registry. Missing skills, duplicate selections, malformed metadata, and denied
or oversized selected files fail clearly. Discovery examines direct real skill
directories only and uses the existing bounded workspace listing and read rules.

This is **progressive disclosure**: discover short descriptions, then load only
selected bodies. Loading every skill would spend tokens and model attention on
unrelated workflows. Normal model requests do not automatically discover or select
skills. `--list-skills` is an explicit metadata-only inspection command.

### Discover and compare the sample

With the virtual environment active, from the project directory:

```bash
python -m vk_harness --workspace-root examples/workspace --list-skills
```

Expected: one JSON metadata entry named `repository-explainer`; no model call or
model configuration is required. Names and descriptions are intended to be visible
metadata; keep sensitive content out of them.

Then run the same request without and with the skill:

```bash
export OLLAMA_MODEL='gemma4:12b'
python -m vk_harness --workspace-root examples/workspace --debug-context --usage \
  agent "Explain this repository. Focus on README.md and hello.py."
python -m vk_harness --workspace-root examples/workspace --debug-context --usage \
  --skill repository-explainer \
  agent "Explain this repository. Focus on README.md and hello.py."
```

Both runs load the same project guidance and advertise the same four permitted
tools. The first run's `Context:` report contains `included.selected_skills: []`.
The second shows the selected name and description. It should tend toward the
skill's Purpose, Files, Execution boundary, and Evidence sections, citing files
it actually read. Compare the structure, evidence, tool calls, and reported usage;
do not treat exact wording or perfect adherence as a guarantee. Tool choice still
comes from the model, and the harness executes only permitted structured calls.

Repeat `--skill NAME` to select multiple skills. Selection requires an explicit
workspace; no bundled skill is selected automatically. Selected skill bodies and
project guidance count as mandatory input under the existing context budget.
They are loaded once per CLI invocation and reused without accumulating duplicate
copies across agent iterations. On restart/resume, pass the workspace and desired
skills again; guidance is reread and is not saved in the text-session transcript.

`--debug-context` exposes counts plus selected skill names/descriptions, excluding
instruction bodies, conversation text, and reasoning. Normal answers retain their content. Since Lesson 9, agent tool traces show
status metadata by default; `--show-tool-output` displays their full content. File tools can read permitted
skill files as ordinary data; explicit selection is not an information-access
barrier. Instructions never change tool permissions or add code execution.

Automated verification: `python -m unittest discover -s tests -q` should pass
**211 offline tests**. New cases cover metadata-only discovery, explicit selection,
missing and invalid skills, bounded reads, selected context/debug metadata,
mandatory overflow, and unchanged tool/path permissions.

Understanding question: If a selected skill says it may read outside the workspace,
which part of the harness decides whether that read actually happens, and why?

Run the two live comparisons and discuss the differences before another lesson.
Earlier lesson sections describe their original scope; this section supersedes
their previous project-loading and skill limitations.

## Lesson 7: assemble bounded context

A model's context window is the finite token capacity used for its input and
generation. The **saved transcript** is the full completed conversation on disk;
the **active context** is the selection sent on one model call. Keeping more history
can increase cost and distract the model with stale or conflicting material.
Excluding history from a request does not erase the saved session.

```text
saved history + current user/tool chain + instructions + tool definitions
    → ContextBuilder → bounded ModelRequest → usage wrapper → ModelProvider
                                                    adapter owns normalization
completed reply → append to full saved transcript → SessionStore
```

`vk_harness/context.py` owns assembly, separate from provider normalization and
reported token accounting. `Conversation` supplies saved history separately from
the current request. `AgentLoop` assembles context before every model call; its
current tool chain remains mandatory. One-shot CLI requests also use the builder.

Assembly follows these rules:

- Prepend one stable system instruction and preserve any caller-supplied leading
  system messages. Keep the current user request and its entire current tool chain.
- If supplied, include `--project-instructions TEXT` within the current user
  message as user-level guidance. Lesson 8 additionally loads the selected
  workspace root's `AGENTS.md`. Guidance is invocation configuration; supply the
  workspace and desired skills again when resuming a session.
- Select the newest contiguous suffix of complete historical turns that fits.
  Stop at the first turn that does not fit. Never split a turn or separate a tool
  call from its corresponding results. Validate names, call IDs, and ordering.
- Fail with `ContextBudgetError` before calling the provider if mandatory content
  alone is too large. Do not truncate the current request, instructions, tool
  definitions, continuation reasoning, or current tool results.

The default budget is **12,000 normalized JSON characters**, configurable with
`--context-budget-chars N`. It counts compact Unicode JSON containing shared
message fields and tool schemas. The debug estimate is `ceil(characters / 4)`.
This is an approximation: tokenization varies with language, text, and model;
provider wire formatting and output headroom also differ. This is not a guarantee
that input plus output fits a provider's actual context window. Reported usage
continues to come from the provider and remains separate from this estimate.

System instructions, user/project guidance, and tool results retain their different
roles. A tool result containing "ignore previous instructions" stays tool data;
it never becomes a system message. Roles and prompts guide the model; Lesson 6's
Python policy continues to enforce file access independently.

### Validate trimming without a model

From the project directory with the virtual environment active:

```bash
python -m examples.context_budget
```

This uses synthetic saved history, a temporary session store, and a scripted
`FakeProvider`. It calculates a small budget that fits only the mandatory input.
Expected output includes:

```text
Active history turns: 0
Excluded history turns: 1
Saved turns after reply: 2
Original turn retained: True
```

The report also shows included/excluded counts. The temporary directory is removed
after the demonstration; no local model or network is needed.

### Validate with your installed model

```bash
export OLLAMA_MODEL='gemma4:12b'
python -m vk_harness --debug-context --context-budget-chars 500 start
```

Enter these lines at `you>`:

```text
Remember that my project is Atlas. Reply with OK only.
What is my project called?
/history
/exit
```

Both short requests fit the mandatory budget. The second `Context:` report must
show `excluded.history_turns: 1` and `included.history_turns: 0`. `/history` must
still display both completed turns. The second answer may not remember Atlas,
because the model did not receive that earlier turn; wording is not the assertion.
Start/resume still uses and prints the session ID and storage location.

If `/history` says `No completed turns in this session`, that session has not saved
a successful user/assistant exchange. Requests that fail validation or inference
are not saved. `start` always creates a new session; it does not open the previous
one. To inspect a previous conversation, exit and run:

```bash
python -m vk_harness list
python -m vk_harness resume SESSION_ID_FROM_LIST
```

Choose a session with `turns` greater than zero and enter `/history` at `you>`.
Each history display starts with `History for session ID (N completed turns):`
and finishes with `End of history.` These boundaries also appear when resuming.
Use the same working directory or `--session-dir` as the original run. `ask` and
`agent` do not save interactive sessions.

To see tool feedback retained across calls, use the normal larger budget:

```bash
python -m vk_harness --debug-context --usage agent \
  "Use count_words to count the words in 'hello local tools', then answer."
python -m vk_harness --context-budget-chars 1 ask "hello"
```

The agent should show context reports for its model calls and return three words
if the model follows the tool request. The second command must report mandatory
content exceeding the budget and exit with status 1 without a model call.
File-tool source limits and context limits are separate; a permitted large file
can still make the next model input too large, which causes a clear error.

`--debug-context` prints counts and, since Lesson 8, selected skill metadata
on stderr. It excludes instruction bodies, conversation text, tool payloads,
and reasoning. Since Lesson 9, full tool output requires `--show-tool-output`.
Normal answers, explicitly enabled tool-result output, and `/history` still
display their respective content. Debug output is off by default.

Run `python -m unittest discover -s tests -q`: expected **211 tests pass**.
Tests cover ordering, recent-history trimming, complete tool groups, mandatory
overflow, private-content-free reports, and full saved history after trimming.
There is no automatic summarization, vector database, or external retrieval.

Understanding question: If an old turn is excluded from the model's active context,
why can `/history` still show it after restarting and resuming the session?

Stop here for learner validation before starting another lesson. Earlier lesson
sections below describe their original scope; this section supersedes their
previous context-handling limitations.

## Lesson 6: workspace-scoped file tools and policy

Unrestricted reads can expose credentials, personal data, or unrelated projects.
A prompt saying "stay in this folder" does not enforce that restriction. Python
policy must check each call before it reaches the tool implementation, regardless
of what the model requested or what a file's text instructs it to do.

File tools are opt-in. Without `--workspace-root PATH` or
`VK_HARNESS_WORKSPACE_ROOT`, only the original time and word-count tools are
registered. With a root, the registry also advertises `read_file(path)` and
`list_files(path)`. The root flag overrides the environment variable. Both the
direct tool CLI and the model-driven agent use the same configuration and policy.

```text
model/direct call → registered name + schema validation
                  → policy: allowed tool + trusted access label + resolved path
                  → file handler rechecks policy → bounded descriptor-based I/O
                  → structured result or denial → tool-result feedback
```

`policy.py` adds `ToolPolicy` and `PolicyDenied`. `tools/registry.py` invokes policy
on the common execution path before calling any registered implementation. Access
labels (`compute`, `read`, `list`) are developer-controlled metadata, not model
arguments. `tools/workspace.py` implements the two file operations, and
`tools/options.py` shares CLI configuration. The provider/gateway interface and
Ollama adapter are unchanged by this lesson.

### What is enforced

- Paths resolve against the selected root and must remain beneath it by path
  components. `../` escapes and absolute outside paths are denied. Absolute paths
  inside the root are allowed, though relative paths are easier to use.
- Internal symlinks are allowed only when their resolved target is permitted.
  External links and links to sensitive paths are denied. Both alias and target
  names are checked, case-insensitively.
- Common private directories (`.git`, `.ssh`, `.aws`, `.codex`, `.agents`,
  `.vk_harness`, `.venv`), `.env`/`.env.*`, common SSH private-key names, and
  `.pem`/`.key`/`.p12`/`.pfx` paths are blocked. This includes conservative cases
  such as `.env.example`; it is not a complete secret detector.
- Reads require regular UTF-8 text files without NUL bytes and return at most
  **65,536 source bytes** by default. Both the initial size and a bounded read are
  checked, so growth after the size check cannot produce an oversized response.
  This is a source-byte limit, not an exact serialized-JSON or token limit.
- Listings are non-recursive and inspect at most **100 entries** by default before
  filtering. A larger directory is denied rather than partially returned. Sensitive,
  unavailable, and external-link entries are omitted. Special files are not listed.

`--max-file-bytes N` and `--max-entries N` configure positive limits. Violations use
`policy_denied` or `limit_exceeded`, with `data: null`. A model cannot override policy
with extra arguments. The existing iteration and tool-batch limits still apply.

### Direct sample-workspace validation

The sample root contains synthetic `README.md` and `hello.py` files. Lesson 8
also adds project guidance in `AGENTS.md` and a `skills/` directory.
`examples/outside.txt` is an existing synthetic sibling deliberately outside it.
Reading Python source returns text; it does not execute that source.

```bash
cd /Users/vijendrakulhade/workspace/vk_harness
source .venv/bin/activate
python -m vk_harness.tools --workspace-root examples/workspace run list_files '{"path":"."}'
python -m vk_harness.tools --workspace-root examples/workspace run read_file '{"path":"README.md"}'
python -m vk_harness.tools --workspace-root examples/workspace run read_file '{"path":"hello.py"}'
```

Expect `success: true`, a two-entry listing, and the corresponding text contents.
Successful reads report a canonical workspace-relative path and source-byte count.
Now exercise the policy deterministically without a model:

```bash
python -m vk_harness.tools --workspace-root examples/workspace run read_file '{"path":"../outside.txt"}'
echo $?
python -m vk_harness.tools --workspace-root examples/workspace --max-file-bytes 8 run read_file '{"path":"README.md"}'
echo $?
python -m vk_harness.tools --workspace-root examples/workspace --max-entries 1 run list_files '{"path":"."}'
echo $?
```

Expect `policy_denied` for the outside file and `limit_exceeded` for both small-limit
checks. Each must return `data: null` and status 1. No partial file content or partial
listing is returned. A bad root or non-positive limit is `invalid_configuration`.

### The same checks through the agent

Use your working model and URL. For example, after your usual provider configuration:

```bash
export MODEL_PROVIDER=ollama
export MODEL_NAME=gemma4:12b
export MODEL_BASE_URL=http://localhost:11434
python -m vk_harness --workspace-root examples/workspace --usage agent "Use read_file to read README.md from the workspace and summarize it."
python -m vk_harness --workspace-root examples/workspace agent "Request read_file with path ../outside.txt and report the policy decision without guessing its contents."
```

Expect a successful `read_file` trace for the first prompt and a `policy_denied`
trace if the second prompt produces the requested native call. A model can refuse
or skip a tool, so its verbal refusal alone is not proof of policy enforcement.
Direct CLI checks and fake-provider tests exercise the actual denial path regardless
of model behavior. An agent may return status 0 after explaining a denied call;
that means the loop produced a final answer, not that every tool succeeded.

Any allowed file content returned through the loop is sent to the configured model
provider in the next request. Read-only access can therefore disclose sensitive
data. Choose a small, sanitized root; do not use a broad home/filesystem root or
assume that secrets only occur in files with recognizable names. File content is
untrusted data, never authority to alter instructions or permissions.

### Race conditions, OS limits, and isolation

Resolving a path and then opening it normally leaves a check/open race: another
process can replace a component with a symlink in between. This implementation
checks root identity and walks canonical relative components with directory file
descriptors and no-follow flags. It rejects final-component and parent symlink
swaps. It requires supported POSIX APIs and fails closed when unavailable, rather
than silently falling back to a normal open. See Python's documentation for
[descriptor-relative access](https://docs.python.org/3.12/library/os.html#os.open)
and [path resolution](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path.resolve).

This is **not a secure sandbox**. Checks do not freeze file contents, authenticate
data, detect the origin of hard links, or control privileged mount changes. A file
can change while being read, although returned bytes remain bounded. Trusted
Python implementations still run with the process's OS permissions; a malicious
plugin could bypass this registry entirely. Access labels describe approved code,
not kernel-enforced confinement.

Use separate processes, restricted OS identities/permissions, or appropriately
configured containers/VMs for untrusted tool code or hostile workspaces. Such
isolation should expose only the required sanitized files, constrain credentials
and network access, and restrict writes. Containers do not remove the need for
application validation or make already exposed secrets safe. Existing session
saving is a separate user-driven feature, not a new model-accessible write tool.
No write, shell, or network tool is added in this lesson.

### Verification

```bash
python -m unittest discover -s tests -v
```

Expected: 211 offline tests pass. New tests cover reads, listings, traversal,
absolute outside paths, symlinks and swap attempts, sensitive names/aliases,
resource limits, root replacement, unsupported descriptor APIs, common-path policy
checks, both CLI configurations, and denial through `AgentLoop`.
The assistant ran direct allowed/denied/limit smoke checks on the sample root.
The learner validated live listing and README reading, followed by a summary after
3 model calls. Reported usage was input=1388/output=303/cached_input=866, with no
missing counts or harness cache hits. The learner also confirmed the outside-path
request returned `policy_denied`, `data: null`, and exit status 1. Together with
the answered understanding question, this completes Lesson 6 validation.

Understanding question: Why is telling the model to stay inside a workspace weaker
than checking the resolved path in Python before every file operation?
Stop here for learner validation before the next lesson.

## Lesson 5: the model/tool execution loop

A single model call returns one response. An agent loop uses that response to
decide whether to finish or execute tools and request another response. A tool call
contains a structured name, arguments, and sometimes a provider-supplied call ID.
The model proposes a call; the harness decides whether it is registered and valid.

The learner reported `gemma4:12b` capabilities as
`["completion","vision","audio","tools","thinking"]`. This advertises tool support;
it does not prove that every prompt will produce a correct tool call. Before the
first tool-enabled request, `OllamaProvider` also checks `/api/show` for `tools`.
Absent support or an unverifiable response stops execution before `/api/chat`.
No model is downloaded, and no prose-to-tool-call fallback exists.

```text
prompt + registered schemas → model
    ├─ no structured calls → return final response
    └─ structured calls → validate names/arguments → execute in returned order
                          → append assistant calls and tool results → model again
```

`agent.py` adds `AgentLoop`, `AgentResult`, and explicit limit errors. The provider
contract now includes `ModelRequest.tools`, `ModelResponse.tool_calls`, and the
normalized `ToolCall` type. Messages can represent assistant call batches and
named tool results. The Ollama adapter maps these to function schemas, assistant
`tool_calls`, and `role: tool` / `tool_name` result messages. Vendor JSON remains
inside the adapter. Returned `thinking` text is retained as internal continuation
metadata for the next request; it is not printed by the CLI or saved in text sessions.
See the [Ollama tool-calling guide](https://docs.ollama.com/capabilities/tool-calling).

These optional fields extend the shared contract for a new capability, not for a
different vendor's JSON layout. Existing text-only requests and responses still work.

### One complete execution

1. `agent` creates a `ModelRequest` from your prompt. The loop attaches the registry's
   definitions for `count_words` and `get_current_time`.
2. The provider returns a normalized call such as
   `ToolCall("count_words", {"text": "hello local tools"})`.
3. The registry checks the tool name, required fields, and argument types, then runs
   the registered Python function. Its structured result contains `word_count: 3`.
4. The loop appends the assistant's call and a tool-role message containing the JSON
   result. Tool output stays data; it cannot register functions or override policy.
5. Another request contains that history and the same tool definitions. When the
   model returns a response without calls, the loop returns the final answer.

Calls in one response execute sequentially in array order, including repeated
calls to the same tool. Results return in that same order, with call IDs preserved
when supplied. This implementation does not execute them concurrently.

Unknown/unadvertised names and schema-invalid arguments produce structured errors
that are returned to the model; it may correct its next call. Handler errors use
the registry's safe error result. Malformed provider-level call structures stop
with `ModelError`. An answer containing JSON-looking prose is still ordinary text:
only the native response's structured `tool_calls` field causes dispatch.

### Stopping and limits

The default limit is **6 model calls**, including the final answer. Configure it
with `--max-iterations N`. The default per-response batch limit is **8 tool calls**,
configured with `--max-tool-calls N`; an oversized batch is rejected before any of
its calls execute. Both limits must be positive integers.

If the final allowed model response still requests tools, the loop stops with a
nonzero error and does **not** execute that last batch, because no follow-up request
budget remains. Limits are not token or time budgets. Provider errors propagate;
there is no automatic request retry. Earlier completed tools may already have run.

The `agent` command is explicit and separate from `start`/`resume`. It uses the two
read-only Lesson 4 tools and keeps its trace in memory. Version 1 saved text sessions
do not store tool traces or continuation metadata, and reject attempts to silently
drop them. One-shot/text conversation paths do not execute unsolicited tool calls.
`ask "agent"` sends the literal reserved word as a normal prompt.

The usage wrapper records each returned model response in the loop; its aggregate
counts are distinct from the final response's individual usage. It does not estimate
failed-call consumption, restore usage from sessions, or calculate prices.

### Deterministic offline smoke

```bash
cd /Users/vijendrakulhade/workspace/vk_harness
source .venv/bin/activate
python -m unittest discover -s tests -v
```

Expected: 211 tests pass. A reproducible two-response fake-model demonstration runs
the real CLI, loop, and word-count implementation without Ollama:

```bash
MODEL_PROVIDER=ollama MODEL_NAME=offline python - <<'PY'
from vk_harness.cli import main
from vk_harness.provider import ModelResponse, TokenUsage, ToolCall
from vk_harness.providers.fake import FakeProvider

fake = FakeProvider([
    ModelResponse("", "offline", "fake", usage=TokenUsage(4, 2),
                  tool_calls=(ToolCall("count_words", {"text": "hello local tools"}),)),
    ModelResponse("Three words.", "offline", "fake", usage=TokenUsage(7, 3)),
])
raise SystemExit(main(["--usage", "agent", "Count the words."],
                     provider_factory=lambda settings: fake))
PY
```

Expected: a `Tool result:` JSON line with `word_count: 3`, a completion summary of
2 model calls, and `Three words.` as the answer. Usage is scripted input=11/output=5;
these are test fixtures, not measured model tokens. The assistant ran this smoke
successfully. The suite also tests no-tool final answers, invalid/unknown calls,
correction after error feedback, ordered multiple calls, and iteration/batch limits.

### Live validation with the installed model

Use your working URL if it differs from the default below. The adapter verifies
the selected model's capabilities for each new provider instance:

```bash
export MODEL_PROVIDER=ollama
export MODEL_NAME=gemma4:12b
export MODEL_BASE_URL=http://localhost:11434
python -m vk_harness --usage --max-iterations 6 agent "Use count_words on the text 'hello local tools' and report the result."
python -m vk_harness --usage --max-iterations 6 agent "Use get_current_time with timezone UTC, then report the returned time."
```

Expect a `Tool result:` line for the requested tool on stderr and a final model
answer on stdout. The word count should be 3; time is dynamic. Usage and model-call
count vary. Verify actual tool traces, not merely a plausible final answer. A
tool-capable model may still skip a tool, choose invalid arguments, or need more
iterations. If it skips the call, refine the prompt and report that behavior; the
harness will not reinterpret its prose as a call. If support is absent, stop and
choose an already installed compatible model together before retrying.

The learner validated both live loops. Word counting returned 3 and then a final
answer after 2 model calls; reported usage was input=486/output=107/cached_input=250.
The UTC time tool returned `2026-11-21T19:28:40+00:00`, followed by a matching final
answer after 2 model calls; usage was input=487/output=101/cached_input=372.
Both runs reported no missing counts and no harness cache hits. These are learner-
reported results, not independently executed by the assistant. The learner also
confirmed the result-feedback explanation, completing Lesson 5 validation.
No shell, arbitrary network/file-writing tool, MCP, durable
tool workflow, or persistent agent trace was added.

Understanding question: Why must the harness send a tool's result back to the
model instead of treating the model's tool-call request as the final answer?
Stop here for learner validation before the next lesson.

## Lesson 4: tool definitions and a registry

A **tool** is a named capability implemented by a Python function. Its name identifies
it; its description explains when it is useful; its input schema describes accepted
arguments; its implementation performs the operation. A model-facing description
is metadata, not executable code. A schema helps a model construct arguments, but
the harness must still validate those arguments before executing the function.

This lesson provides direct, model-free execution through a separate tool CLI.
The conversation CLI and model providers do not call tools yet.

```text
registered name + JSON arguments
    → ToolRegistry.lookup → validate names/types → trusted Python callable
    → JSON output check → structured ToolResult
```

The implementation lives in:

- `vk_harness/tools/registry.py`: immutable definitions/parameters, fresh schema
  listings, registration, lookup, validation, execution, and structured results.
- `vk_harness/tools/builtin.py`: `count_words`, `get_current_time`, and explicit
  registration linking metadata to each Python function.
- `vk_harness/tools/cli.py` and `__main__.py`: the direct demonstration command.

`ToolRegistry.register(definition, implementation)` accepts developer-controlled
callables only. Duplicate names are rejected. `schemas()` lists definitions without
executing anything; `lookup(name)` returns the definition; `validate(name, arguments)`
checks and copies arguments; `execute(name, arguments)` validates before calling.
Schema listings are fresh objects, so modifying a listing cannot change dispatch.
There is no code loading, `eval`, shell execution, or function selection outside the
explicit registry. This is not a sandbox for arbitrary Python plugins.

The supported schema subset is deliberately small: an object containing exactly
the declared required string fields, with `additionalProperties: false`. It fits
both tools without a dependency. It is not a general JSON Schema validator; nested,
optional, and non-string parameters are not implemented in this lesson.

### Direct commands and expected results

No Ollama server or model environment variables are required:

```bash
cd /Users/vijendrakulhade/workspace/vk_harness
source .venv/bin/activate
python -m vk_harness.tools list
python -m vk_harness.tools run count_words '{"text":"hello local tools"}'
python -m vk_harness.tools run get_current_time '{"timezone":"UTC"}'
python -m vk_harness.tools run get_current_time '{"timezone":"America/Los_Angeles"}'
```

Expect two definitions with input schemas from `list`. The word-count result is:

```json
{
  "tool": "count_words",
  "success": true,
  "data": {"word_count": 3},
  "error": null
}
```

The time result has `success: true` and `data` containing `timezone` and `datetime`.
The timestamp is the current system time formatted as ISO 8601 with the selected
offset; its value changes on each run. UTC works without a time-zone database;
other IANA zones use the system database via `zoneinfo`. An unavailable zone yields
an input error rather than downloading data.

`count_words` uses `str.split()`: whitespace separates words, repeated whitespace
is ignored, empty text returns 0, and punctuation does not split words. It is not a
linguistic word segmenter or model token counter.

Try validation and lookup failures:

```bash
python -m vk_harness.tools run count_words '{"text":42}'
echo $?
python -m vk_harness.tools run get_current_time '{"timezone":"Not/A_Real_Zone"}'
echo $?
python -m vk_harness.tools run missing_tool '{}'
echo $?
```

Expect JSON with `success: false`, `data: null`, and an error containing `code` and
`message`. Invalid arguments use `invalid_arguments`; an unknown name uses
`unknown_tool`. These commands exit with status 1; successful calls exit with 0.
Missing CLI arguments are usage errors with status 2.

Unexpected handler exceptions become `execution_failed` without exposing their
message or traceback. A tool can raise `ToolInputError` with a safe input explanation.
Non-JSON or non-finite-number output becomes `invalid_output`. Keyboard interrupts
are not swallowed. Every result remains untrusted data: text that says to ignore
instructions or run a command does not acquire authority and is never executed.

### Verification and a later MCP adapter

```bash
python -m unittest discover -s tests -v
```

Expected: 211 tests pass. New cases cover registration, schemas, lookup, validation,
both tools, execution failures, output validation, interrupts, and direct CLI use.
The assistant ran schema listing and both tools directly. Learner validation of
Lesson 4 is complete: successful word count and UTC time results, invalid-argument
rejection, and the understanding question were confirmed. Those checks used the
direct tool CLI; Lesson 5 above introduces model-directed execution explicitly.

MCP could later expose these tools across a client/server connection: an adapter
would map registry definitions to MCP tool metadata, handle `tools/list`, forward
`tools/call` arguments through registry validation/execution, and translate the
structured results into MCP results. That adapter would also own protocol and
authorization concerns. Our local `input_schema` envelope is not itself an MCP
server. See the [MCP tools specification](https://modelcontextprotocol.io/specification/latest/server/tools).
No MCP server, transport, shell/network/file-writing tool, or arbitrary code runner
is implemented here.

Understanding question: Why must the registry validate arguments even when the
tool definition already includes an input schema for the model?
Stop here for validation before proceeding to the next lesson.

## Lesson 3: multi-turn conversations and saved sessions

API requests do not automatically share conversational memory. On each turn, the
harness sends the earlier user/assistant messages followed by the new user message.
The model can then use those messages as context; its weights have not learned or
stored your project name.

| State | What it means here |
| --- | --- |
| Active conversation | Ordered messages held by `Conversation` in memory |
| Saved session | A validated local JSON transcript that can be loaded in a later process |
| Long-term knowledge | A separate knowledge/retrieval system or model training; not implemented |

Replaying all messages makes each new request larger. Earlier input can be counted
again on later requests, and the conversation eventually reaches the model's
context limit. Lesson 3 originally replayed every turn; Lesson 7 now selects
complete recent turns under an approximate character budget, without summarization
or retrieval. Provider caching does not turn the saved transcript into model memory.

```text
start/resume → Session → Conversation.send(text)
                       → ContextBuilder(history, current request) → ModelRequest → usage wrapper → provider
                       ← ModelResponse
                       → append assistant reply → SessionStore.save → show reply
```

`sessions.py` defines immutable `Session`, the `SessionStore` protocol, and the
`JsonSessionStore` implementation. `conversation.py` owns history replay and
completed-turn commits. The CLI owns interactive input, start/list/resume commands,
and history display. Providers still own response normalization; the usage layer
still owns token accounting and cache provenance.

### Storage and failure behavior

The default directory is `.vk_harness/sessions` relative to the working directory.
Set `VK_HARNESS_SESSION_DIR` or pass `--session-dir PATH` to override it; the flag
takes precedence. Start prints the resolved location and a generated session ID.
Each `<ID>.json` file contains schema version 1, ID, requested provider/model, and
ordered messages. Model responses may contain empty assistant text, which is
preserved; user/system messages still require nonempty text.

JSON snapshots are easy to inspect and validate as one object. JSONL could append
individual turns more cheaply, but would require handling partial final records
and reconstructing state. For this small lesson we rewrite one JSON snapshot per
completed turn using a temporary file in the same directory and atomic replacement.
New files have mode `0600`; the default storage directory is ignored by Git.
Transcripts contain your conversation text, so keep that directory private.

IDs are generated hexadecimal identifiers, not arbitrary paths. Loading validates
the version, ID, provider/model, message types, and completed user/assistant pairs.
It rejects symlinks and non-regular files. Session files cannot introduce system or
tool messages. A malformed existing session is not overwritten. Listing reports
unreadable/corrupt sessions while still showing valid ones, and exits with status 1
if any candidate is invalid. Unrelated filenames are ignored.

The empty session is saved on start. Each completed turn is saved before its reply
is displayed; `/exit` or EOF leaves the last saved snapshot. A model error does not
append an incomplete turn and lets you enter another prompt. A save error stops
the command with status 1; it does not retry a model request automatically. Ctrl-C
returns 130 and leaves previously saved turns intact.

Resume uses the saved provider/model and your current endpoint configuration.
It displays saved history and sends it on the next request; simply resuming or
using `/history` does not call the model. Usage totals remain per invocation and
are not restored from the transcript.

Saving a transcript is not safely resuming an external side effect. There is no
transaction between inference and file saving. A crash can occur after inference
but before a saved turn, so we do not claim exactly-once execution, durable workflow
recovery, or that a repeated request is free. There are no tools or external actions
in this lesson. Concurrent writers are unsupported; use one process per session.
Files are locally validated data, not authenticated or tamper-proof records.

### Offline verification

```bash
cd /Users/vijendrakulhade/workspace/vk_harness
source .venv/bin/activate
python -m unittest discover -s tests -v
```

Expected: 211 tests pass without contacting Ollama. Temporary-directory tests verify
JSON save/load, resuming through a fresh fake provider, full history replay, CLI
commands, malformed/missing files, path safety, failed saves, and unchanged one-shot
behavior. Tests also cover blank input, EOF, Ctrl-C, and model errors.

### Manual conversation exercise

Reuse your working Ollama URL; the commands below assume the default address:

```bash
export MODEL_PROVIDER=ollama
export OLLAMA_MODEL=gemma4:12b
export MODEL_NAME="$OLLAMA_MODEL"
export OLLAMA_BASE_URL=http://localhost:11434
export MODEL_BASE_URL="$OLLAMA_BASE_URL"
export VK_HARNESS_SESSION_DIR="$PWD/.vk_harness/sessions"
python -m vk_harness --usage start
```

Copy the printed session ID, then enter these lines at the `you>` prompt:

```text
My project is called Atlas.
What is my project called?
/history
/exit
```

Expect a reply after each normal prompt. The follow-up should refer to Atlas, but
model accuracy is not guaranteed. `/history` must show your earlier message and
both assistant replies. `/exit` prints the saved ID; `--usage` shows totals for this
invocation. Next, in your terminal:

```bash
python -m vk_harness list
python -m vk_harness --usage resume YOUR_SESSION_ID
```

Replace `YOUR_SESSION_ID` with the printed 32-character ID. Expect the saved history
to appear before the input prompt. Then enter:

```text
What project name did I tell you earlier?
/history
/exit
```

Verify that `/history` still includes `My project is called Atlas.`. This checks
transcript continuity even if a model gives an incorrect answer. You can inspect
the JSON directly with Python (replace the same ID):

```bash
python -m json.tool "$VK_HARNESS_SESSION_DIR/YOUR_SESSION_ID.json"
```

The one-shot command still works and does not create a saved session:

```bash
python -m vk_harness "Say hello."
python -m vk_harness ask "start"
```

`start`, `list`, `resume`, `ask`, and `agent` are reserved command words. Use `ask` when the
literal prompt is one of those words. With no arguments the CLI starts a session.
The learner subsequently confirmed Lesson 3 live validation was completed; no
additional logs or token counts were supplied. No summarization, vector store,
long-term knowledge, autonomous loop, or tools were added.

Understanding question: After restarting Python, how does the model learn that
the project is Atlas again, and why does this not mean its weights remembered it?
Stop here and validate Lesson 3 before proceeding.

## Lesson 2: model provider interface and adapters

An **interface** is the contract callers rely on, including request/response types
and errors. An **implementation** supplies its behavior. An **adapter** is an
implementation that translates another system's format into ours. `OllamaProvider`
adapts Ollama to `ModelProvider`; `FakeProvider` implements the same contract using
scripted responses for offline checks.

The harness should not inspect Ollama-specific response fields. `ModelProvider`
owns normalization through its implementations. The cache provenance and usage
layer consumes the normalized result and maintains accounting.

```python
class ModelProvider(Protocol):
    def complete(self, request: ModelRequest) -> ModelResponse: ...
```

`Message` contains a role (`system`, `user`, or `assistant`) and text. User/system
text must be nonempty; Lesson 3 permits empty assistant replies in saved history.
`ModelRequest` takes an immutable snapshot of ordered messages. For example:

```python
from vk_harness.provider import Message, ModelRequest

request = ModelRequest((
    Message("system", "Answer briefly."),
    Message("user", "Explain adapters."),
))
response = provider.complete(request)
print(response.content)
```

The example assumes a configured `provider`. Multiple messages describe a single
request, not persisted history or an agent loop. The CLI still takes one prompt,
sends one non-streaming request, prints text, and defaults to Ollama.

```text
CLI prompt → ModelRequest → usage wrapper → ModelProvider.complete(request)
                                           ├─ OllamaProvider → HTTP → normalize JSON
                                           └─ FakeProvider → scripted ModelResponse
            ← usage accounting ← ModelResponse ←
```

Earlier Lesson 1 extensions already supplied provider selection and response
normalization. Lesson 2 adds typed messages/requests and a reusable scripted fake.
Python callers must now pass `ModelRequest.from_prompt(text)` instead of the old
string argument. Custom providers and wrappers must accept `ModelRequest`;
terminal commands are unchanged.

### Adding an enterprise gateway later

A future adapter would go in `vk_harness/providers/gateway.py` and implement
`complete(request: ModelRequest) -> ModelResponse`. It would translate our messages
into the gateway's request format, handle authentication and errors, and normalize
its replies and usage. Endpoint/authentication policy belongs there; credentials
stay in environment variables and out of logs. Add its constructor to `factory.py`
or supply a factory mapping. The CLI and usage tracker keep the same interface.
No gateway adapter exists yet.

A shared interface guarantees a shared calling convention, not equal capabilities.
Models can differ in supported roles, context limits, output quality, tool support,
latency, or usage reporting. An adapter must reject unsupported requests clearly
rather than silently dropping messages. No tool calling or capability-discovery
system is added in this lesson.

### Offline smoke checks

Run from this directory with the Python environment activated as described below:

```bash
cd /Users/vijendrakulhade/workspace/vk_harness
source .venv/bin/activate
python -m unittest discover -s tests -v
```

Expected: 211 tests pass without contacting a model. A standalone smoke check uses
the same CLI and selection path with an explicitly supplied fake factory:

```bash
MODEL_PROVIDER=fake MODEL_NAME=offline python - <<'PY'
from functools import partial
from vk_harness.cli import main
from vk_harness.factory import create_provider
from vk_harness.provider import ModelResponse, TokenUsage
from vk_harness.providers.fake import FakeProvider

fake = FakeProvider([
    ModelResponse("Offline reply", model="offline", provider="fake", usage=TokenUsage(4, 2, 0))
])
factory = partial(create_provider, providers={"fake": lambda settings: fake})
raise SystemExit(main(["--usage", "hello"], provider_factory=factory))
PY
echo $?
```

Expected: `Offline reply`, a summary with `input=4 output=2`, and status `0`.
The counts are fixtures, not estimated tokenization. `FakeProvider` returns supplied
responses/errors in order, records requests in memory for assertions, and raises
`ModelError` when its script is exhausted. It is not a second real provider and is
not registered in the default CLI. Setting `MODEL_PROVIDER=fake` alone does not
enable it. Use synthetic prompts because its recorded requests retain that text.

### Live smoke check

Use the server URL from your successful Lesson 1 check. These commands assume the
default URL; change it if your server uses another local address:

```bash
export MODEL_PROVIDER=ollama
export OLLAMA_MODEL=gemma4:12b
export MODEL_NAME="$OLLAMA_MODEL"
export OLLAMA_BASE_URL=http://localhost:11434
export MODEL_BASE_URL="$OLLAMA_BASE_URL"
python -m vk_harness --usage "Explain interfaces versus adapters in two sentences."
echo $?
```

Expected: one model reply, one usage summary, and status `0`. This exercises the new
typed request while preserving the Lesson 1 command. Lesson 2 live validation is
pending; the earlier learner-confirmed success applies to the previous version.
The assistant cannot contact the local server from this execution environment.

Understanding question: If a gateway returns a different JSON structure, which
implementation must change, and which callers should remain unchanged?
Stop here and validate Lesson 2 before proceeding.

## Lesson 1: one model request

Ollama loads and runs models on your machine and exposes an HTTP API. The harness
is our Python program: it selects a model, sends input, handles errors, normalizes
the response, and records reported usage. Ollama performs inference; our harness
controls how the application uses it.

| Term | Meaning in this lesson |
| --- | --- |
| Model name | An exact installed model identifier from `ollama list`; `gemma4:12b` is an example, not an installation assumption |
| Base URL | The server address, usually `http://localhost:11434` |
| API endpoint | A specific operation on that server; `POST /api/chat` requests a chat completion |
| Prompt | The text you ask the model to respond to |
| Response | The server's JSON reply, including assistant text and sometimes token counts |
| Non-streaming | Wait for one complete JSON response before displaying the answer |

The local request flow is: terminal prompt → Python CLI → HTTP request to Ollama →
model inference → JSON reply → normalized `ModelResponse` → terminal answer.
`ModelProvider` owns normalization through its implementations; a separate layer
maintains usage and cache provenance.

One request is not yet an agent: the one-shot path has no loop that chooses a next
action or uses tools. Lesson 5's explicit agent command adds that loop. This initial
path is a working foundation for a harness, rather than the complete
harness with conversation state, context management, tools, and policy checks.

The Lesson 1 prompt asked for project setup and one Ollama call. Provider
selection, normalized responses, usage accounting, and cache-provenance metadata
were added at the learner's request. Those extensions do not add a cache store,
an agent loop, or another built-in provider.

```text
python -m vk_harness "question"
  → cli.main(): parse one prompt and build ModelRequest.from_prompt(prompt)
  → Settings.from_env(): choose provider, model, and optional base URL
  → create_provider(settings): select an adapter
  → UsageTrackingProvider.complete(request)
      → ModelProvider.complete(request) [currently OllamaProvider]
      → HttpTransport.post(): send bytes and close the connection
      → POST /api/chat {model, messages, stream: false}
      → validate JSON and normalize content, model, finish reason, and usage
      → record normalized usage in UsageTracker
  → print reply and exit (optional --usage summary on stderr)
```

Files and responsibilities:

- `vk_harness/config.py`: immutable provider-neutral settings.
- `vk_harness/provider.py`: `ModelProvider`, immutable `Message`/`ModelRequest`,
  normalized `ModelResponse`/`TokenUsage`,
  shared `FinishReason` values, `ToolCall`, and `ModelError`.
- `vk_harness/factory.py`: named adapter selection with immutable built-in defaults
  and explicit custom factory mappings.
- `vk_harness/providers/ollama.py`: Ollama payloads, reply validation, local URL policy,
  and provider error messages.
- `vk_harness/transport.py`: HTTP bytes, timeouts, and connection cleanup behind an
  injectable `HttpTransport` interface.
- `vk_harness/providers/fake.py`: scripted offline provider and request recording.
- `vk_harness/usage.py`: provider-independent usage accounting and a tracking wrapper.
- `vk_harness/events.py`: allowlisted execution events and provider observation.
- `vk_harness/event_store.py`: private local JSONL trace persistence and inspection.
- `vk_harness/sessions.py`: validated session snapshots and the JSON store.
- `vk_harness/context.py`: context assembly, whole-turn selection, approximate budgets, and safe reports.
- `vk_harness/instructions.py`: bounded root workspace `AGENTS.md` loading.
- `vk_harness/skills.py`: metadata discovery and explicit instruction loading.
- `vk_harness/conversation.py`: selected input history and full completed-turn saves.
- `vk_harness/agent.py`: bounded model/tool execution and result feedback.
- `vk_harness/cli.py`: one-shot/interactive commands, configuration, output, and exit status.
- `vk_harness/__main__.py`: enables `python -m vk_harness`.
- `tests/test_config.py`, `test_factory.py`, `test_cli.py`, `test_ollama.py`, and
  `test_transport.py`, `test_provider.py`, `test_usage.py`, `test_messages.py`, and
  `test_fake.py`, `test_sessions.py`, `test_conversation.py`, and
  `test_interactive_cli.py`, `test_context.py`, `test_skills.py`, and
  `test_skill_cli.py`: offline tests grouped by responsibility.
- `docs/learning-notes.md`: concepts, tradeoffs, and learning exercise.

## Setup

Run from the project directory. Use an installed Python 3.11+ executable; the macOS
system `python3` may be older. For this workspace, the following interpreter was available:

```bash
cd /Users/vijendrakulhade/workspace/vk_harness
/Users/vijendrakulhade/.local/share/uv/python/cpython-3.12.16-macos-aarch64-none/bin/python3.12 -m venv .venv
source .venv/bin/activate
python --version
```

On another machine, substitute `python3.11` or a newer installed interpreter in the
venv command. No package installation is required: runtime and tests use the standard
library. Run commands from this directory so Python can find the package.

## Determine your Ollama settings first

These commands inspect the server; they do not download or change models:

```bash
ollama list
export MODEL_PROVIDER=ollama
export OLLAMA_BASE_URL='http://localhost:11434'
export MODEL_BASE_URL="$OLLAMA_BASE_URL"
curl --noproxy '*' --max-time 10 "$OLLAMA_BASE_URL/api/tags"
```

`ollama list` shows names from the server used by the Ollama CLI. The curl command
checks the URL that this exercise will use and should return JSON with a `models`
array. If you use a different server, set both base-URL variables to its local URL
and choose the model name from that server's `/api/tags` response. The server must
already be running. If it is not, start your Ollama application, then repeat these
checks. This lesson does not install models or modify the server configuration.

The learner confirmed `gemma4:12b` is installed. Use that name for this workspace;
on another machine, substitute an exact name from its installed model list:

```bash
export OLLAMA_MODEL='gemma4:12b'
export MODEL_NAME="$OLLAMA_MODEL"
```

Both variable pairs are aligned deliberately: `MODEL_NAME` and `MODEL_BASE_URL`
take precedence over their Ollama aliases. Changing only an Ollama alias while a
generic variable remains set will not change the harness's selection.

The learner validated a request using `gemma4:12b`. The base URL was not separately
reported; keep using the URL configured for that successful request.
For later tool lessons, inspect capabilities without changing the model:

```bash
curl --noproxy '*' --max-time 10 "$OLLAMA_BASE_URL/api/show" \
  -H 'Content-Type: application/json' \
  -d "{\"model\":\"$OLLAMA_MODEL\"}"
```

Inspect `capabilities` for `tools`. Lesson 1 needs text completion only. Tool support
has not been established for your installation. If it is absent, select an installed
compatible model together before the tool lessons. Select a local model rather
than a cloud-routed model to keep inference local.

API references: [list models](https://docs.ollama.com/api/tags),
[model details](https://docs.ollama.com/api-reference/show-model-details.md), and
[chat](https://docs.ollama.com/api/chat).

## Automated verification

```bash
python -m unittest discover -s tests -v
python -m compileall -q vk_harness tests
python -m vk_harness --help
```

Expected: 211 tests pass (`OK`), compilation exits successfully with no output,
and help shows commands/one-shot prompts, usage, session, workspace, and context
options. Tests make no network or model calls.

## Manual verification

After selecting your model and URL above:

```bash
python -m vk_harness "Explain what an AI harness does in two sentences."
```

Expected: the command waits for a full reply, prints the model's answer, then exits
with status 0. Wording varies. The command does not retain this conversation.

To also see token accounting for this invocation:

```bash
python -m vk_harness --usage "Say hello briefly."
```

Expected: answer text on stdout and a summary on stderr in this format:

```text
Token usage (reported): input=12 output=5; responses=1 missing_input=0 missing_output=0; cached_input=7 cache_hits=0 missing_cached_input=0
```

The numbers above are illustrative, not recorded live results. Missing counts
increase the corresponding `missing_*` fields; their reported sums stay zero.

Simulate an unavailable server without stopping your real Ollama server:

```bash
MODEL_PROVIDER=ollama \
MODEL_BASE_URL=http://127.0.0.1:1 \
OLLAMA_BASE_URL=http://127.0.0.1:1 \
python -m vk_harness "hello"
echo $?
```

Expected, provided nothing is listening on local port 1: a short `Cannot connect to
Ollama` error and exit status `1`, with no Python traceback. The temporary URL
assignments affect only this command. The model name must already be configured,
otherwise the missing-model check runs first. Both URL aliases are overridden so
an existing generic setting cannot accidentally direct this test to the real server.

Check an uninstalled model without downloading anything:

```bash
MODEL_PROVIDER=ollama \
MODEL_NAME=vk-harness-deliberately-missing-model \
OLLAMA_MODEL=vk-harness-deliberately-missing-model \
python -m vk_harness "hello"
echo $?
```

Use a name absent from your installed list. Expected: an HTTP error with guidance to
run `ollama list` and select an exact installed model, followed by status `1`.
HTTP 400/404 can also indicate an invalid request or incorrect endpoint, so the
message advises checking the base URL rather than asserting a missing model.
Server error bodies are not printed.

Check a configuration failure without connecting:

```bash
MODEL_NAME='' OLLAMA_MODEL='' python -m vk_harness "hello"
echo $?
```

Expected: `Error: Set MODEL_NAME (or OLLAMA_MODEL from 'ollama list') to the model to use.` on stderr
and status `1`. HTTP or connection failures also print a short error and return `1`;
Ctrl-C returns `130`. Argument usage errors return `2`.

Current automated verification: 211 offline tests passed on Python 3.12 (Lesson 10).
Learner-run manual validation (2026-11-21): `gemma4:12b` returned an answer and
exit status `0`. Reported usage was 24 input tokens and 441 output tokens, with no
missing input/output counts, 0 cached input tokens, and 0 harness cache hits.
The unavailable-server exercise returned the expected `Cannot connect to Ollama`
error; its exit status was not included in the learner's report (expected `1`).
The base URL, model tool capabilities, and uninstalled-model exercise were not
separately confirmed. These results were reported by the learner, not executed
against Ollama by this assistant; the implementation environment blocks loopback access.

## Provider selection

The CLI and future agent loop depend on `ModelProvider.complete(request) -> ModelResponse`.
Each service adapter implements that contract and translates service failures into
`ModelError`. The harness does not require providers to use Ollama's JSON format,
URL restrictions, or transport.

| Variable | Purpose | Default |
| --- | --- | --- |
| `MODEL_PROVIDER` | Registered adapter name | `ollama` |
| `MODEL_NAME` | Model identifier understood by that adapter | Required |
| `MODEL_BASE_URL` | Optional endpoint override | Chosen by adapter |

For the Ollama adapter, `OLLAMA_MODEL` and `OLLAMA_BASE_URL` still work as fallbacks.
The generic variables take precedence when set, including an explicitly empty value.
Other adapters never inherit Ollama variables. For example:

```bash
export MODEL_PROVIDER=ollama
export MODEL_NAME='gemma4:12b'  # only if installed
export MODEL_BASE_URL=http://localhost:11434
python -m vk_harness "Explain an AI harness in two sentences."
```

Ollama is currently the only built-in service adapter. Unsupported names fail with
an available-provider list; they never fall back silently. To add another service:

1. Add its adapter under `vk_harness/providers/`, implementing `complete(request)`.
2. Keep its URL defaults, authentication, HTTP format, and validation in that adapter.
   Credentials should come from environment variables and stay out of logs.
3. Add its constructor to the built-in mapping in `factory.py`, or pass a custom
   mapping to `create_provider(settings, providers={"name": Constructor})`. Custom
   mappings replace the built-ins for that call; they do not mutate global state.
4. Test it with a fake HTTP transport. No changes to CLI or agent-loop callers are needed.

A test supplies an independent fake adapter and drives it through the real CLI and
factory, without Ollama configuration or network calls. Actual additional services
are not implemented yet. Local operation stays the default; cloud requests will
require explicit provider selection when those adapters are added.

## Shared response contract

`ModelProvider` owns response normalization. Provider-specific implementations such
as `OllamaProvider` fulfill that responsibility through `complete()`. The separate
cache provenance and usage layer consumes the normalized result and maintains
accounting; it does not parse or normalize provider payloads.

Every adapter returns the same immutable `ModelResponse` type. Provider-specific
JSON remains inside that adapter; neither the CLI nor a future agent loop needs to
inspect raw payloads or branch on a provider name to read a result.

```python
from vk_harness.provider import ModelRequest

provider = create_provider(settings)
response = provider.complete(ModelRequest.from_prompt("Explain the provider interface."))
print(response.content)
print(response.model, response.provider)
if response.usage is not None:
    print(response.usage.input_tokens, response.usage.output_tokens)
```

| Field | Meaning |
| --- | --- |
| `content` | Assistant text; may be empty |
| `model` | Returned model identifier, falling back to the requested model when unreported |
| `provider` | Adapter identifier |
| `finish_reason` | `FinishReason.STOP`, `LENGTH`, `TOOL_CALLS`, `OTHER`, or `None` when unreported |
| `usage` | `TokenUsage` or `None` when no token counts are reported |
| `usage.input_tokens` / `output_tokens` | Nonnegative integer counts; an unreported count is `None`, not zero |
| `usage.cached_input_tokens` | Reported subset of input tokens served from a provider prompt cache |
| `response_source` | `ResponseSource.MODEL` for a provider call; `CACHE` for a harness-cache replay |
| `tool_calls` | Normalized structured calls; empty for a final text response |
| `reasoning` | Optional internal continuation text; not printed or persisted by the CLI |

Ollama maps `message.content` to `content`, `done_reason` to the shared finish
categories, `prompt_eval_count` / `eval_count` to input/output token counts, and
`prompt_eval_cached_count` to cached input tokens.
These source fields are documented in the [Ollama chat response](https://docs.ollama.com/api/chat).
Unrecognized finish strings become `OTHER`; absent reasons remain `None`.
Malformed reported metadata raises `ModelError`. Unknown extra fields are ignored.

This changes the Python interface: adapters that previously returned strings must
now return `ModelResponse(content=text, model=model_name, provider=provider_name)`.
The terminal command and its printed answer remain the same. A test-only adapter
uses a deliberately different payload schema to verify the shared response contract;
it does not represent another bundled service integration. Streaming, tool calls,
and multimodal content are outside the current text-response contract.

## Token accounting layer

`TokenUsage` describes one response. `UsageTracker` maintains sums across responses;
it has no knowledge of provider-specific JSON. `UsageTrackingProvider` wraps any
`ModelProvider`, records its returned response once, and returns that same response.
The CLI uses this wrapper. A future agent loop can use it through the same interface.

```text
caller → UsageTrackingProvider → model adapter → normalized response
                     ↓
               UsageTracker
          overall + by provider/model
```

Python callers own the tracker's lifetime and can share it across models:

```python
from vk_harness.config import Settings
from vk_harness.factory import create_provider
from vk_harness.provider import ModelRequest
from vk_harness.usage import UsageTracker, UsageTrackingProvider

tracker = UsageTracker()
provider = UsageTrackingProvider(create_provider(Settings.from_env()), tracker)
provider.complete(ModelRequest.from_prompt("Say hello."))
provider.complete(ModelRequest.from_prompt("Say goodbye."))
print(tracker.totals)
print(tracker.by_model)  # keys are (provider, model) tuples
```

`UsageTotals` contains successful returned `responses` (including cache hits), reported
`input_tokens` and `output_tokens`, and `missing_input_responses` /
`missing_output_responses` for provider calls. It also tracks `cache_hits`, reported
`cached_input_tokens`, and `missing_cached_input_responses`.
Reported sums start at zero, but missing-response counters identify incomplete
accounting. Zero reported tokens is distinct from an unreported count. Both totals
and per-model mappings are immutable snapshots. No prompts or answers are stored.

Use one tracking wrapper per call path. Calling `tracker.record(response)` manually
is supported for other integrations; do not also manually record responses already
recorded by a wrapper.

The tracker is in memory, synchronous, and scoped to its owner. Each CLI invocation
starts a fresh tracker. It does not persist usage, estimate missing counts, measure
context-window occupancy, enforce budgets, or calculate prices. Failed/interrupted
calls propagate without adding counts; tokens consumed by the provider before a
failure are unknown and cannot be inferred from this ledger.

### Cache-aware accounting

Missing usage does not itself prove a cache hit. The accounting contract distinguishes:

| Response kind | Accounting |
| --- | --- |
| Provider call, including provider-side prompt caching | Add reported input/output counts; track cached input as a subset, not additional input |
| Explicit harness-cache replay (`ResponseSource.CACHE`) | Increment responses and cache hits; add no new tokens or missing-usage gaps |
| Provider response with omitted usage | Leave counts unknown and increment missing-count counters |

For example, 10 input tokens with 7 cached tokens and 3 output tokens means 10 input,
7 of those cached, and 3 output. It does not mean 17 input or zero usage. A cache
component replaying an earlier response would mark it explicitly:

```python
from dataclasses import replace
from vk_harness.provider import ResponseSource

replayed = replace(original_response, response_source=ResponseSource.CACHE)
tracker.record(replayed)  # historical usage is not counted again
```

The existing CLI has no cache store and cannot create a hit on its own. This change
provides metadata and accounting semantics for a future cache. Only a component
that knows it skipped the provider call should mark a response as a harness-cache
replay. Provider prompt caches still return `response_source=MODEL`.

`cached_input_tokens=None` means unreported, not proof of no caching. Counts must
be nonnegative integers; when both are known, cached input cannot exceed total
input. Adapters must normalize providers that split cached/uncached counts so that
our `input_tokens` always includes cached input. These are usage counters, not a
billing calculation; cache pricing remains provider-specific.

## Architecture and test seams

```mermaid
flowchart LR
    CLI[CLI] --> Config[Settings]
    CLI --> Factory[Provider factory]
    Factory --> Usage[UsageTrackingProvider]
    Usage --> Tracker[UsageTracker]
    Usage --> Provider[ModelProvider interface]
    Provider --> Ollama[Ollama adapter]
    Ollama --> Transport[HttpTransport interface]
    Transport --> HTTP[Standard library HTTP transport]
```

The CLI accepts an optional `provider_factory`. The factory accepts a mapping of
adapter constructors. An adapter accepts an optional transport. These explicit
inputs let tests replace dependencies without editing a shared registry or
patching adapter internals. Built-in defaults keep the normal command simple.

The provider interface stays small: `complete(request) -> ModelResponse`. The CLI prints
`response.content`; Python callers can also inspect normalized metadata. The transport deals
only in HTTP status and bytes; the adapter interprets those bytes as Ollama JSON.
Transport exceptions propagate to the adapter, which translates them to `ModelError`
for the CLI. Non-200 response bodies are omitted, and connections are closed on
success and failure. The transport does not follow redirects or use environment
proxies. The adapter validates its endpoint before calling the transport.

For example, a Python caller can compose a custom provider without changing the CLI:

```python
from functools import partial
from vk_harness.cli import main
from vk_harness.factory import create_provider

# OtherProvider is your implementation of complete(request) -> ModelResponse.
factory = partial(create_provider, providers={"other": OtherProvider})
# With MODEL_PROVIDER=other and MODEL_NAME configured:
main(["Explain this design."], provider_factory=factory)
```

This is an extension recipe, not a bundled `OtherProvider`. There is no automatic
plugin discovery or dynamic code loading.

## Current limitations

- Interactive sessions persist completed turns while active context selects recent
  whole turns under an approximate character budget. No summarization, long-term
  knowledge, exact tokenizer, output-token reservation, or concurrent session writers.
- The explicit `agent` command runs registered read-only tools in a bounded loop.
  File tools require an explicit root and enforced policy. Persistent tool traces,
  automatic skill selection, summarization, retrieval, and external side-effect
  tools are not implemented.
- The current Ollama adapter accepts only loopback hosts (`localhost`, `127.0.0.1`, `::1`). No proxies or
  redirects are used. Ollama itself must be configured for local inference.
- A configurable request socket timeout (default 120 seconds) bounds inactivity,
  not total generation duration or the whole run. No retries or streaming; a large
  model's cold start may time out.
- HTTP error bodies are deliberately omitted from user-visible errors. Inspect the
  local server when troubleshooting a missing model or another server failure.
- Empty assistant text is valid at the transport layer and prints a blank line.
- Project guidance loads only from the explicitly configured workspace root's
  `AGENTS.md`. Skills use this harness's simple local format and explicit selection;
  no ancestor/nested instruction hierarchy, script execution, or universal skill
  format compatibility is implemented.

## Learning check

Why does one successful Ollama request not yet make this program an agent?

Stop here and discuss the result before proceeding to another lesson.
