# Lesson 13: a local MCP server

Yoke is the MCP **host**: it owns model routing, context, permissions, UI, and storage.
Its **client** connects to an MCP **server**, discovers capabilities, and invokes
approved operations. The server owns its tool implementations. MCP standardizes
that conversation; it does not grant permissions or turn a process into a sandbox.

Discovery asks which tools exist and what their schemas are. Invocation actually
runs a tool. Learning a name through discovery must not authorize its execution.
An MCP tool is executable behavior exposed over the protocol. A Yoke skill is
selected guidance text placed into context; it does not install a tool or grant
permissions. Neither server descriptions nor skill instructions are trusted policy.

This lesson uses the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
2.3.0 and its documented [stdio client](https://py.sdk.modelcontextprotocol.io/client/transports/#stdio).
The optional dependency is pinned in `pyproject.toml`; its transitive dependencies
are resolved by pip. The base package remains free of third-party runtime dependencies.
No SDK transport or protocol implementation was re-created in Yoke.

## Ownership and flow

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent and model
    participant R as Yoke registry
    participant P as Local policy and inspector
    participant C as MCP SDK client
    participant S as Bundled stdio server
    U->>A: Ask for project information
    A->>R: mcp_project_lookup_project_info(topic)
    R->>R: Validate registered name and arguments
    R->>P: Authorize tool and source access
    P-->>R: Allow or deny with fixed reason
    R->>C: Invoke only after permission
    C->>S: lookup_project_info(topic)
    S-->>C: Tool result or error
    C-->>R: Validated text result
    R->>P: Inspect result before feedback
    R-->>A: Normalized ToolResult
    A-->>U: Inspected final response
```

Before the agent runs, the host explicitly reads an operator MCP configuration,
checks source permission, connects, and discovers the server's tool. Yoke accepts
only `lookup_project_info` with the supported string `topic` input contract. It
registers that tool as `mcp_project_lookup_project_info` using trusted local metadata,
not arbitrary names/descriptions returned by a server. Discovery cannot register
additional tools or introduce write capabilities. Duplicate, missing, or malformed
contracts fail without partially registering tools.

The registry owns name/schema validation and its existing allowlist. Lesson 12 policy
independently owns source and tool permissions. The MCP adapter rechecks those
permissions, inspects arguments, translates the request, and validates/inspects the
result. Existing result projection, model egress checks, output inspection, and
session behavior remain in use. Models never call the SDK directly or choose a
process executable. Gateway authentication still cannot authorize a local tool.

## Installation and explicit configuration

In the activated project virtual environment:

```bash
python -m pip install -e '.[mcp]'
python -m examples.mcp_demo
python -m examples.mcp_demo --deny
```

Only the official client library is installed. The demonstration launches the
read-only server written in [mcp_server.py](../src/yoke/integrations/mcp/server.py). It serves three
static synthetic topics: `overview`, `architecture`, and `privacy`. It performs no
filesystem reads, writes, network access, or arbitrary command execution.

[The MCP configuration](../examples/mcp_config.json) is:

```json
{"server":"project","connect_timeout":5,"call_timeout":5}
```

This lesson deliberately supports exactly one bundled local server. Unknown fields,
server names, executable commands, URLs, symlinks, oversized files, and invalid
positive finite timeout values are refused. Configuration is explicit; it is never
discovered from repository text. No third-party server is downloaded or launched.
Changing to another server requires a separately reviewed and authorized integration.

Discovery grants no tool permission. The [example local policy](../examples/mcp_policy.json)
explicitly allows the namespaced tool while keeping remote model access denied:

```json
{"label":"internal","remote_labels":[],"tools":["mcp_project_lookup_project_info"],"inspection_action":"deny"}
```

For an optional live Ollama run, select an already installed model, then run:

```bash
export MODEL_PROVIDER=ollama
export MODEL_NAME=YOUR_INSTALLED_MODEL
python -m yoke --policy-file examples/mcp_policy.json --mcp-config examples/mcp_config.json --trace --debug-policy agent "Use mcp_project_lookup_project_info with topic overview, then summarize the result."
```

Interactive mode requires `start --tools` (or `resume ID --tools`) with the same
explicit configuration and current compatible policy. Resume only validates saved
tool definitions; historical calls are not re-executed. Run the command from the
checkout or pass absolute paths to the operator configuration files. The bundled
server itself works from other directories once Yoke is installed.

## Local process, timeouts, and errors

The SDK launches a local child with stdio; this is not a remote HTTP MCP connection.
Yoke uses the current Python executable with `-I -m yoke.integrations.mcp.server`, so the
working directory and `PYTHONPATH` do not select an untrusted replacement module.
The SDK supplies a minimal environment; Yoke passes no gateway credentials or extra
environment variables to the child. Local processes still possess OS user permissions:
application policy is not filesystem/network process isolation.

The synchronous harness creates a fresh SDK session for discovery and for each
invocation. There is no retained process, background worker, retry, automatic
fallback, or shared state across calls. The SDK closes and reaps the child when the
operation ends. Connection and operation use separate elapsed-time timeouts; SDK
shutdown has its own bounded cleanup and may extend the observed return time.
Existing runner deadlines remain cooperative and are checked before/after tools;
the adapter does not forcibly interrupt arbitrary trusted Python tool handlers.
Async callers must use a worker thread rather than calling this sync bridge on their
running event loop.

The adapter accepts at most 16 discovered tools/blocks and 64 KiB of decoded payload,
rejects pagination, and supports text results only. That byte check occurs after SDK
decoding; it is not a transport-level memory cap against a hostile process. The
single bundled server avoids opening a generic untrusted-server boundary here.
Schemas, annotations, resource links, or instructions in results grant no access.
Server `readOnlyHint` is descriptive metadata; trusted implementation and policy
supply the actual boundary.

Errors use safe fixed codes:

| Code | Meaning |
| --- | --- |
| `mcp_dependency` | Optional SDK is not installed |
| `mcp_unavailable` | The local server cannot connect or exits unexpectedly |
| `mcp_timeout` | Connection/discovery/invocation exceeded its timeout |
| `mcp_response` | Unsupported or malformed contract/result |
| `mcp_tool_error` | Server reported a failed invocation |
| `unknown_tool` | Name was not registered; no invocation |
| `policy_denied` | Registry or source/tool policy denied invocation |

Registry execution events identify the trusted namespaced tool and fixed outcome
code. Lesson 12 audit records contain operation, decision, reason, and policy version,
not arguments, results, paths, credentials, exception messages, or server stderr.
Raw child stderr and SDK stdio parser diagnostics are suppressed; don't enable
unsanitized dependency debug logging. The adapter temporarily suppresses that parser
logger for its synchronous operation and restores it afterward.

## Offline exercise and privacy failure scenario

The demos use a scripted model and the actual bundled stdio server, without any
network/model service. Success reports two scripted model calls and a successful
tool lookup. With `--deny`, discovery succeeds, the invocation result is
`policy_denied`, and the scripted model explains the denial. Both agent turns finish
normally: a denied tool result is recoverable feedback, not inherently a failed turn.
Inspect the trace ID using:

```bash
python -m yoke --event-dir .yoke/lesson13-demo/events events TRACE_ID
```

Privacy failure scenario: an MCP server could return secrets or instructions to
read another file. Result inspection must run before feedback, and independent
workspace/model-egress permissions still apply. A clean detector result or read-only
annotation cannot authorize access. This example accepts only fixed static topics;
no server-provided URL, resource link, executable, or filesystem path is followed.
Sessions may store inspected tool outcomes, while audit events stay content-free.
Lesson 12's detector limits, plaintext storage, backup exposure, and retention gaps
still apply.

Offline tests cover discovery, invocation, unknown tools, both policy layers,
unavailable server, malformed responses, connection/call timeouts, real stdio,
CLI/agent feedback, and sanitized trace contents. No production Jira, remote MCP,
enterprise authentication, OS sandbox, or live model integration is claimed.
Stop here for learner validation. Understanding check: why doesn't successful MCP
tool discovery mean the agent is permitted to invoke that tool?
