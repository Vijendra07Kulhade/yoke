# Lesson 11: enterprise LLM gateway adapter

This lesson uses a documented sample contract and an offline fake service. Your
organization's gateway protocol has not been supplied or validated. For real
integration, provide a non-sensitive documentation link or sanitized request/response
contract, including authentication, required headers, tools, and error schemas.
Never paste a credential into chat.

## Concepts and extension points

A **model** is the selected inference capability, identified by `MODEL_NAME`.
A **provider adapter** translates Yoke's common requests and responses to an API.
A **gateway** is a service between the client and model infrastructure; it may route
requests and enforce identity, model entitlements, quotas, and organizational rules.
Those server controls require configuration and verification in the real service.

**Authentication** establishes which identity a credential represents.
**Authorization** determines what that identity may do, such as use a particular model
or tenant. HTTP 401 indicates an authentication problem; HTTP 403 indicates denied
permission. Renewing a valid token does not necessarily fix missing authorization.

An API key is an issued secret, often long lived. Bearer describes how a credential
is presented: anyone possessing it can use it. A bearer credential may contain an
API key or a short-lived access token. Short-lived tokens reduce their exposure
window but require an issuer and renewal process. Yoke does not implement an identity
provider, decode JWT claims, or automatically refresh/retry a rejected credential.

[`ModelProvider`](../src/yoke/contracts.py) exposes `complete(ModelRequest, context=...)`
and returns `ModelResponse`. [`OllamaProvider`](../src/yoke/providers/ollama.py) translates
the local `/api/chat` format. [`GatewayProvider`](../src/yoke/providers/gateway.py) implements
the same contract for the sample remote format. The factory selects one explicitly;
the runner handles normalized messages, calls, finish reasons, and usage. Keeping
vendor JSON in adapters lets the tool loop stay independent of service dialects.

```mermaid
sequenceDiagram
    participant R as Runner
    participant P as GatewayProvider
    participant C as CredentialProvider
    participant T as HTTP transport
    participant G as Gateway
    R->>P: ModelRequest + deadline
    P->>P: Check capability; serialize sample contract
    P->>C: get() for this request
    C-->>P: BearerCredential + optional expiry
    P->>P: Check expiry/deadline; prepare headers
    P->>T: POST approved HTTPS endpoint
    T->>G: Request + Authorization header
    G-->>T: Response or denial
    T-->>P: Bounded HTTP response
    P-->>R: ModelResponse or classified error
    R->>R: Apply local policy before any tool execution
```

The actual gateway must enforce its own authentication and authorization. A model's
tool call is untrusted input. Even after gateway success, `read_file` must pass the
workspace boundary and sensitive-path checks. Gateway access grants no filesystem
permission. Privacy failure example: a custom diagnostic header may contain a tenant
secret; dumping raw headers could expose it. Yoke's diagnostic view masks every header
value. It is not a general secret scanner for arbitrary prompts or tool output.

## Sample wire contract

Yoke appends `/chat/completions` to the configured base URL, preserving its API prefix.
It sends JSON with `Content-Type: application/json` and `Authorization: Bearer ...`.
For example, the non-sensitive text request body is:

```json
{"model":"demo-model","messages":[{"role":"user","content":"Hello"}],"stream":false,"n":1}
```

A successful sample response is:

```json
{"model":"demo-model","choices":[{"index":0,"message":{"role":"assistant","content":"Hello!"},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":3}}
```

When tools are explicitly enabled, requests include `tools` entries with
`type: "function"`, name, description, and JSON Schema parameters. Responses may contain:

```json
{"choices":[{"message":{"role":"assistant","content":null,"tool_calls":[{"id":"demo-call-1","type":"function","function":{"name":"count_words","arguments":"{\"text\":\"one two three\"}"}}]},"finish_reason":"tool_calls"}]}
```

Arguments must be a JSON **string** encoding an object; call IDs are required and
unique within the batch. The adapter converts calls to Yoke contracts and converts
tool feedback back to `role: "tool"` with the matching `tool_call_id`. Usage is optional;
missing counts remain unknown. A `length` finish reason remains truncation and prevents
tool execution. Responses are bounded by the existing transport limits.

| Compatibility area | Supported sample behavior | Verify with the real service |
| --- | --- | --- |
| API | Non-streaming Chat Completions, one choice, text | Path, version, request/response envelopes |
| Tools | Function schemas, JSON-string arguments, call IDs | Model capability and exact wire format |
| Streaming | Disabled with `stream: false` | Whether non-streaming requests are accepted |
| Headers | Bearer authorization and validated extra fields | Required tenant/version headers and auth scheme |
| Errors | Safe status classification; bodies withheld | Service status semantics and request diagnostics |
| Identity | Injected credential supplier; optional expiry | Issuer, scopes, renewal, tenant/model entitlements |

This subset is not a compatibility claim for every OpenAI-compatible service. Other
wire formats belong in another adapter or an explicitly documented extension.

## Configuration and credentials

Use the environment setup in the [README](../README.md#lesson-11-enterprise-llm-gateway-adapter)
for a manual real-service test. `MODEL_PROVIDER=ollama` remains the default;
`MODEL_PROVIDER=gateway` must be explicit. `MODEL_NAME` selects the model;
`MODEL_BASE_URL` selects the API base; `MODEL_REQUEST_TIMEOUT` sets the request timeout.
`GATEWAY_ALLOWED_ORIGINS` is an exact HTTPS-origin allowlist. There is no fallback.

Optional custom headers use a JSON object, for example:

```bash
export GATEWAY_HEADERS_JSON='{"X-Tenant-ID":"approved-synthetic-tenant"}'
```

Headers are limited to 16 fields and 16,384 total name/value characters. Names use
letters, digits, and hyphens and start with a letter. Values use printable ASCII;
CR/LF, duplicate names ignoring case, and transport/authentication overrides such as
`Authorization`, `Host`, and `Content-Length` are rejected. Configure secrets through
approved local tooling; do not commit them or include them in command history.

[`CredentialProvider`](../src/yoke/security/credentials.py) supplies `get() -> BearerCredential`.
`EnvironmentCredentialProvider` reads the current `GATEWAY_API_KEY` each request.
An external credential provider can acquire or renew a token before returning it;
the adapter checks any trusted expiry metadata before HTTP. Updating the parent
shell does not change a running process's environment. The old explicit
`GatewayConfig(api_key=...)` Python interface remains a static credential snapshot.

For Python integration, separate configuration from credential acquisition:

```python
from yoke.app.config import Settings
from yoke.security.credentials import EnvironmentCredentialProvider
from yoke.providers.gateway import GatewayProvider
from yoke.providers.gateway_config import GatewayConfig

provider = GatewayProvider(
    Settings("approved-model", "https://gateway.example.invalid/v1", "gateway"),
    config=GatewayConfig(
        ("https://gateway.example.invalid",), headers={"X-Tenant-ID": "synthetic"}
    ),
    credentials=EnvironmentCredentialProvider(),
)
```

`FakeCredentialProvider` takes a sequence of `BearerCredential` objects, returns each
in order, and repeats the last. Tests use it to simulate rotation and expiry without
an issuer. Credential/config representations hide secret values;
`provider.redacted_headers` exposes header names with all values replaced by
`[REDACTED]`. Events contain fixed error codes rather than raw headers or service bodies.

## Offline exercise

Run from the checkout using the activated virtual environment (or `.venv/bin/python`):

```bash
python -m examples.gateway_demo --show-redacted-headers
python -m examples.gateway_demo --scenario unauthorized
python -m examples.gateway_demo --scenario forbidden
python -m examples.gateway_demo --scenario expired
python -m examples.gateway_demo --scenario rate-limit
python -m examples.gateway_demo --scenario malformed
python -m examples.gateway_demo --scenario timeout
```

These inject a fake transport and fake credentials; they never contact a gateway.

| Scenario | Expected result | HTTP attempts |
| --- | --- | --- |
| success | `3 words.`, two model calls, one real compute tool; exit 0 | 2 |
| unauthorized | `gateway_unauthorized`; exit 1 | 1 |
| forbidden | `gateway_forbidden`; exit 1 | 1 |
| expired | `gateway_credentials`; exit 1, rejected locally | 0 |
| rate-limit | `gateway_rate_limited`; exit 1 | 1 |
| malformed | `gateway_response`; exit 1 | 1 |
| timeout | `request_timeout`; exit 1 | 1 |

Failures execute no tools and are not retried. Each run prints a trace ID; inspect it
with `python -m yoke --event-dir .yoke/lesson11-demo/events events TRACE_ID`.
Compare 401, 403, and local expiry. Confirm diagnostics contain no synthetic token
or tenant value, including when `--show-redacted-headers` is selected.

## Real integration checklist and optional live test

1. Obtain the documented protocol: exact base/path, model IDs, required headers,
   authentication scheme, request/response JSON, tool support, and error semantics.
2. Have administrators verify identity issuance, least-privilege scopes, model/tenant
   permissions, token expiry/renewal, quotas, and routing. These are service controls.
3. Confirm approved destinations, TLS trust, egress/data rules, service retention,
   audit facilities, and whether a proxy or mTLS is required. The current transport
   does not supply custom CA, proxy, or mTLS configuration.
4. Set the documented endpoint/model/origins using README instructions. Enter a
   scoped credential silently in the terminal; do not paste it into chat or source.
5. With tools disabled, optionally send a non-sensitive greeting using
   `python -m yoke --trace --usage ask "Reply with a short greeting."`.
   Confirm answer, available usage, and sanitized local events against service logs.
6. Only after confirming model/tool support, enable `GATEWAY_SUPPORTS_TOOLS=1` and
   run the README's compute-only word-count exercise. Verify call IDs and feedback.
7. In an approved test environment, verify denied permissions and expired credentials
   using test identities. Do not deliberately disrupt production accounts.

No live service test has been performed here. The new offline behavior is verified;
organization-specific compatibility and infrastructure enforcement remain pending.
Stop here for learner validation before lesson 12. Understanding check: why might
a 403 require changing a model entitlement rather than renewing a credential?
