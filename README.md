# Yoke

Yoke is a local, provider-independent AI agent harness for Python 3.11+.
It supports Ollama, an explicitly configured gateway adapter, read-only tools, bounded context,
private conversation storage, and optional metadata-only execution traces.
The base runtime uses the Python standard library; local MCP support is an optional extra.

## Repository layout

Implementation lives in `src/yoke/`, grouped into `app`, `core`, `runtime`,
`context`, `security`, `storage`, `observability`, `providers`, `tools`,
`integrations`, and `tasks`. Tests mirror those areas in `tests/`; runnable demos
live in `examples/`. See the [package map](docs/architecture.md#package-map) for
responsibilities and [import migration](docs/migrations.md#package-organization).

For code changes, start with `app/cli.py` for command composition,
`app/arguments.py` for options, and `app/terminal.py` for terminal interaction.
The agent loop lives in `runtime/runner.py`; Ollama request/response translation
lives in `providers/ollama.py` behind the shared `ModelProvider` interface.

## Quick start

Run from the project root with a Python 3.11+ environment:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m yoke --help
```

To use the `yoke` command from other projects, install it once in that environment:

```bash
python -m pip install -e .
cd /path/to/your/project
yoke start --tools --workspace-root .
```

In a new terminal, activate Yoke's environment using its absolute path before running
the command. Editable installation uses the original source directory, so that
directory must remain accessible; updates to its code do not require reinstalling.

Select an already installed local Ollama model; Yoke does not download models:

```bash
export MODEL_PROVIDER=ollama
export MODEL_NAME=YOUR_INSTALLED_MODEL
python -m yoke ask "Explain what an agent harness does."
python -m yoke agent --workspace-root examples/workspace "Inspect README.md and explain this project."
python -m yoke start
python -m yoke resume SESSION_ID
python -m yoke start --tools --workspace-root examples/workspace
python -m yoke resume SESSION_ID --tools --workspace-root examples/workspace
python -m yoke --trace agent "Count 'one two three' using count_words."
python -m yoke events TRACE_ID
```

`YOUR_INSTALLED_MODEL` is a placeholder; use an exact name from `ollama list`.
The Ollama adapter accepts loopback endpoints only. Use `MODEL_BASE_URL` to override
its default `http://localhost:11434` endpoint.

`SESSION_ID` and `TRACE_ID` are placeholders printed by their respective commands.
Interactive sessions save completed turns; `/history` displays them and `/exit`
leaves the prompt. Tool mode is explicit and persisted tool histories require it
on resume. File tools always need a current workspace root. Full tool payloads
are displayed only with `--show-tool-output`; private snapshots can contain them.

## Architecture and limits

One `TurnRunner` handles text and tool turns. Provider adapters normalize responses;
the registry validates arguments and enforces policy; context assembly selects
whole historical turns and bounds tool feedback; `Conversation` saves completed
turns. Metadata-only event traces remain separate from private transcripts.

Known truncated responses are returned as partial output and never committed as
completed turns. One-shot truncation exits with status 3; incomplete event inspection
exits with 4 while preserving valid JSONL on stdout. Other failures exit with 1,
argument usage errors with 2, and cancellation with 130.

| Limit | Default | CLI override |
| --- | --- | --- |
| Active normalized context | 12,000 characters | `--context-budget-chars` |
| Model calls per turn | 6 | `--max-iterations` |
| Tool calls per batch | 8 | `--max-tool-calls` |
| Source file size | 65,536 bytes | `--max-file-bytes` |
| File page | 100 lines | Tool arguments `start_line` / `max_lines` |
| HTTP response body | 4 MiB | `--max-response-bytes` |
| Socket inactivity | 120 seconds | `--request-timeout` |
| Cooperative turn time | 300 seconds | `--run-timeout` |
| Saved session size | 8 MiB | Python store configuration |

Characters approximate tokens. Deadlines stop new work at checks and reject late
answers; they do not forcibly interrupt arbitrary Python handlers. Tools are trusted
Python, with application-level workspace policy rather than OS isolation. There
are no automatic retries, write/shell tools, or in-progress workflow checkpoints.

Model-facing tool feedback is rebalanced across batches as the active turn grows;
file excerpts may shrink, with explicit truncation metadata. Original tool outcomes
remain intact. If instructions, tool-call arguments, or assistant continuation alone
exceed the budget, restart with a larger limit, for example:

```bash
yoke start --tools --workspace-root . --context-budget-chars 32000
```

## State and configuration

New stores use `.yoke/sessions` and `.yoke/events`. Existing `.vk_harness` stores
remain accessible automatically when no corresponding new store exists. No data is
moved or rewritten by the rename. Explicit `--session-dir` and `--event-dir` win.
`YOKE_SESSION_DIR`, `YOKE_EVENT_DIR`, and `YOKE_WORKSPACE_ROOT` replace the former
`VK_HARNESS_*` names, which remain supported as fallbacks. New names take precedence.
Both state directory names are excluded from workspace file tools.

The Python package is now `yoke`; update old `vk_harness` imports and commands.
The enclosing checkout directory need not have the same name as the Python package.
After installation, the `yoke` console command invokes the same CLI.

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
The revised [lesson 11 guide](docs/lesson-11-gateway.md) explains the sample contract,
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
See [lesson notes](docs/learning-notes.md) for the API subset, trust boundaries, and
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
[lesson 12 guide](docs/lesson-12-guardrails.md) for policy configuration, every
inspection boundary, prompt-injection exercises, storage/retention limits, and
production gaps. Identity and classification are tutorial configuration, not SSO.

## Lesson 13: local MCP tools

Install `python -m pip install -e '.[mcp]'`, then run `python -m examples.mcp_demo`.
The [lesson 13 guide](docs/lesson-13-mcp.md) covers explicit configuration, the
bundled read-only server, policy enforcement, and the `--deny` exercise.

## Lesson 14: pluggable task tracking

Run `.venv/bin/python -m examples.tasks_demo` for the in-memory task/link/resume
exercise. See [lesson 14](docs/lesson-14-tasks.md) for approval rules and the adapter
factory for Beads, Jira, or another tracker. Concrete integrations are deferred.

## Development and evaluation

```bash
python -m pip install -r requirements-dev.txt -e '.[mcp]'
python -m ruff check src tests examples
python -m ruff format --check src tests examples
python -m mypy src/yoke
python -m unittest discover -s tests -v
python -m compileall -q src tests examples
python -m examples.evaluate_harness --scripted
```

The scripted evaluation checks mechanics without network access. For an opt-in
live evaluation using your configured installed model:

```bash
python -m examples.evaluate_harness --output-dir .yoke/evaluations-live
```

See [evaluation details](docs/evaluation.md) for the five tasks, private report
format, and verification limits. Live model quality has not been validated here.

- [Implementation progress](tasks/todo.md)
- [Specifications and capability map](spec/capability-map.md)
- [Architecture](docs/architecture.md)
- [Migration guide](docs/migrations.md)
- [Domain glossary](GLOSSARY.md)
- [Original learning exercises](docs/lessons/README.md)
- [Learning notes](docs/learning-notes.md)
- [Integrated evaluation guide](docs/lesson-10-evaluation.md) (historical baseline)

The runtime preserves the original single-writer and synchronous execution model.
