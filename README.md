# Yoke

A local, provider-independent AI agent harness for Python 3.11+. Chat with an
Ollama model, inspect project files with bounded read-only tools, and resume saved
conversations. The base installation has no third-party runtime dependencies.

## Install

From a downloaded or cloned checkout:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install .
yoke --help
```

Alternatively, use `pipx install .` for an isolated CLI installation. A shared wheel
can be installed with `python -m pip install /path/to/yoke-0.1.0-py3-none-any.whl`.
Keep the virtual environment active when using Yoke; pipx handles this automatically.
No PyPI release is required by these instructions.

## Run

Start Ollama and select an already installed model. Use an exact name from
`ollama list`; Yoke does not download models.

```bash
export MODEL_PROVIDER=ollama
export MODEL_NAME=YOUR_INSTALLED_MODEL
yoke ask "Explain what an agent harness does."
yoke start
```

In an interactive session, `/history` shows completed turns and `/exit` quits.
Yoke prints a session ID; use `yoke resume SESSION_ID` to continue later.

To inspect a project, explicitly enable tools and choose its directory:

```bash
yoke start --tools --workspace-root /path/to/your/project
```

Use `yoke --help` for options. Optional MCP support is available with
`python -m pip install '.[mcp]'` from a checkout.

## Data and limits

Sessions and execution traces are stored under `.yoke/` in the current directory.
Saved conversations can contain private text and tool results. Existing
`.vk_harness/` stores remain readable as a compatibility fallback. Explicit
`--session-dir` and `--event-dir` settings override those defaults.

Ollama connections are local by default. An explicitly configured gateway can send
selected context to a remote service; see the [gateway guide](docs/lesson-11-gateway.md)
and [privacy guide](docs/lesson-12-guardrails.md) before enabling it.

Yoke is experimental. Tools run with your account's permissions; workspace policy
is not an operating-system sandbox. Execution is synchronous, sessions support one
writer, and deadlines are cooperative. There are no automatic retries, streaming,
or model-callable write/shell tools. Controlled edits use a separate approval flow.

## Learn more

- [Learning walkthroughs and offline demos](docs/lessons/README.md)
- [Complete harness guide](docs/end-to-end-harness.md)
- [Architecture and module map](docs/architecture.md)
- [Evaluation and performance KPIs](docs/evaluation.md)
- [Configuration and import migrations](docs/migrations.md)
- [Contributing, package builds and releases](CONTRIBUTING.md)
- [Security reporting](SECURITY.md)

Implementation lives in `src/yoke/`; `tests/` mirrors it. Examples and documentation
are development resources and are not installed with the CLI. Local state, caches
and agent configuration are excluded from release artifacts.

Licensed under the [MIT License](LICENSE).

Optional project memory is available through `yoke[mem-base]`, with Docker-managed
PostgreSQL or an external database. Extraction runs only on explicit request.
See [memory setup and operations](docs/memory.md).
