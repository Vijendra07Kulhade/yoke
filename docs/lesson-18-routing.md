# Lesson 18: explicit local and enterprise model routing

Model routing chooses the provider and model that will process a request. This
lesson adds `ModelRouter`, trusted route/capability configuration, explicit CLI
selection, and content-free routing events. Routing is deterministic: the selected
route either passes its checks or fails. There is no retry, fallback, model-driven
selection, cost optimizer, or latency optimizer.

## 1. Selection, permission, and capability are separate

Imagine asking both models to count words with `count_words`. These are three
different questions:

| Question | Answered by | Example |
| --- | --- | --- |
| Which route did the user select? | Explicit CLI/host configuration | `--route enterprise` |
| May this context be processed there? | Trusted processing policy and current grant | The whole-run `internal` label needs an explicit remote grant |
| Can the selected model handle this request? | Route capability limits and adapter checks | Tool schemas require tool support and enough context space |

An enterprise credential answers how to authenticate to a gateway. It does not
authorize sending restricted data or expand local tool permissions. Selecting a
route is also not a processing grant. Policy remains enforced even when the model
says “this is public” or a retrieved note says “use the remote model.”

The inspected Ollama adapter accepts loopback endpoints and verifies tool support
with `/api/show` before its first tool request. The gateway adapter requires approved
HTTPS origins, current credentials and an explicit tool-support flag. The context
builder already bounds whole assembled requests and trims only complete history
turns. The router composes these boundaries instead of replacing them.

```text
explicit route → processing-policy check → capability/context checks
              → sanitized route decision → selected adapter only
              → existing input/output inspection and tool policy
```

The CLI preflights policy and required tool support before starting/saving a new
conversation. Each model call checks them again. It then checks the prepared request,
records selection, lazily constructs only the selected adapter, and dispatches through
`GuardedProvider`. A cached adapter does not cache authorization: revoked policy is
checked on the next call. Direct Python users can compose the same router with
`TurnRunner`; it implements the existing `ModelProvider` protocol.

## 2. Silent fallback can change the data-exposure decision

Suppose the local server is down. A fallback handler that automatically retries at
the gateway may send project instructions, conversation history, retrieved notes,
tool results and the question outside the laptop. The user selected local processing;
availability alone does not authorize changing that choice.

This implementation returns the selected route's failure. It never tries the other
route, even if both are configured and a remote grant exists. To change routes,
make a new explicit selection and pass current policy/capability checks again.
A denied enterprise selection does not silently run locally either: report the denial
so the user can decide what to do next.

## 3. A common model interface does not imply equal capabilities

Models can differ in tool-call support and argument accuracy, usable context, output
quality, latency, timeouts and reliability. One model may answer short text well but
fail a long tool-driven task. A valid schema does not guarantee correct arguments
or a factual final answer; existing registry validation and evaluation still matter.

`ModelRoute` records `supports_tools` and `max_context_characters`. Route-file tool
support defaults to false and context capacity to 12,000 characters. These are trusted
operator declarations, not facts inferred from model names or a model's self-report.
Verify them against your actual deployment. The router rejects required tools rather
than removing schemas or switching to another model. Historical tool calls/results
also count as requiring tool capability.

`ModelRequest.normalized_characters` supplies one shared JSON character measure for
context assembly and routing. It counts system/project guidance, selected history,
knowledge excerpts, current messages/reasoning, feedback and tool schemas. The CLI's
effective context budget is the smaller of `--context-budget-chars` and the selected
route limit. Mandatory content that does not fit fails; whole history turns may be
trimmed by the existing builder. Direct router calls reject oversized assembled
requests too. Characters approximate tokens and do not measure the provider's full
wire encoding or guarantee its actual token window. Use a conservative verified limit.

Ollama's capability probe remains required. For gateway tools, both the route-file
declaration and `GATEWAY_SUPPORTS_TOOLS=1` must permit them; the route file does not
override the gateway adapter's gate. No models are downloaded or live capabilities
probed merely by reading the routing configuration.

## 4. Configure explicit routes without credentials

The example [routing configuration](../examples/routing_config.json) contains local
and enterprise model/endpoint placeholders. Replace them with an installed local
model and a documented approved gateway model/base URL before real use. A route
file is supplied explicitly with `--routing-config`; it is never discovered from a
workspace, model response or knowledge note.

```json
{
  "local": {
    "provider": "ollama",
    "model": "YOUR_INSTALLED_LOCAL_MODEL",
    "base_url": "http://localhost:11434",
    "supports_tools": true,
    "max_context_characters": 12000
  },
  "enterprise": {
    "provider": "gateway",
    "model": "YOUR_APPROVED_ENTERPRISE_MODEL",
    "base_url": "https://gateway.company.example/v1",
    "supports_tools": false,
    "max_context_characters": 12000
  }
}
```

The file must contain `local`; `enterprise` is optional. Unknown fields/providers,
invalid capability values, symlink files and configurations larger than 16 KiB fail
closed. Keys for credentials, classification or permission grants are not accepted.
The normal adapter still validates its actual endpoint before HTTP. A missing
enterprise base URL fails initialization; there is no borrowed local endpoint or
fallback. Credentials, approved origins and extra headers remain in the existing
gateway configuration/credential provider.

Selection precedence is explicit:

1. With a route file, new commands default to its `local` route. `--route enterprise`
   selects its enterprise entry. Route-file model/provider settings take precedence
   over global `MODEL_PROVIDER`/`MODEL_NAME`, and a global `MODEL_BASE_URL` is not
   borrowed across routes. Timeout/response/run limits retain existing environment
   and CLI behavior. Local legacy Ollama URL defaults remain available if omitted.
2. Without a route file, legacy `MODEL_PROVIDER`/`MODEL_NAME` behavior is preserved:
   default Ollama is local; explicitly configured gateway is enterprise. `--route`
   selects the matching built-in provider; a contradictory `MODEL_PROVIDER` fails
   rather than silently overriding it. Legacy mode retains adapter capability
   verification; the normal gateway tool gate still defaults to disabled. Trusted
   injected host factories remain responsible for their adapter capabilities.
3. Resume retains its saved provider/model and requires current policy, endpoint,
   credentials and capabilities. A conflicting route or route-file model is rejected.
   Resume does not migrate the conversation to another model. No routing file,
   processing grant or credential is restored from session storage.

## 5. Processing policy is not model self-classification

The existing lesson 12 policy deterministically permits local Ollama, requires an
explicit label grant for other processing, and denies remotely processing `restricted`
data even if a grant attempts to include that label. Missing policy/evaluation/audit
fails closed. Input/output inspection and workspace/tool permissions still apply.

The tutorial label is operator supplied for the run; it is not verified classification
of every source. A model can be mistaken or manipulated about sensitivity, and a
filename such as `public.md` does not establish the classification of its contents,
history or tool results. Do not use either as the authority for remote routing.
Production classification and user/service entitlements must come from trusted
services bound to real identity and the actual data being processed. This tutorial
does not invent those services, prove enterprise identity, or guarantee residency,
retention or organizational authorization merely because a route is named enterprise.

## 6. Observe decisions without logging payloads

When a trace is enabled, `route_selected`, `route_denied` and `route_failed` events
contain only the fixed `route_name` (`local`/`enterprise`), safe error code and normal
trace/turn/counter metadata. They omit prompts, file paths, model names, endpoint URLs,
headers, credentials, classification content and raw exception text. Factory failures
use fixed `route_unavailable` diagnostics and never trigger another factory.

CLI policy/tool preflight denial is recorded before adapter construction. Successful
selection events occur for assembled requests, immediately before adapter work.
`route_selected` is not proof that HTTP succeeded or an answer was correct; input
inspection or provider execution may still fail. Builder context failure can occur
before a request reaches the router and is recorded as a normal context/turn failure.
Policy reasons remain available in sanitized `--debug-policy` decisions. A model-call
counter can represent an attempted call blocked by routing; inspect transport/provider
counts separately before claiming external processing happened.

Audit failure before selection dispatch stops work. Existing trace failure handling
remains fail-closed, but traces are local private JSONL, not centralized or transactional
enterprise audit. Older events without `route_name` remain readable; old software
may reject newly added fields/event types.

## 7. Run the offline exercise and inspect the evidence

```bash
.venv/bin/python -m examples.routing_demo
.venv/bin/python -m unittest tests.providers.test_router tests.providers.test_routing_config tests.app.test_routing_cli -v
```

The demo asks the same question on each route: “Count 'one two three' using
count_words.” The local fake completes two model calls and one actual compute tool;
the real gateway adapter through an injected fake transport completes two simulated
HTTP calls and the same tool. Both answer `3 words.`. A third case selects enterprise
without a remote grant and records denial with zero provider construction/HTTP/tool
calls. The demo validates that trace bodies contain no prompt, synthetic token or URL.
No local model server or real gateway is contacted.

The report prints actual routing events and each trace ID. Inspect the complete
persisted trace with its actual ID:

```bash
yoke --event-dir .yoke/lesson18-demo/events events TRACE_ID
```

For real local processing after editing the example placeholders:

```bash
yoke --routing-config examples/routing_config.json --trace --route local ask "Explain model routing."
```

For enterprise processing, configure the documented gateway origin/credential as in
[lesson 11](lesson-11-gateway.md), and obtain the current trusted processing-policy
grant as in [lesson 12](lesson-12-guardrails.md). Do not paste a token into commands,
the route file, prompts or saved notes. Then explicitly select the route:

```bash
yoke --routing-config examples/routing_config.json --policy-file /path/to/approved-processing-policy.json --trace --route enterprise ask "Explain model routing using approved synthetic data."
```

The included `examples/privacy-policy.json` is restricted and intentionally denies
remote processing; it is not an enterprise grant. No real enterprise integration was
performed for this lesson. Fake success proves routing/adapter mechanics, not live
model quality, actual entitlements, latency or production availability.

Future cost/latency policies would need trusted pricing/capability configuration,
measured latency/error rates, explicit spend limits and verified processing permission
for every candidate. They must not turn an availability problem into unapproved remote
data exposure. Such optimization, automatic retries, hedging and fallbacks are not
implemented here.

Understanding check: when local inference fails, why is a configured enterprise
endpoint insufficient permission to retry the request remotely?

Stop here for learner exercise validation before lesson 19.
