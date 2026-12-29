# Project memory

Memory is optional. Install `yoke[mem-base]` from a package index that hosts both
Yoke and mem-base. Development checkouts can use the local installation workflow
in [CONTRIBUTING.md](../CONTRIBUTING.md). Installing the extra starts no services.

## Local PostgreSQL

Docker Compose and an extraction model plus an embedding model are required.
Yoke does not install Docker or download models automatically. Select models
already installed in Ollama, for example the following if available.

```sh
python -m pip install 'yoke[mem-base]'
yoke memory init --local --llm-model mistral:latest \
  --embedder-model nomic-embed-text:latest --dimensions 768
yoke memory doctor
yoke memory enable --workspace-root .
```

The default extraction model is `llama3.2` and the default embedding model is
`nomic-embed-text`. Initialization validates the chosen models and dimensions.
Use `--llm-url` and `--embedder-url` for nondefault endpoints. Model downloads and
inference hardware are managed separately from the database.

Local setup uses a pinned pgvector/PostgreSQL 17 image, a loopback port (55432 by
default) and a persistent Docker volume. Change the port with `--port` at first
initialization. Repeating initialization with identical settings retains data.
Changing a profile's settings requires a new profile via `--profile NAME`.

```sh
yoke memory status
yoke memory stop
yoke memory start
```

Stop preserves the database volume. Yoke's local role owns this dedicated database.
Do not expose its port beyond localhost or use its credentials for unrelated data.

## External PostgreSQL

An administrator must install pgvector and enable the `vector` extension in the
target database. The application needs connection access, schema CREATE and
TEMP privileges, plus ownership or appropriate SELECT/INSERT/UPDATE/DELETE and
index creation rights for its memory collection. Use a dedicated database/role.

Supply the connection URL through `YOKE_MEMORY_DATABASE_URL`, using your secret
manager or shell environment. Do not commit credentials. Connection URLs can
include PostgreSQL TLS options such as `sslmode=verify-full` and `sslrootcert`.

External storage and remote model endpoints follow Yoke's existing remote-egress
policy. Supply an operator-reviewed policy file. For internal tutorial data, the
following policy allows internal remote processing.

```json
{"label":"internal","remote_labels":["internal"]}
```

```sh
yoke memory init --external --profile external \
  --llm-model mistral:latest --embedder-model nomic-embed-text:latest \
  --policy-file /path/to/reviewed-policy.json
yoke memory doctor --profile external --policy-file /path/to/reviewed-policy.json
yoke memory enable --profile external --workspace-root .
```

External mode requires no Docker and refuses local start/stop operations. It
never silently switches to a local database. Continue supplying the policy for
model and memory commands that use remote destinations.

For OpenAI-compatible model endpoints, use `--llm-provider openai_compatible`
and/or `--embedder-provider openai_compatible` with their URL and model flags.
Supply `YOKE_MEMORY_API_KEY` at runtime. Extraction and embeddings have independent
configuration from the main conversation model.

## Extract a saved session

Extraction runs only when explicitly requested. It can persist, merge, rewrite
or delete inferred facts immediately. Yoke reports the mutations returned by
mem-base afterward. There is no second approval step after persistence.

```sh
yoke memory extract --session SESSION_ID --session-dir .yoke/sessions
```

In an enabled interactive session, enter `/memory extract`. Yoke submits the
current completed snapshot without replaying its tool calls.

Each request contains `latest_exchange` with the newest completed user/assistant
exchange and `previous_context` with every earlier completed exchange in order.
Both sections are eligible for extraction. Only original user messages and final
assistant answers are included. Reasoning, tool output, system guidance and
injected retrieval are excluded. Assistant answers can contain mistakes, so
inspect the inferred facts before relying on them.

An empty session is rejected. The default serialized extraction ceiling is 64,000
characters. Use `--max-extraction-chars` for a larger session within the model's
context capacity. This is a character bound and does not guarantee token fit.
Oversized sessions are rejected without silent truncation or summarization.

## Inspect, correct and forget

```sh
yoke memory list --limit 20
yoke memory search 'testing framework'
yoke memory show RECORD_ID
yoke memory update RECORD_ID 'This project uses pytest.'
yoke memory forget RECORD_ID
```

Commands apply to the selected workspace's bound project. Other projects cannot
access its facts through Yoke. A saved session is explicitly selected extraction
input, with no automatic claim of workspace ownership. Database credentials are
the backend trust boundary for clients outside Yoke.

Forgetting removes active backend records after confirmed deletion. Original
session files and backups remain. Explicitly extracting the same retained session
again can recreate a forgotten fact. Yoke does not promise source suppression.

A timeout after dispatch can leave a write outcome unknown. Inspect the operation
receipt and backend before submitting again. Yoke does not retry mutations
implicitly and does not promise exactly-once extraction.

## Recall and private state

Enabled projects automatically search once per normal turn. Up to five results
and 2,000 serialized characters are considered, within the remaining context
budget after mandatory content and selected conversation history. Memory text is
untrusted evidence and grants no tool permissions. Search queries are sent to
the embedding provider and database. Retrieved facts retain available source
references, which can be incomplete after provider merges.

Expected memory outages produce a diagnostic and allow ordinary conversation to
continue without recalled facts. Run `memory doctor` to check the database,
extraction model and embedding model separately. Time limits are cooperative.
An SDK call can overrun them until its own I/O timeout or completion.

Private state defaults to `~/.yoke/memory`. Set `YOKE_MEMORY_HOME` to an isolated
private directory for tests. State uses versioned JSON, mode 0700 directories,
mode 0600 files and atomic replacement on supported platforms. It contains local
credentials, stable workspace bindings and content-free mutation receipts.

A per-profile writer lock prevents overlapping local mutations. If a process
crashes, inspect pending receipts and verify no writer remains before manually
removing a stale `locks/PROFILE.json`. Do not infer that an interrupted remote
write failed. Unsupported state versions are rejected without overwriting.

```sh
yoke memory disable --workspace-root .
```

Disabling memory preserves stored facts, receipts and database volumes. Moving a
workspace does not automatically transfer its binding. Backend/profile migration
is explicit and is outside V1.

## Provider extension boundary

Yoke's memory records and `MemoryBackend` protocol use standard-library types.
`MemBaseAdapter` translates that contract to the SDK. A host can supply another
provider through `create_memory_backend(..., adapters=...)`; context assembly and
session persistence keep the same interfaces. The V1 CLI selects mem-base.
Another CLI provider needs its own configuration translator and factory wiring.
There is no implicit plugin discovery or provider fallback.

See the [verification record](memory-verification.md) for observed live-model limits.
