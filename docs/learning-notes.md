> Lessons 1–10 preserve the pre-Yoke tutorial history, including their original
> package names, counts, and limitations. Lesson 11 at the end describes the current
> gateway adapter. See [the Yoke README](../README.md) for operational commands.

# Learning notes

## Responsibility ownership

Learner clarification: `ModelProvider` owns response normalization. Its concrete
provider implementations translate external payloads into the shared `ModelResponse`.
The separate cache provenance and usage layer consumes that normalized response,
distinguishes provider calls from explicit cache replays, and maintains token totals.
HTTP transport owns request delivery and connection cleanup. The CLI presents results.

The cache-serving component marks replay provenance before accounting. The current
implementation supports that metadata and accounting rule; a cache store remains
unimplemented. No additional normalization layer or caller-side payload parsing is needed.

## Lesson 1 — a provider boundary

### Concepts

A harness is ordinary application code surrounding a model. The model is a text generator; the harness will eventually decide when to ask it for text and whether
requested actions are allowed. This lesson builds only the model request boundary.

An adapter converts between two interfaces. `OllamaProvider.complete()` accepts a
Python string, constructs Ollama's JSON request, sends it, validates the response,
and returns a normalized `ModelResponse`. Keeping those steps together prevents HTTP details spreading
into the future agent loop.

A `Protocol` describes the methods a provider must offer. It uses structural typing:
another class can satisfy `ModelProvider` by implementing `complete`, without
inheriting from it. The protocol helps type checkers and readers; it is not runtime
validation. The CLI's fake-provider test demonstrates the boundary.

### How the code was developed

1. Inspected the existing directory; it contained prompts/configuration only.
2. Chose the smallest first component from the curriculum: one model request.
3. Wrote tests for the public behavior first. They initially failed because the
   package did not exist.
4. Added immutable `Settings`, the provider contract and adapter, then CLI wiring.
5. Verified the suite against fake HTTP connections and a fake provider, without
   contacting Ollama or installing/downloading any model.

### Module interaction

`__main__ → cli.main → Settings.from_env → create_provider → ModelProvider.complete → text`

The CLI owns argument parsing and presentation. Settings own provider-neutral configuration validation.
The selected adapter owns service-specific validation, JSON/HTTP and model failure translation. Later the agent loop can
depend on `ModelProvider`, while session storage and tools remain separate components.
Those later modules do not exist yet.

### Decisions and tradeoffs

- Standard-library `http.client` and `unittest` keep the first lesson dependency-free.
  A dedicated HTTP library can be introduced later if its convenience earns the cost.
- `stream: false` gives one JSON response rather than many partial responses; it is
  easier to understand and test, at the cost of waiting before seeing any answer.
- The Ollama adapter has a documented local URL default; the model has no default. An explicit
  model avoids silently guessing what is installed. Environment variables keep
  machine-specific choices out of source code; `.env` files are not auto-loaded.
- In the Ollama adapter, loopback-only URLs, no proxies, and no redirect following keep requests local.
  A cloud-routed model hosted through local Ollama still requires care in model selection.
- A finite socket timeout prevents an indefinitely silent connection; it is not
  a deadline on the entire request. No retries obscure the first failure.
- `ModelError` lets the CLI report provider failures without exposing raw server
  bodies or tracebacks. Invalid user configuration raises `ValueError`.
- A small factory maps provider names to adapter constructors. No dynamic plugin
  discovery, generic message hierarchy, or tool schema is needed for this lesson.
  `complete(prompt) -> ModelResponse` intentionally fits only today's behavior.

### Verification and open questions

47 offline tests passed on Python 3.12. They cover the HTTP contract, configuration,
invalid payloads, connection/timeout failures, HTTP status handling, and CLI behavior.
Live generation has not been manually validated. The installed model name, actual
server URL, and tool capability are still for the learner to verify using the README.

Learner clarification: the harness must support other model providers, not only Ollama.

Response and implementation: the core contract now lives separately from adapters.
The CLI uses a provider factory rather than constructing Ollama directly. Generic
`MODEL_PROVIDER`, `MODEL_NAME`, and `MODEL_BASE_URL` settings select an adapter;
Ollama variables remain compatible fallbacks only for Ollama. Loopback URL policy
belongs to that adapter, rather than constraining every future provider. An offline
test selects another adapter through the actual factory and CLI. This proves the
extension path; it does not claim that another real service adapter exists yet.

Learning question: Why can the HTTP adapter change without forcing a later agent
loop to know about `/api/chat`? Trace where configuration, input, output, and failures
cross the boundary. Discuss this before starting the next lesson.


### Architecture refinement within Lesson 1

The learner requested a clearer architecture. A useful module hides complexity
behind a small interface. The provider interface hides model-specific details;
inside an HTTP adapter, the transport interface hides connection management.

The call flow is now:

`CLI → settings → provider factory → adapter.complete → transport.post → reply text`

Responsibilities are explicit:

- The CLI handles arguments, output, and exit codes. An optional factory input lets
  callers substitute provider construction.
- The factory selects a constructor from immutable built-in defaults or an explicit
  custom mapping. Custom mappings replace the defaults for one call; no global
  registration is required.
- Settings parse environment variables and preserve Ollama's legacy aliases. URL
  restrictions remain specific to the Ollama adapter.
- The adapter validates its URL once, constructs Ollama's request, translates
  transport failures, and validates the JSON reply. Private helpers name URL policy
  and response parsing without expanding the adapter's public interface.
- The transport sends HTTP bytes and closes the connection in `finally`. It returns
  status and bytes, omits non-200 bodies, and does not interpret model JSON. Its
  documented exception contract lets adapters translate failures consistently.

This separation adds one transport module and two small data/interface types, but
avoids a general plugin framework or another application service that would only
forward a call. It earns its cost through independently replaceable HTTP behavior
and focused connection-cleanup tests. A later provider can reuse this transport
when its HTTP behavior fits, or supply another implementation.

Tests are grouped by configuration, factory, CLI, Ollama adapter, and transport.
The original regression cases remain, with new cases for isolated custom factories,
an injected fake transport, HTTPS request construction, redirect handling, and
cleanup after a failed read. Automated verification remains offline. Live model
requests have not been manually validated.

Learning question: If another provider returns a different JSON response, which
module should interpret it, and which existing modules can stay unchanged?


### A shared interface for responses from different providers

Learner clarification: the provider interface must also handle differences in
response formats. Selecting interchangeable adapters was only part of that design.
Returning a string lost useful response metadata.

`ModelProvider.complete(prompt)` now returns an immutable `ModelResponse` with
`content`, `model`, `provider`, `finish_reason`, and optional `TokenUsage`. Each
adapter validates its external payload and translates it into this response. The
core types know nothing about Ollama's field names. The CLI consumes only
`response.content`, so its visible output remains unchanged.

Ollama maps its message content, model identifier, finish reason, and evaluation
counts into these shared fields. A different provider can map a different payload
into the same fields. The contract test exercises the real Ollama adapter using a
fake HTTP transport alongside a test-only adapter with a different payload schema.
Both return the same response type and normalized semantics.

Missing metadata stays `None`; an unreported token count is not the same as a
reported zero. Shared finish categories are `stop`, `length`, and `other`; missing
reasons remain `None`. This deliberately sacrifices provider-specific finish strings
so callers do not have to interpret them. Raw payloads stay inside adapters. The
response model is limited to synchronous text completions for this lesson.

Existing custom adapters must change their return value from a string to
`ModelResponse`. No automatic string fallback hides an outdated adapter. The
request interface remains one prompt, and provider failures still raise `ModelError`.

Verification: 27 offline tests pass, covering normalized metadata, missing and
partial usage, zero counts, invalid counts/metadata, unknown finish reasons,
response immutability, and the cross-provider response contract. Live requests
remain unverified.

Learning question: Why should a caller read `response.usage.input_tokens` instead
of checking for Ollama's `prompt_eval_count` in a raw dictionary?


### Maintaining counts across requests

Learner clarification: a separate layer must maintain token counts. The adapter's
`TokenUsage` describes one response; it should not also own totals for the harness.

Added `usage.py` with three types:

- `UsageTotals`: an immutable summary of reported input/output tokens, successful
  response count, and the number of responses missing each token count.
- `UsageTracker`: maintains overall totals and per-provider/model totals. Its owner
  decides how long it lives; separate instances do not share state. Read access
  returns immutable snapshots.
- `UsageTrackingProvider`: implements the existing `ModelProvider` interface by
  wrapping another provider, recording each returned response once, and returning
  it unchanged. Multiple providers can share one tracker.

Call flow:

`CLI → tracking provider → adapter → normalized response → record usage → print text`

The tracker depends only on `ModelResponse.usage`, never Ollama's field names or
raw payloads. This keeps accounting consistent across providers. It stores no prompt
or response content. It sums only reported counts and separately records missing
counts, so a partial sum is not presented as a complete total. Reported zero is
valid and does not count as missing. Failures propagate without invented counts;
provider consumption before a failure remains unknown.

The CLI creates a tracker per invocation. `--usage` prints its summary on stderr;
stdout remains answer text. Python callers can retain a tracker across multiple
calls or models. Persistence, context-window token estimation, budgets, prices,
and concurrency are separate later concerns and are not implemented here.

Verification: 36 offline tests pass. New tests cover accumulation across requests
and models, missing/zero counts, independent trackers, shared accounting, snapshot
immutability, response identity, failure propagation, and CLI usage summaries.
No live generation has been manually validated.

Learning question: If one of three responses omits output-token usage, why must
we show the missing-output count alongside the reported output-token sum?


### Cache hits and omitted usage

Learner observation: cached responses may omit usage. Omitted counts alone cannot
establish whether caching happened, so the response now carries explicit provenance.

`ResponseSource.MODEL` means a provider was called, even if its internal prompt
cache helped. `ResponseSource.CACHE` means a harness-cache replay skipped that call.
No cache store has been implemented; this is the response/accounting contract for one.

`TokenUsage.cached_input_tokens` captures provider-reported cached input as a subset
of total input. Counts are validated as nonnegative integers, and cached input must
not exceed input when both are reported. Ollama maps `prompt_eval_cached_count`
from its documented chat response. Missing cache metrics remain unknown, not zero.

The tracker treats these paths differently:

- Provider calls add reported token counts and any missing-count gaps. Cached input
  is tracked separately without adding it a second time to input tokens.
- Harness-cache replays increment `responses` and `cache_hits`, but add no new token
  counts or missing-usage gaps. Any historical usage retained on the response is
  deliberately ignored for new consumption.
- A provider response without usage still counts as unknown usage, because missing
  metadata is not evidence that no tokens were consumed.

The CLI usage summary exposes cached-input counts, replay hits, and missing cached
counts. It still does not estimate prices or assume provider-side caching is free.
The overall and per-model accounting use the same rules.

Verification: 45 offline tests pass, including cache replay without double counting,
cache replay without usage, provider cached-input subsets, cached-only metadata,
invalid cached counts, and cache-aware CLI output. Live generation and cache behavior
have not been manually validated against a service.

Learning question: Why does a provider prompt-cache hit still count reported input
tokens, while a harness-cache replay does not add the original usage again?


### 2026-11-21 — closing the Lesson 1 audit gaps

The learner asked to address the audit findings and provide validation instructions.
Added the missing beginner definitions (Ollama versus the harness, model identifier,
base URL, API endpoint, prompt, response, and non-streaming behavior). One model
request is a harness foundation; it is not an agent loop. Reordered README setup
and first-call exercises before advanced architecture material, and corrected the
statement that the current lesson prompt describes the entire curriculum.

HTTP 400/404 messages now advise checking the endpoint and choosing an exact
installed name from `ollama list`. They mention `MODEL_NAME` precedence over the
Ollama alias. These statuses do not prove a missing model, so the message does not
make that claim. Raw server error bodies remain omitted. Tests were written first,
failed on the missing guidance, then passed with the change.

Added manual exercises for an unavailable endpoint, an uninstalled model, and
missing model configuration, including expected exit status 1. The unavailable
endpoint exercise overrides both URL variable names for one invocation and does
not stop the real server. Setup aligns generic and Ollama settings to avoid
accidentally testing a previously configured model or URL.

Automated verification: 47 offline tests passed, plus compilation, lint, and
formatting checks. README shell examples were checked for shell syntax. Live
validation remains pending: `ollama list` was attempted here, but loopback access
was denied by the execution environment. This is not evidence that the learner's
server is down. No model was downloaded or installed.

Learner questions and answers: exact installed model name and base URL requested;
awaiting the learner's answer and results of the manual checks. Lesson 1 remains
pending learner validation; no subsequent lesson has started.

Understanding question: Why does one successful Ollama request not yet make this
program an agent?

### 2026-11-21 — learner-run validation results

The learner confirmed the installed model is `gemma4:12b` and supplied these results:

- Step 3 returned model-generated text and exit status `0`. The usage summary reported
  24 input tokens, 441 output tokens, one response, no missing input/output counts,
  0 cached input tokens, 0 harness cache hits, and no missing cached-input count.
- Step 4 returned `Error: Cannot connect to Ollama. Check OLLAMA_BASE_URL and the server.`
  This is the expected unavailable-server error. Its exit status was not supplied;
  expected status is `1`.

These learner-run checks supersede the earlier pending live-generation status.
The assistant did not execute live inference. The base URL and tool capabilities
were not separately reported; no cache store or second service adapter was tested.
The uninstalled-model exercise was not reported either. No subsequent lesson started.

The model's answer described a broad ML development/deployment platform. For this
project, an agent harness means application code around model calls: configuration,
context, tools, policy, and an eventual execution loop. A plausible model answer
demonstrates request/response delivery, but does not establish factual correctness.
The 441 output-token count is provider-reported metadata, not a count independently
derived from the visible text.

The understanding question remains open: why does one successful request not yet
make this program an agent?

### Learner answer — why one request is not an agent loop

The learner answered: multiple model requests may be needed during agent-loop
execution, so a single request is not enough.

Teaching clarification: the defining feature is feedback and control, rather than
the number of requests alone. The loop examines a model response, decides whether
to act or finish, incorporates any action result into context, and requests another
response when needed. It also needs stopping conditions and execution limits. A
fixed batch of repeated requests does not provide that decision process, and an
agent loop can finish after its first request when no further work is needed.

The learner has identified the need for continued interaction. Lesson 1 established
the model-call foundation; implementing an agent loop remains a later lesson and
has not started.

## Lesson 2 — typed provider interface and Ollama adapter

The learner explicitly requested Lesson 2 after the Lesson 1 validation discussion.
Its scope is provider independence, message/response types, an Ollama adapter,
provider selection, and offline verification. It does not include another real
provider, tool calling, a conversation store, or an agent loop.

### Concepts and responsibilities

An interface is the contract callers depend on: accepted data, returned data, and
failure behavior. An implementation provides that behavior. An adapter implements
an interface by translating a different system's format. Python's `Protocol`
describes this contract without requiring inheritance from a common base class.

`ModelProvider` owns response normalization through concrete provider implementations.
The caller should not inspect Ollama JSON or choose field names based on the provider.
Cache provenance and usage accounting remain separate and consume normalized data.
HTTP transport still owns request delivery and connection cleanup.

The common interface does not make models equally capable. Supported roles,
context limits, tool support, answer quality, latency, and usage reporting can vary.
An adapter must report unsupported requests rather than silently discard content.
No capability-discovery machinery is required to understand this distinction.

### Implementation and call flow

Earlier learner-directed refinements already supplied most provider separation and
the normalized response. This lesson adds `Message`, `ModelRequest`, and a reusable
`FakeProvider`, and carries the typed request through the existing modules.

`Message` holds a system/user/assistant role and nonempty text. `ModelRequest`
freezes an ordered sequence of messages into a tuple, protecting it against changes
to the original list. It validates shape before a provider is invoked. The helper
`ModelRequest.from_prompt(text)` creates one user message.

`CLI prompt → ModelRequest → usage wrapper → ModelProvider.complete(request)`

For Ollama: `request.messages → Ollama JSON → HTTP → normalized ModelResponse`.
For the fake: `request → next scripted response/error`.
Both return through the usage wrapper to the same CLI presentation.

The Python interface changes from `complete(prompt)` to
`complete(request: ModelRequest) -> ModelResponse`. Existing Python callers and custom
adapters must migrate; the terminal command, environment settings, one-request
behavior, non-streaming behavior, and error exit statuses remain unchanged.

`FakeProvider` accepts normalized response/error fixtures, records request snapshots
in memory for assertions, and fails clearly on an exhausted script. It never makes
network calls and does not estimate tokens or model capabilities. It is supplied
explicitly to tests/smoke checks, not registered as a default production provider.
Synthetic prompts avoid retaining sensitive text in its test request log.

### Enterprise gateway extension point

A later gateway adapter belongs at `vk_harness/providers/gateway.py`. It would
implement the same request/response contract, own authentication and endpoint policy,
translate gateway-specific responses and usage, and raise `ModelError` for provider
failures. Its constructor would be selected in `factory.py` or through an explicit
factory mapping. Callers and accounting would not parse gateway payloads. That
adapter has not been implemented or contacted in Lesson 2.

### Verification and learner validation

57 offline tests passed on Python 3.12, retaining the prior failure, normalization,
configuration, accounting, and cache-provenance cases. New cases cover typed request
validation/immutability, message ordering across roles, scripted fake replies/errors,
fake selection through the real CLI/factory, and unsupported-provider CLI errors.
The existing Unicode request case remains in the suite after migration.

The standalone fake-provider CLI smoke check printed `Offline reply`, reported
scripted input=4/output=2/cached_input=0, and exited with status 0. No model was called.
Compilation, lint, formatting, and README shell syntax checks passed. Lesson 2 live
generation is awaiting learner validation; the learner's earlier `gemma4:12b`
success applies to the pre-refactor version and is not evidence of a new live run.

README contains exact offline and live smoke commands, expected output, migration
guidance, and the gateway extension point. Stop at this lesson for learner feedback.

Understanding question: If the enterprise gateway returns different JSON, which
implementation changes, and which callers should remain unchanged?

### Learner discussion — adapting different provider JSON

The learner proposed using a design pattern so the ModelProvider layer can adapt
different JSON responses, and suggested ModelResponse would change for a gateway.

Clarification: the appropriate pattern is Adapter, which the current provider
implementations already use. The gateway's raw JSON differs, but our normalized
`ModelResponse` remains stable. A future `GatewayProvider` would implement
`ModelProvider.complete(request)` and translate its own payload into `ModelResponse`.
For Ollama, this translation currently lives in the private `_model_response` helper
inside `providers/ollama.py`. It is owned by the ModelProvider implementation,
not the CLI, transport, or usage tracker.

For example, one provider might return `message.content`, and a hypothetical
gateway might return `result.text`; both adapters can map their text to
`ModelResponse.content`. The gateway field is illustrative, not a real integration.
Response errors, usage, and finish reasons must also follow the shared contract.

Different JSON field names alone do not require changing the shared response type.
A genuinely new capability may require an explicit extension in a later lesson;
unsupported capabilities should not be hidden by inventing or dropping data.
No new abstraction or real gateway was added during this discussion. Live Lesson 2
validation is still pending.

## Lesson 3 — multi-turn conversation and session persistence

The learner requested Lesson 3 explicitly. Its scope is interactive input, replayed
message history, local session save/list/resume, and safe storage errors. Earlier
provider/normalization/accounting behavior remains in place. The one-shot command
still works; `ask` disambiguates prompts that are now reserved command names.

### Concepts

Models do not automatically remember separate API requests. The harness holds an
active conversation in memory and sends earlier messages on every subsequent call.
Saving that transcript to a file allows a later Python process to reconstruct the
history and send it again. It does not train the model or create long-term knowledge.

Replaying all history increases input-token usage and consumes context capacity.
The same earlier message may be counted on many requests. Provider caching can
affect reported cached counts, but does not remove the need for history assembly.
No summarization, token-based trimming, vector store, or context-limit management
is implemented in this lesson.

### Modules and call flow

- `sessions.py`: immutable `Session`, `SessionStore` protocol, and `JsonSessionStore`.
  The store validates the versioned file format, ID, provider/model, and completed
  user/assistant turns. IDs are generated hexadecimal names rather than paths.
- `conversation.py`: `Conversation.send()` builds a request from saved history plus
  the new user message, calls the provider, saves the completed turn, and then
  updates active history. Providers still normalize responses and accounting still
  tracks reported usage through its wrapper.
- `cli.py`: `start`, `list`, `resume ID`, and the existing one-shot path. Interactive
  `/history` displays messages without a model call; `/exit` and EOF exit normally.
  Ctrl-C returns 130. Blank input makes no model call.

`input → history + new user message → ModelRequest → provider → ModelResponse`

`→ append assistant reply → save JSON snapshot → update active history → print reply`

Empty assistant text can be a valid model result, so `Message` now permits it for
assistant roles. User/system text remains nonempty. This permits a saved response
to be replayed without changing its content.

### Storage decisions and safety

One `<ID>.json` snapshot stores schema version 1, ID, requested provider/model, and
ordered messages. JSON is readable and easy to validate as one object. JSONL would
make appends cheaper but require partial-record recovery and reconstruction logic.
For this lesson, a complete JSON snapshot is simpler.

Default location: `.vk_harness/sessions` relative to the working directory. The
`VK_HARNESS_SESSION_DIR` environment variable overrides it, and `--session-dir`
overrides that environment setting. An absolute directory keeps session selection
stable when changing working directories. The CLI prints the resolved location.
The default directory is Git-ignored; new session files have mode 0600. These files
contain conversation text as entered and should be kept private. No separate provider
credential fields, endpoint URLs, or token-usage records are serialized. Resuming uses saved provider/model and current
endpoint configuration. Usage accounting starts fresh for the new invocation.

The store uses a same-directory temporary file and atomic replacement. Existing
files must validate before replacement. Path traversal, symlinks, non-regular
files, malformed JSON/Unicode, unsupported versions, mismatched IDs, invalid roles,
and incomplete turns are rejected. Saved files cannot inject system/tool messages.
Listing reports bad candidates while showing good ones; unrelated names are ignored.
Validation does not authenticate files or make local edits tamper-proof.

The empty session is saved on creation. Provider failure leaves history unchanged
and allows another input. Save failure stops the interactive command without
automatically retrying inference; the last valid file remains. Concurrent writers
are unsupported and may lose updates, so use one process per session.

Atomic transcript replacement is not durable workflow recovery. Inference and disk
saving are not one transaction; a crash may leave an already executed model request
unrecorded. The harness does not claim exactly-once execution, safe resumption of
external effects, or a free retry. Tools and external actions are not implemented.

### Verification and learner exercise

82 offline tests passed on Python 3.12, including temporary-directory save/load,
resuming with a fresh fake provider, history replay, start/list/resume CLI behavior,
malformed/missing files, path/symlink handling, failed replacement, failed saves,
EOF/Ctrl-C, blank input, and model errors. Existing one-shot and usage tests pass.
Lint, formatting, compilation, and README shell syntax checks also passed.

A separate-process offline smoke started a session with a fake provider, listed it,
resumed in a fresh process, and asserted that the resumed request contained the
original Atlas project-name message. It used a temporary directory and no network.
Live Lesson 3 Ollama behavior remains unverified by this assistant and awaits learner
validation; prior lesson results are not evidence for this new interactive path.

The README walks through starting with `gemma4:12b`, stating the Atlas project name,
asking a follow-up, inspecting `/history`, exiting, listing sessions, resuming by ID,
and inspecting history and JSON again. A correct-looking answer alone is weaker
evidence than checking that the prior message was actually replayed.

Understanding question: After restarting Python, how does the model learn that
the project is Atlas again, and why does this not mean its weights remembered it?
Stop here for learner validation before any later lesson.

### Learner answer — restoring history after restart

The learner explained that the harness uses the session ID supplied to `resume`
to find the session in the configured directory and retrieve its history.

This identifies the persistence mechanism correctly. On resume, the harness loads
and validates `<SESSION_ID>.json`, restores messages in memory, and displays the
history. On the next prompt, it includes those messages plus the new user message
in `ModelRequest`. The model receives context through that request; it neither
opens the session file nor remembers prior requests through changed weights.
Resuming alone does not make a model call.

The understanding question is answered. Live Lesson 3 start/resume results remain
unreported; no later lesson has started.


### Learner confirmation — Lesson 3 live validation

The learner explicitly confirmed that live Lesson 3 validation is done and requested
Lesson 4. This supersedes the earlier pending status. No additional terminal logs,
model outputs, or token counts were supplied; none are inferred here. The assistant
has not independently run the live model. Lesson 3's understanding question was
already answered in the previous discussion.

## Lesson 4 — tool definitions and a tool registry

### Concepts and ownership

A tool combines a stable name, a description, an input schema, and an implementation.
The model-facing description explains what to ask for; the schema describes the
argument shape. Neither executes anything. A trusted Python callable supplies the
actual behavior. The registry links definitions to those callables and is the
validation/dispatch layer. This lesson invokes it directly, without a model.

Schemas are guidance and a validation contract, not evidence that an incoming call
is valid. Model-generated or user-supplied arguments still require runtime checks.
Results are untrusted data. An instruction-like string in a result must not override
system instructions or policy, and is not interpreted as Python or a command.

### Implementation and design choices

Added a `tools` package with `registry.py`, `builtin.py`, `cli.py`, and a module entry
point. The existing model, session, and conversation paths are unchanged.

`ToolDefinition` and `ToolParameter` describe immutable metadata. `register()` links
that metadata to a developer-controlled callable. Names are unique; duplicate
registrations and non-callable implementations are rejected. Fresh schema listings
cannot mutate registry state. `lookup()` and `validate()` can be used without
execution. `execute()` performs lookup and validation before invoking a handler.

For this lesson, schemas support object inputs with declared required string fields
and reject extra fields. This fits both tools with standard-library validation.
The registry does not claim full JSON Schema support or dynamically load code.

`name + arguments → lookup → validate → Python callable → JSON check → ToolResult`

`ToolResult` contains tool name, success, data, and an optional structured error
(code/message). Unknown tools, invalid input, execution failure, and invalid output
have distinct error codes. Unexpected exception messages are not placed in results;
the call boundary translates them into safe registry errors. `ToolInputError` is
reserved for safe user-facing input explanations. Interrupts are not converted into
ordinary failures. JSON output checks reject non-serializable values and NaN.

The two registered implementations are:

- `count_words(text)`: counts whitespace-delimited pieces using `str.split()`;
  punctuation is not a separator. This is neither linguistic segmentation nor
  model tokenization. Empty text returns zero.
- `get_current_time(timezone)`: uses the system clock and standard-library
  `zoneinfo` for IANA zones, with UTC available independently. It returns an
  offset-aware ISO 8601 timestamp. Invalid/unavailable zones are input errors.

The tools read the clock and, for IANA zones, the local time-zone database. They do
not execute a shell, contact a network service, write files, or load arbitrary code.
The registry is not an isolation sandbox: only trusted developer code should be
registered. No model/tool loop, tool-role messages, or MCP implementation was added.

### MCP extension point

A future MCP adapter could expose registry definitions through `tools/list`, route
`tools/call` requests to validated registry execution, and map the results into the
protocol's result format. Protocol lifecycle and authorization would belong to that
adapter. The local `input_schema` envelope is model-independent metadata, not an
MCP server or a complete MCP response. The README links the primary specification.

### Verification and learner validation

103 offline tests passed, including schema listing, duplicate registrations, valid
calls, unknown names, wrong/missing/extra arguments, time-zone conversion with a
fixed clock, word-count edge cases, sanitized handler failures, non-JSON output,
interrupt propagation, untrusted instruction-like output, and tool CLI use without
model configuration. Prior model/session/conversation tests remain in the suite.
Lint, formatting, compilation, and README shell syntax checks passed.

The assistant directly ran the listing CLI, counted `hello local tools` as three
words, and obtained a current America/Los_Angeles timestamp. Time output is dynamic;
no fixed timestamp is promised. No model or external tool service was called.
Learner validation of the direct tools is pending. README includes commands for
both tools, invalid calls, expected JSON, exit statuses, and the MCP explanation.

Understanding question: Why must the registry validate arguments even when the
tool definition already includes an input schema for the model?
Stop here and wait for learner validation before beginning the next lesson.

### Learner answer — runtime input validation

The learner identified the check as part of input validation, as implemented in
the registry. The key distinction is that providing an input schema to a model
guides argument generation but does not guarantee valid input. The registry checks
the actual arguments before invoking the Python callable, including required
fields, unexpected fields, and string types. Tools can additionally reject semantic
errors such as an unavailable time zone using `ToolInputError`.

The understanding question is answered. Learner-run results for the direct tool
commands have not yet been reported; no later lesson has started.

### Learner validation — count_words

The learner supplied the direct result for `count_words`: `success: true`,
`data.word_count: 3`, and `error: null`. This matches the expected word-count
demonstration. The `get_current_time` result has not yet been reported, so that
manual validation remains pending. No exit status was supplied or inferred.

### Learner validation — invalid tool arguments

The learner supplied a failing `count_words` result with `success: false`,
`data: null`, error code `invalid_arguments`, and message `Every argument must be
a string.` This matches the expected rejection of a non-string argument. The
registry's tested execution path performs this validation before invoking the
implementation. No exit status was supplied or inferred. The time-tool result
remains pending.

### Learner validation — get_current_time and Lesson 4 completion

The learner supplied a successful `get_current_time` result with `timezone: UTC`,
`datetime: 2026-11-21T19:06:58+00:00`, and `error: null`. This confirms the expected
structured result and explicit UTC offset. No exit status was supplied or inferred.

Together with the successful word count, invalid-argument rejection, and answered
understanding question, this completes the requested Lesson 4 learner validation.
The earlier pending validation entries are superseded. No later lesson has started.


## Lesson 5 — model and tool execution loop

### Capability prerequisite and concepts

The learner explicitly requested Lesson 5 and reported the installed `gemma4:12b`
capabilities as `["completion","vision","audio","tools","thinking"]`. This advertises
native tool support; it is not evidence of a successful live loop run. No different
model was selected or downloaded. The adapter also checks `/api/show` before its
first tool-enabled request and stops if `tools` is absent or cannot be verified.
The verified result is reused for that provider instance, not persisted globally.

A single call produces one response. A loop examines structured calls, executes
validated tools, returns their results to the model, and repeats until no calls
remain or execution limits prevent further work. A call contains a name, arguments,
and an optional provider-supplied ID. The model proposes; the harness validates
against the advertised registry and decides whether execution is allowed.

### Module interactions

The existing `ModelProvider.complete(request) -> ModelResponse` interface remains.
Its types now support request tool definitions, normalized response tool calls,
assistant call batches, named tool-result messages, and optional continuation text.
The provider implementation still owns normalization; the loop never reads native
Ollama `function` objects or reinterprets arbitrary prose as calls.

`OllamaProvider` maps definitions to function schemas, normalizes native calls,
replays assistant calls and result messages in Ollama format, and preserves returned
`thinking` text as internal continuation metadata. That text is not printed by the
CLI or saved to version 1 text sessions. Malformed protocol fields and non-finite
JSON stop with `ModelError`; schema-invalid argument values become registry errors
that can be fed back for correction. The README cites the primary Ollama guide.

Added `agent.py` with `AgentLoop`, `AgentResult`, and explicit iteration/batch errors.
The new CLI command is `agent PROMPT`; prior one-shot and text-session paths remain.
The loop receives the existing usage-wrapped provider, so every returned model
response contributes to accounting. Final-response usage alone is not the run total.

Complete word-count flow:

1. Initial prompt and Lesson 4 definitions go to the model.
2. The model proposes `count_words` with `text: hello local tools`.
3. The registry checks registration, required fields, and types, then returns count 3.
4. The loop appends the assistant call plus a tool-role structured result.
5. The next model request carries that history and the same tool definitions.
6. A response without calls ends the run and its text is printed.

Calls execute sequentially in returned array order. Repeated calls to the same
name remain separate, and supplied call IDs are retained. Unknown/unadvertised
tools, invalid arguments, and safe handler errors become structured feedback.
A model can correct a subsequent call. Tool results remain untrusted data and do
not become system messages or modify the registry or execution limits.

### Limits and persistence

Defaults are 6 model calls and at most 8 tool calls in a single response. CLI flags
`--max-iterations` and `--max-tool-calls` configure positive integer limits. The last
allowed model response must finish; if it still requests tools, that batch is not
executed because no follow-up budget remains. Oversized batches also stop before
any execution. These are call limits, not total-token or wall-clock budgets.
Provider failures propagate without automatic retry. Earlier tools may have run.

The `agent` command does not persist its trace. `AgentResult` retains messages and
results in memory. Existing version 1 sessions remain text-only and reject tool or
continuation metadata rather than silently discarding it. Conversation and one-shot
paths reject unsolicited tool calls and direct users to the explicit agent command.
No durable execution, exactly-once effects, external side-effect tool, or MCP was added.

### Verification and learner validation

126 offline tests passed. Added deterministic fake-provider cases for direct final
answers, one tool then final answer, unknown tools, invalid arguments, correction
after error feedback, ordered multi-call responses, iteration/batch limits, IDs,
plain prose that resembles calls, and untrusted instruction-like result data.
Adapter tests cover schema translation, native calls, result feedback, continuation
metadata, capability checks, unsupported/malformed capability responses, and rejected
unsolicited calls. CLI tests cover actual registry dispatch, tracing, aggregate usage,
limits, and preserving the text-only session contract.

An offline CLI smoke used a two-response FakeProvider and the real word-count tool.
It printed a successful count of 3, a 2-model-call summary, final text `Three words.`,
and scripted usage input=11/output=5. No live model was contacted. Compilation,
lint, formatting, and README shell syntax checks passed. Lesson 5 live runs are
pending learner results; reported capabilities do not establish behavior on a prompt.

README includes deterministic and live commands for the two tools. Native calls
are nondeterministic even on a compatible model: verify `Tool result:` traces,
not only a plausible answer. If the provider reports no tool support, stop and
choose an already installed compatible model together; do not download automatically.

Understanding question: Why must the harness send a tool's result back to the
model instead of treating its tool-call request as the final answer?
Stop here and wait for learner validation before a later lesson.

### Learner live validation — both tool loops

The learner supplied live results for both Lesson 5 commands using the installed
model. Each run reported a successful structured tool result and completed after
2 model calls, demonstrating tool dispatch followed by result feedback and a final
model answer.

- `count_words`: returned `word_count: 3`; the final answer stated that
  `hello local tools` contains 3 words. Usage was input=486, output=107,
  responses=2, cached_input=250, cache_hits=0, and all missing-count fields=0.
- `get_current_time`: returned timezone UTC and timestamp
  `2026-11-21T19:28:40+00:00`; the final answer reproduced that timestamp. Usage was
  input=487, output=101, responses=2, cached_input=372, cache_hits=0, and all
  missing-count fields=0.

These results supersede the earlier pending live-run status. They were reported by
the learner; the assistant did not independently execute the live model. No exit
statuses were supplied or inferred. Cached input is included within total input;
it is not added again. Provider-side prompt caching is distinct from harness-cache
replays, which both runs reported as zero.

The live exercise is validated. The Lesson 5 understanding question remains open;
no later lesson has started.

### Learner understanding — returning tool results

The learner initially asked for an explanation of why the tool-call request is not
the final answer. We traced their word-count run: the model requests a function,
the harness executes it, and a subsequent model request includes the result so the
model can answer or decide another step. A result may also describe failure and
allow the model to correct arguments.

The learner then explained that the model needs the tool's execution result, which
is why the harness must send it back. This captures the reason correctly. The
precise API behavior is that the first model request has already completed with a
tool-call response; the harness starts a new request containing the tool result.
It is a logical pause in the loop, not an API request held open during execution.

Both live exercises and the understanding check are now complete. Lesson 5 is
validated. No later lesson has started.

### Enterprise gateway code boundary before Lesson 6

The learner requested the exact interface/adapter separation before proceeding.
`provider.py: ModelProvider.complete(ModelRequest) -> ModelResponse` is the shared
protocol. Its common types include messages, definitions, normalized tool calls,
usage, and finish reasons. The protocol states the contract; concrete implementations
perform vendor-specific normalization. Structural typing does not require inheritance.

`providers/ollama.py: OllamaProvider` is the independent Ollama implementation.
`complete()` constructs its payload, `_wire_message()` translates common messages,
`_model_response()` normalizes replies, and `_tool_calls()` normalizes native calls.
Ollama capability checks, endpoint validation, and error translation stay there.

`factory.py: create_provider()` selects the concrete implementation from a mapping.
`AgentLoop` depends on `ModelProvider` and calls `complete()` through the usage
wrapper; neither the loop nor accounting parses Ollama responses.

A future `providers/gateway.py` would implement the same protocol, handling the
gateway's endpoint/authentication, request mapping, response normalization, tool-call
correlation, usage, capabilities, and errors. Its constructor would be registered
in the factory or supplied through the existing explicit factory-mapping input.
No gateway adapter was created or connected during this explanation. Lesson 6
has not started.


## Lesson 6 — workspace-scoped file tools and enforced policy

### Concepts and trust boundaries

The learner requested Lesson 6. Unrestricted file reads can expose unrelated data,
credentials, or private project contents. Prompt instructions are advisory; the
harness must enforce policy in Python before dispatch. Model tool names/arguments
and workspace content are untrusted. The operator selects the root, and registered
Python implementations remain trusted code. They retain ordinary process privileges.

A lexical-looking path is not enough. `../` can traverse to a parent, and a symlink
inside the workspace can point outside. Canonical path containment must use path
components, not a string prefix. Even canonicalization alone leaves a check/open
race if another process replaces components. Tool-level policy is not OS isolation.

### Implementation and module responsibilities

Added `policy.py` with `ToolPolicy` and safe `PolicyDenied` errors. Tool definitions
now carry a trusted `access` label: compute, read, or list. It is not part of model
arguments. `ToolRegistry.execute()` validates the schema, checks policy, then calls
the implementation. This is the same registry path used by every registered agent
call and by the direct CLI. Unknown/unadvertised calls remain denied before dispatch.

`tools/workspace.py` implements `read_file(path)` and `list_files(path)`, checking
policy again at the I/O boundary. It uses descriptor-relative POSIX access with
no-follow flags for the root and each canonical component, checks root identity,
and refuses unsupported platforms. Handlers do not expose raw OS exception details.
`tools/options.py` shares configuration between the model CLI and direct tool CLI.
The enterprise-gateway/provider interface and Ollama adapter did not change.

`arguments → schema validation → tool/access/path policy → bounded file I/O`

`→ structured success or policy denial → tool-role result → model continuation`

File tools are not registered or advertised until an explicit root is supplied via
`--workspace-root` or `VK_HARNESS_WORKSPACE_ROOT`. The flag wins. Existing time and
word-count behavior remains without a root. Built-in registries use an explicit
allowlist; generic developer registries still grant trusted registered compute
functions, but read/list access always needs a root. Registration and access labels
cannot constrain a malicious Python implementation; untrusted plugins need isolation.

### Paths, sensitive data, and bounds

Relative and absolute paths must resolve inside the selected root. Internal symlinks
are permitted only to allowed targets. Both alias and target names are checked
case-insensitively for common private directories, environment files, and key files.
Listings omit disallowed entries. This is conservative name-based filtering, not
content inspection or a complete secret detector. Even an ordinary README can
contain sensitive data; choose a sanitized root and a trusted model destination.

Reads require regular UTF-8 text without NUL bytes and default to 65,536 source
bytes. The file's initial size and a read capped at limit+1 are checked; oversized
content is denied without returning a partial string. A growing file cannot escape
the returned-byte bound. JSON escaping or model tokenization may increase payload
size, so the byte limit is not a context-window guarantee.

Listings inspect at most 100 entries by default before any filtering. They are
non-recursive and deny oversized directories rather than returning partial results.
Flags `--max-file-bytes` and `--max-entries` configure positive limits. Denials use
`policy_denied`; size/count limits use `limit_exceeded`. Invalid configuration is
reported clearly. Model arguments cannot override these operator settings.

Any returned file content is sent to the configured model in tool feedback. Read-only
does not mean private. File text does not become instructions or policy authority.
The sample root `examples/workspace` contains synthetic README/Python files; the
synthetic sibling `examples/outside.txt` supports a deterministic outside denial.
Reading the Python file returns text without executing it.

### Limits of this approach

The descriptor walk rejects tested parent/final symlink swaps and replaced roots.
It does not freeze changing contents, detect hard-link provenance, or isolate against
privileged mounts or arbitrary code in the same process. The implementation is not
a secure sandbox. Unsupported descriptor APIs fail closed. Windows portability or
adversarial filesystem containment is not claimed.

Use separate processes, restricted OS identities/permissions, or properly configured
containers/VMs when running untrusted tool code or handling hostile workspaces.
Expose only necessary sanitized files, minimize ambient credentials/network access,
and restrict writes. OS isolation supplements rather than replaces input checks.
Existing user-driven session saving remains separate; no model-facing write, shell,
or network tool was added.

### Verification and learner validation

148 offline tests passed, retaining prior provider, loop, session, and accounting
coverage. New tests exercise allowed reads/listings, traversal and absolute paths,
external and internal symlinks, sensitive aliases and casing, byte and entry limits,
post-size-check growth, parent/final swap attempts, replaced roots, unsupported
APIs, both CLI configurations, and policy denial before handlers and through the
agent's feedback path. Lint, formatting, compilation, and README shell syntax checks
passed. The README links primary Python API documentation for the POSIX primitives.

The assistant directly listed the sample's README/Python files and read the sample
README. Outside traversal, an 8-byte file cap, and a 1-entry directory cap each
returned structured errors, null data, and exit status 1. No model was contacted.
Learner direct/live validation remains pending. README includes allowed reads,
blocked outside access, limits, and optional model-directed exercises using the same
policy path. A model's refusal alone is not evidence of enforcement; inspect the
actual tool result or use the deterministic direct CLI exercise.

Understanding question: Why is telling the model to stay inside a workspace weaker
than checking the resolved path in Python before every file operation?
Stop here and wait for learner validation before beginning a later lesson.

### Learner understanding — enforced workspace boundary

The learner identified the workspace restriction as a safety boundary introduced
by the harness to keep execution safe. The important distinction is enforcement:
a model may ignore prompt instructions, but the registry and file handler check
policy before accessing data and deny an outside path regardless of model intent.

This is application-level policy for these tools, not isolation of the whole Python
process. It makes the supported file operations safer without claiming that
arbitrary plugins, hard links, or concurrent filesystem changes are securely isolated.
The understanding question is answered. Learner-run allowed-read and outside-denial
results have not yet been supplied; Lesson 6 manual validation remains pending.

### Learner live validation — allowed workspace operations

The learner supplied a live agent trace showing successful `list_files` for `.`
with README.md and hello.py entries, followed by successful `read_file` for
README.md with 215 source bytes. The final answer summarized the synthetic Atlas
README and noted that Python source is read as text, not executed.

The run completed after 3 model calls. Reported usage was input=1388, output=303,
responses=3, cached_input=866, cache_hits=0, and all missing-count fields=0. These
are learner-reported results; the assistant did not independently run the live
model. No exit status was supplied or inferred.

Live allowed listing/reading is validated. The learner's deterministic outside-path
denial result remains pending; the understanding question was already answered.
No later lesson has started.

### Learner validation — outside-path denial and Lesson 6 completion

The learner supplied the direct `read_file` denial: `success: false`, `data: null`,
error code `policy_denied`, message `Path is outside the workspace or is unavailable.`,
and exit status 1. This matches the expected outside-access exercise and returns
no file content.

Allowed live listing/reading, the deterministic outside denial, and the understanding
check are now validated. Lesson 6 is complete. Earlier pending validation entries
are superseded. No later lesson has started.

## Lesson 7 — bounded active context and full saved history

### Concepts and ownership

A context window is finite token capacity for input and generation. Saved history
can outgrow it. More history increases input cost and can distract from the current
request, so the harness now chooses what to send instead of replaying everything.
Removing a turn from active context does not remove it from the saved transcript.

`context.py` owns `ContextBuilder`, immutable request/report results, ordering
validation, and an approximate budget. `Conversation` passes full saved history
separately from the current user request and still commits the full transcript.
`AgentLoop` applies assembly before each model call with the current tool chain
mandatory. The CLI applies assembly to one-shot prompts too. Providers continue to
own response normalization; the usage wrapper continues to own reported counts
and cache provenance. Neither responsibility moved into context assembly.

### Scope and decisions

The stable system instruction is always included. Caller-supplied leading system
messages are preserved. Optional project guidance is explicit text supplied via
`--project-instructions`, included within the current user message at user level;
it is not promoted into system authority or automatically loaded from files.
Supply project guidance again when resuming; it is invocation configuration.
Tool output remains in the tool role even when it contains instruction-like text.
These distinctions guide model behavior; Python tool policy still enforces access.

The builder selects a contiguous suffix of newest complete historical turns. A
turn includes its complete ordered tool-call/result batches and final answer. The
builder stops at the first recent turn that will not fit, without skipping it to
include older turns. Names and call IDs must match results in returned order.
Partial, orphaned, or mismatched tool batches fail clearly. Saved text-only session
format remains unchanged; historical tool grouping is supported in assembly but
does not introduce persistent agent traces.

The default limit is 12,000 compact normalized JSON characters, configured through
`--context-budget-chars`. Counting includes shared message fields, reasoning, and
tool schemas. `ceil(characters / 4)` is displayed only as a rough token estimate;
tokenizers, languages, adapter wire formats, and output headroom differ. No exact
token bound or automatic output reservation is claimed. Mandatory input exceeding
the budget raises `ContextBudgetError` before the provider call, without quoting
private input. Current user content, system instructions, supplied project guidance,
tool schemas, and current tool continuation are never silently removed.

`--debug-context` emits only counts and inclusion/exclusion categories. It omits
content, paths, tool arguments/results, and reasoning. Ordinary replies, explicit
tool traces, and `/history` still show their intended content. Automatic summaries,
external retrieval, vector storage, and later lessons remain out of scope.

### Assistant validation

Added failing context and integration tests before implementation. Final offline
verification on Python 3.12: 166 tests pass; Ruff lint and formatting checks pass
for source, tests, and examples (47 files); compilation and CLI help pass.
The suite covers whole-turn trimming, recent-suffix selection, tool grouping and
ordering, mandatory overflow, schema/reasoning costs, content-free reports, failed
call preservation, full stored history after trim/resume, and CLI/agent integration.

Ran `python -m examples.context_budget` using a synthetic saved transcript,
temporary store, and `FakeProvider`: included history turns=0, excluded turns=1,
saved turns after reply=2, original turn retained=True. No model/network was used.
Also exercised the README's exact two prompts through the real CLI with a fake
provider and budget 500: the second input excluded one old turn, `/history` showed
it, and the stored session retained both completed turns.

### Learner validation pending

README contains the deterministic demonstration and exact live `gemma4:12b`
commands for trimming, tool feedback, and mandatory overflow. The assistant has
not run live model validation. Run those exercises and supply the results before
starting another lesson.

Understanding question: If an old turn is excluded from active context, why can
`/history` still show it after restarting and resuming the saved session?



### Lesson 7 follow-up — reported blank /history

The learner reported that `/history` displayed nothing. Initial read-only session
metadata showed the newest session had zero completed turns, which suggested an
empty-session case. That hypothesis does not explain the supplied command: the
learner clarified they resumed `cffb480130954f07acf5135662680365` with a 500-character
budget, and that saved session contains five completed turns.

Reproduced the exact resume arguments from the project root with its virtualenv
Python in a fresh subprocess, supplying only `/history` and `/exit`. Exit status
was 0; all five stored user/assistant pairs appeared at startup and again on
`/history` (10 user and 10 assistant message displays). There were no stderr
errors, no model calls, and the saved session remained unchanged. Output was
checked without dumping conversation contents. The learner's specific failure
has not been reproduced; requested working directory, executable/module paths,
and Session/Storage/Error lines to compare environments.

Independently reproduced and fixed silent output for empty sessions: `_print_history`
now reports `No completed turns in this session` and explains that only successful
exchanges are saved. Added a failing regression before that change and a CLI
integration check showing that `/history` retains both turns after active context
trimming. README explains start versus resume, failed requests, and session paths.
All 168 offline tests pass, with Ruff lint and formatting checks passing.
This empty-state improvement is not claimed to resolve the learner's clarified
resume scenario. Live validation and the Lesson 7 understanding check remain pending.


### Lesson 7 follow-up — visible history command acknowledgement

The learner reiterated that resuming the supplied session works but entering
`/history` has no visible effect. No environment or terminal-output evidence has
established a cause for that missing output; it is not attributed to an empty
session or to context trimming.

Added explicit history display boundaries: a session ID and completed-turn count
before the saved messages, followed by `End of history.` Header and footer flush
stdout. These boundaries appear both at resume/start and on each `/history`.
Added a regression test first for repeated `/history` in a resumed session under
a 500-character budget, asserting every command displays all saved messages,
with no provider calls or saved-session changes.

Validated through a real pseudo-terminal subprocess with a synthetic saved
session and the actual CLI/adapter construction. After consuming the initial
prompt, sent `/history` and independently captured its header, saved user and
assistant messages, footer, and next prompt. The process exited with status 0,
the saved session was unchanged, and no inference request was made. No private
conversation content was printed during this test. The added visible output is
an observability improvement; the learner's original missing-output symptom has
not been independently reproduced. Restart the CLI to load the updated code.


### Learner validation — repeated history was visually unnoticed

The learner confirmed that `/history` now works and explained that the same set
of messages had been displayed again, making the repetition easy to miss. This
resolves the reported symptom as a presentation/feedback issue rather than lost
history or failed command dispatch. The explicit session header, turn count, and
end marker make repeated history displays recognizable. Earlier uncertainty about
the missing-output report is superseded by this learner confirmation.

Resumed-session history display is learner-validated. The learner has not yet
supplied the Lesson 7 excluded-history debug counts or answered its understanding
question about active context versus persisted history. Those remain pending;
no subsequent lesson has started.


### Learner understanding — saved history versus model context

The learner correctly explained that `/history` uses session history rather than
calling the model, so the context budget does not apply to that command. More
precisely, resume loads the JSON snapshot into the in-memory Session, and
`/history` prints that complete transcript; it does not reload the file each time.
ContextBuilder applies selection only to outgoing model requests, preserving the
full saved transcript. The Lesson 7 understanding check is passed. Learner-reported
excluded-history debug counts remain pending; no subsequent lesson has started.


## Lesson 8 — project guidance and an explicit skill registry

### Transition and concepts

The learner requested Lesson 8 after validating resumed history display and
correctly explaining saved history versus active context. Proceeding is explicitly
authorized. Earlier Lesson 7 debug-count validation was not supplied and is not
retroactively claimed as a live result.

System instructions define stable application guidance; project instructions
supply workspace-specific user-level guidance; skills supply selected workflows;
tools are validated executable operations registered in Python. Loading every
skill body would spend context and attention on unrelated work. Metadata-first
discovery followed by explicit body loading provides progressive disclosure.
Neither skill instructions nor repository instructions are security boundaries
or sources of privileges. Existing tool registration and policy remain authoritative.

### Implementation and format

`instructions.py` loads only the configured workspace root's optional `AGENTS.md`.
It uses `WorkspaceFiles` for bounded UTF-8 reads and path policy. Missing or blank
files are optional; denied existing files fail clearly. No ancestor search or
nested instruction hierarchy was added. CLI project text appends user-level
guidance to the loaded project text.

`skills.py` defines immutable `SkillMetadata` and `LoadedSkill`, plus `SkillRegistry`.
The local format is `skills/NAME/skill.json` (exactly name and description) and a
plain UTF-8 `SKILL.md` body. Names match their directory and use 1–64 lowercase
letters/digits/hyphens, starting with a letter/digit. Descriptions are nonempty,
printable single-line text up to 240 characters. Permission or executable fields
are not accepted. No universal compatibility with external skill formats is claimed.
Bodies are omitted from LoadedSkill repr and metadata discovery output.

`discover()` loads only metadata from direct real skill directories, under the
existing listing and read limits. `select(names)` loads requested bodies in caller
order. Missing/duplicate names, malformed metadata, empty/missing/denied selected
bodies, and oversized inputs fail clearly. An empty selection does not discover
or load skills. No automatic selection or script execution was introduced.

CLI adds `--list-skills` and repeatable `--skill NAME`. Listing requires an explicit
workspace but no model configuration or provider construction. Both flag and
environment workspace roots retain existing precedence. Workspace instruction
reads use the same ToolPolicy path and size rules without registering tools.

ContextBuilder receives explicitly loaded skills, inserts them with project text
within the current user message, preserves system authority, and counts all selected
instructions as mandatory input. Agent calls reuse guidance without accumulating
duplicates. Debug reports now expose counts and selected names/descriptions, but
not instruction bodies, private conversation content, or reasoning. Metadata is
intended for display and should not contain secrets. Persistent text sessions still
save only the raw conversation; reselect workspace/skills on resume. Permitted
file tools may read skill files as ordinary data; selection is not an access barrier.

The sample workspace now includes concise AGENTS.md guidance and a
repository-explainer skill. Its workflow lists the workspace, reads README and
relevant source through available permitted tools, and requests Purpose, Files,
Execution boundary, and Evidence sections. It asks the model to identify missing
evidence when reads fail; adherence is not guaranteed. The existing synthetic
README.md and hello.py contents were preserved.

### Assistant verification

Added failing tests before the loader, selected-context integration, and CLI
implementation. Final suite: 184 offline tests pass on Python 3.12. Ruff lint and
format checks pass for 53 Python files; compileall and CLI help pass. New tests
cover discovery without body reads, explicit selection, unknown/duplicate skills,
malformed/privilege metadata, missing/empty/outside/oversized instruction files,
project loading, mandatory budget overflow, and debug body redaction.

Permission tests show that malicious project/skill text cannot advertise a shell
tool or allow an outside read: those calls still return unknown_tool and
policy_denied. With and without selection, the same four tools remain advertised
and permitted README reads return actual file contents.

Ran the real CLI against examples/workspace with a FakeProvider in both modes.
Each made three scripted provider calls, completed one listing and two file reads,
and advertised the same four tools. Final normalized context sizes were 3737
characters without selection and 4996 with selection. Each request had one system
message; selected instructions appeared once per request. Debug output exposed
selected metadata while omitting the skill body. This verifies plumbing and cost
accounting, not live model adherence. No model inference or network was used.

### Learner validation pending

README provides metadata discovery and identical gemma4:12b agent requests with
and without --skill repository-explainer. Compare answer organization, evidence,
tool calls, usage, and included.selected_skills in debug reports. Exact wording
or perfect compliance is not promised. The learner has not yet supplied live
Lesson 8 results.

Understanding question: If a selected skill says it may read outside the workspace,
which part of the harness decides whether that read actually happens, and why?
Stop here for validation; no subsequent lesson has started.


### Learner understanding — skills do not grant privileges

The learner correctly identified workspace scoping and the policy engine as the
components that decide whether a requested read is allowed. The registry checks
registered tools, arguments, and ToolPolicy before dispatch; WorkspaceFiles
rechecks the workspace constraints before I/O. A selected skill cannot change the
configured root, register a tool, or grant permissions. The Lesson 8 understanding
check is passed. Live with-skill/without-skill comparison results remain pending;
no subsequent lesson has started.


## Lesson 9 — execution observability, limits, and failure handling

### Transition and concepts

The learner requested Lesson 9 after passing the Lesson 8 workspace/policy
understanding check. Progression is authorized; no live with-skill/without-skill
comparison was supplied, and it is not retroactively claimed as validated.

Application messages give human-readable status/errors. Conversation history is
the full saved user/assistant transcript. Execution events instead describe which
steps ran, their timing, identifiers, decisions, and outcomes. A run's ordered
events form its trace. Key diagnostic questions are whether the invocation finished,
where time went, which model/tool call failed, and whether failure came from
arguments, policy, or a handler. Default traces should answer these questions
without becoming a second copy of private conversation or file contents.

### Architecture and implementation

Added events.py with immutable ExecutionEvent, EventSink, MemoryEventSink,
EventRecorder, and ObservedProvider. Allowed event types and fixed error codes are
validated; events have UTC timestamps, monotonic elapsed milliseconds, trace/session
IDs, sequence, entry point, call IDs, tool name/iteration where applicable, and
running model/tool attempt counters. Started/instantaneous events have duration 0.
Generated call IDs replace raw provider-supplied IDs; unknown tool names become
unregistered. No prompts, answers, reasoning, endpoints, credentials, file paths,
arguments, tool bodies, or exception messages are persisted.

ObservedProvider measures complete(request) without changing ModelProvider or
normalization ownership. UsageTrackingProvider still maintains returned-response
and token/cache counts. Event counters count attempts, including failures, and
must not be confused with reported token usage. First-call model latency includes
capability verification and normalization as well as generation/transport.

ToolRegistry.execute accepts an optional trace/iteration and records requested,
policy allowed/denied, and completed/failed events at actual dispatch boundaries.
Invalid arguments fail before policy; handler rechecks can deny after the first
policy gate. Unknown/unadvertised tools remain blocked. AgentLoop records the
iteration-limit event before raising. The last unexecuted tool batch gets no tool
execution events. Handled tool errors are returned to the model, so a trace can
contain tool_failed and still terminate with session_finished.

Added event_store.py with JsonEventStore: one local JSONL file per invocation,
strict 32-hex IDs, new file mode 0600 and new directory mode 0700, refusal of
symlink/non-regular files, schema/sequence validation, and an 8 MiB per-trace size
limit for writes and reads. Saved-session inspection groups traced invocations
while preserving each trace's event sequence. It is single-writer local storage,
without remote telemetry, rotation, distributed tracing, or crash recovery. A
hard kill can leave only a prefix. Event write failure stops subsequent work and
cannot undo work already completed.

CLI adds opt-in --trace, --event-dir / VK_HARNESS_EVENT_DIR, and events ID. Tracing
is off by default and creates no files when disabled. Traced start/resume runs
attach the saved session ID; each invocation gets a new trace ID printed on stderr.
events accepts a trace or saved session ID without constructing a provider or
requiring model configuration. Old untraced sessions have no execution events.
Configuration/guidance loading precedes trace creation; those early failures do
not create traces. The event recorder then surrounds provider construction and
execution. Model errors caught and recovered inside the interactive loop can
coexist with a normal session_finished event when the user later exits.

Agent tool stderr now defaults to tool/status/error-code summaries. Added
--show-tool-output for explicit full-result inspection; it never enables bodies
in event files. Normal answers, /history, and direct tool CLI data retain their
intended content. Updated the previous detailed-tool-output test to opt in and
added regression checks for default file-body exclusion.

### Timeout, interruption, and retries

Settings adds validated positive finite request_timeout, default 120 seconds,
configurable with MODEL_REQUEST_TIMEOUT or overriding --request-timeout. Ollama
passes it to each HTTP request, including capability checks, and reports typed
ModelUnavailableError/provider_unavailable and ModelTimeoutError/request_timeout.
These remain ModelError subclasses. Existing ModelProvider.complete and gateway
normalization boundaries are unchanged. Custom adapters receive the setting and
must enforce it themselves; no thread-based forced timeout was added.

The timeout bounds socket inactivity, not total generation or the whole run.
Existing max-iterations (default 6) and max-tool-calls (default 8) remain independent
limits. Ctrl+C propagates through model/tool observation, records cancelled
failure events, and exits the CLI with status 130. Completed conversation turns
remain saved; unfinished turns are not committed. Transport finally blocks close
connections when interrupted.

No automatic retry was added for any operation. Reads may often be repeatable,
but a timed-out side effect may already have succeeded, making an uncoordinated
retry duplicate external work. Safe retries require operation-specific idempotency
or recovery. A model making a new request after error feedback is an explicit
bounded loop iteration, not a hidden infrastructure retry.

### Assistant validation

Added failing tests before the event layer, agent/registry observation, timeout
configuration, CLI integration, and console privacy changes. Final Python 3.12
suite: 206 offline tests pass; Ruff lint and formatting pass for 59 Python files;
compileall and CLI help pass. Tests cover event order, IDs, durations, private data
exclusion, model errors and no retry, policy denial, handler/argument failures,
iteration caps, interruption/130, timeout propagation, trace/session inspection,
invalid IDs and event schemas, symlink protection, and trace write failure stopping
provider construction. Existing provider, skill, context, session, and policy
checks continue to pass.

Ran python -m examples.trace_demo. It wrote metadata-only synthetic traces for:
success (9 events, 2 model calls, 1 permitted tool), unavailable provider (4 events,
terminal provider_unavailable), handled policy denial (9 events, terminal success
after error feedback), and iteration limit (5 events, no tool executed). Responses
were scripted; no live model inference or network was used. Generated traces are
under ignored .vk_harness/events and may be inspected with the new events command.

Also ran the real CLI in a subprocess with the Ollama adapter constructed and a
mandatory context budget of 1. It exited 1 before inference and recorded exactly
session_started → session_failed with context_budget. A separate subprocess with
no model configuration successfully inspected that trace. No model call occurred.

### Learner validation pending

README contains the offline success/failure demo, live gemma4:12b tracing command,
trace/session inspection, timeout and iteration settings, a deterministic
pre-inference failure exercise, and Ctrl+C behavior. Live Lesson 9 results have
not yet been supplied.

Understanding question: Why should the harness avoid automatically retrying a
tool that might change external state, even when the previous attempt timed out?
Stop for learner validation; no subsequent lesson has started.


### Learner understanding — ambiguous timeouts and retry safety

The learner initially attributed the no-retry rule to policy. Clarified that
policy determines whether an action is allowed, while retry safety depends on
whether repeating it may duplicate an effect. A payment can succeed while its
confirmation times out, and another permitted attempt could charge twice.

The learner then correctly explained that a timeout does not confirm action
failure and retrying may change external state again. The precise concern is
that the action may already have succeeded; a blind retry can duplicate its
effect. Safe retry requires an operation-specific guarantee such as idempotency
or a reliable outcome check. The Lesson 9 understanding check is passed. Live
success/failure trace validation remains pending; no subsequent lesson has started.


## Lesson 10 — integrate and evaluate the local harness

### Transition and scope

The learner requested Lesson 10 after correctly explaining ambiguous timeouts and
retry safety. Proceeding is authorized. Live Lesson 9 traces were not supplied
and are not retroactively claimed as learner validation.

Read Lesson 10 and showed the actual runtime module structure before implementing
the evaluation. Traced the model/tool feedback path and identified the existing
persistence constraint: version 1 stores completed text turns, while tool messages
and continuation reasoning stay in memory. The Atlas sample has only a README
and greeting function, plus guidance/skill files; it has no HTTP request handler.
A grounded explanation must state that absence, while the harness's own request
path is explained separately.

Added examples/integrated_session.py and five integration tests, plus the detailed
docs/lesson-10-evaluation.md guide and README entry. Production runtime modules,
provider contracts, permissions, and session format are unchanged. No blocking
runtime defect required a fix. The example composes existing APIs and saves only
the completed question/final-answer pair using SessionStore; it does not add
resumable agent checkpoints or persist tool output as conversation state.

### Evaluation workflow and reports

The exercise uses the exact lesson task: inspect the sample repository and
explain its structure, major components, and application request path. It loads
workspace AGENTS.md and explicitly selects repository-explainer, constructs the
same read-only registry/policy, creates a new persisted Session and linked event
trace, assembles context, and runs observed/usage-tracked provider calls through
AgentLoop. Final user/assistant text is saved only after completion. Fatal model
or limit failure leaves the new session empty and records terminal failure.

The report includes configured provider/model, session/trace IDs and stored-state
paths, saved-turn and model-call counts, actual tool outcomes, inspected filenames
from successful real read results, denied calls/failure stages, configured and
included guidance/skill metadata, per-call context reports, usage gaps, and answer.
This explicit application report may show answer text and evidence filenames;
metadata events still omit prompts, file contents, paths, arguments, and reasoning.
A completed loop/save is not an automatic grade of model accuracy or task quality.

Default mode injects FakeProvider. Tool choices and final explanation are scripted,
but workspace reads, policy, context building, usage tracking, event writes, and
session writes execute for real. --live explicitly constructs configured local
Ollama via the existing provider factory; it rejects a different provider for
this local exercise and downloads no model. Live invocation is offered, not run.

### Actual offline result

Ran python -m examples.integrated_session. It created session
e27ec47f6e5046a692add161b057bef1 and trace c7afbb962baf4605824337b27fcf29a0.
Transcript location: .vk_harness/lesson10/sessions/e27ec47f6e5046a692add161b057bef1.json.
Event location: .vk_harness/lesson10/events/c7afbb962baf4605824337b27fcf29a0.jsonl.

The run made three scripted provider calls. It actually executed list_files(.)
once, then read_file(README.md) and read_file(hello.py). All three succeeded; no
calls were denied and no failures occurred. One completed text turn was saved.
One stable system message, root Project Atlas guidance, and repository-explainer
metadata/body were included per call. Context sizes were 3325, 3954, and 5069
normalized JSON characters, within budget 12000. Fake responses reported no token
counts: three responses and three missing input/output/cached-input reports, with
zero summed reported tokens and zero cache hits. These are not live token metrics.

Reloaded the saved state independently: one completed turn and 17 linked events,
ending session_finished, with completed tools list_files/read_file/read_file.
Generated state remains in the ignored .vk_harness directory. The guide records
this point-in-time run; subsequent invocations get fresh identifiers.

### Integration verification

Tests were added first and initially failed because the evaluation module was
absent. The five passing integration cases verify: complete real reads with
selected guidance/events/persistence; outside-path denial without returned data;
model failure without partial-turn commit; iteration exhaustion without dispatching
the final batch; and a fresh-provider text follow-up after reloading the transcript
and reconstructing guidance. Network transport is not used in the fake exercise.

Final full suite: 211 offline tests pass on Python 3.12. Ruff lint and formatting
checks pass for 61 Python files; compileall and example CLI help pass. No live
model inference was run for Lesson 10.

### Saved/rebuilt state and comparison

Session JSON saves ID, provider/model selection, and completed user/final answer.
Events persist separately and are not replayed to the model. System instruction,
workspace guidance, selected skills, active context, policy/registry, endpoints,
timeouts, and usage trackers are reconstructed on a later invocation. Tool-call
continuations are not resumed. The guide gives a live-created text-session resume
command and explains that default CLI factory selection does not reopen fake
transcripts without explicit fake-provider injection.

The guide distinguishes implemented provider/usage/context/tool/policy/session/event
seams from future response caching, MCP, retrieval/summarization, streaming, real
enterprise adapters, writes/shell/network tools, and durable agent checkpoints.
Existing workspace policy is application enforcement for supported tools, not OS
isolation of arbitrary Python or universal secret/hard-link detection.

Compared relevant concepts using primary documentation: Pi skill metadata versus
lazy body loading and extension provider/tool seams, and Goose MCP-connected
tools/model connections/saved conversations. Our explicit local skill format,
in-process Python registry, and completed text snapshots do not claim compatibility
or feature parity. References are linked in the guide: docs.pi.dev/latest/skills,
docs.pi.dev/latest/extensions, and github.com/aaif-goose/goose#readme.

### Learner validation pending

Run the optional --live exercise with installed gemma4:12b, inspect the actual
reported tools/evidence and trace, then inspect the persisted text exchange.
Assess groundedness and adherence separately from successful execution. No live
Lesson 10 result has been supplied.

Ask the learner to explain: (1) tool-result feedback and loop stopping; (2) where
to add a provider and a permitted tool; (3) saved history versus rebuilt active
context; and (4) enforced policy despite conflicting model/project/skill requests.
Stop and wait for feedback; no subsequent lesson has started.


### Learner feedback — Lesson 10 architecture check

The learner correctly explained that the harness executes tool calls and sends
the results back so the model can generate its final answer. They also correctly
identified policy as the enforcement of safety/workspace boundaries despite
conflicting instructions, for the supported registered workspace tools.

The learner suggested adding providers/tools as CLI commands. Clarified that the
CLI is an entry point: a provider is implemented as an adapter under providers/
with complete(ModelRequest) returning normalized ModelResponse and wired through
the provider factory. A tool is a Python callable plus ToolDefinition registered
with ToolRegistry, subject to policy. A new CLI command is not required for either.

The learner correctly associated saved history with SessionStore and active
context with ContextBuilder, but described context as applying to the current
session. Clarified that active context is assembled per model call; the same
session or agent run can have multiple differently assembled requests, while the
full completed transcript remains saved separately.

Understanding checks 1 and 4 are passed. Corrections to 2 and 3 have been supplied;
learner confirmation of those distinctions remains pending. Live Lesson 10
validation has not been supplied. No subsequent lesson has started.


### Learner confirmation — Lesson 10 understanding checks passed

The learner confirmed understanding after the provider/tool implementation seam
and per-model-call context clarifications. All four Lesson 10 understanding checks
are now passed: tool-result feedback and loop limits, provider/tool extension
points, saved history versus active context, and enforced workspace policy.
Earlier pending confirmation for checks 2 and 3 is superseded. Offline integration
remains verified with 211 passing tests. No live Lesson 10 Ollama evaluation result
has been supplied; the offered optional live run remains unvalidated.

## Lesson 11 — enterprise LLM gateway adapter

Date: 2026-11-22. Implementation and offline verification complete; learner and
real-gateway integration validation pending. No later lesson is implemented here.

### Starting point and duplicate-implementation check

The learner requested lesson 11 and then asked to avoid repeating anything already
implemented. Inspection of the provider directory, factory, tests, README, and lesson
prompt showed that only Ollama was registered as a live provider. FakeProvider supplied
offline scripted responses. Gateway authentication, destination configuration, and
Chat Completions translation were absent; no lesson 11 code had been changed at the
time of that check, so there was nothing to revert.

The prior lessons' implementation and understanding-check history are recorded above.
Lesson 10 understanding checks passed, but its live model exercise remains unvalidated.
The later Yoke reliability work already supplied the common runner, explicit completion
statuses, bounded transport, context/feedback budgets, persisted tool turns, and private
metadata events. The pre-lesson-11 baseline passed 252 offline tests. Those mechanisms
were reused rather than implemented again.

### Fundamental concept and selected protocol

An enterprise gateway is an intermediary between the harness and model backends.
It can provide centrally operated access, routing, limits, and policy. An adapter
translates our stable model request/response interface into that intermediary's API;
neither the runner nor a local tool handler should parse gateway-specific JSON.

No organization-specific gateway specification, endpoint, or credential was supplied.
The teaching baseline is the non-streaming OpenAI-compatible Chat Completions subset.
This is a concrete implementation tested against fake services, not proof that a
particular enterprise deployment implements the same contract.

Primary references used for the wire contract:

- [Chat Completions create](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create): messages, function-tool schemas, JSON-encoded arguments, call/result IDs, choices, and finish reasons.
- [Authentication overview](https://developers.openai.com/api/reference/overview): bearer credentials supplied separately from model input.
- [Completion usage fields](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/list): reported prompt/completion counts and cached-input details.

The adapter maps returned text, model identifier, finish reason, tool calls, and usage
into `ModelResponse`. `prompt_tokens` becomes input usage; `completion_tokens` becomes
output usage; `prompt_tokens_details.cached_tokens` remains a subset of input usage.
Missing counts remain unknown. A length finish reason stays `LENGTH` even with tool
calls, so the existing runner can reject a truncated batch before execution.

### Modules and request lifecycle

| Module | Lesson 11 responsibility |
| --- | --- |
| `yoke/providers/gateway_config.py` | Validate approved HTTPS origins, API base, bearer credential, and explicit tool support |
| `yoke/providers/gateway.py` | Translate requests and normalize responses/errors through `complete(request, context=...)` |
| `yoke/factory.py` | Register `gateway` alongside the unchanged Ollama default |
| `yoke/events.py` | Allowlist fixed gateway failure codes, with no credential or payload logging |
| `examples/gateway_demo.py` | Inject a fake service transport into the real provider/runner/tools/usage/events path |

```text
explicit provider selection + approved destination + environment credential
  → factory → usage/observation wrappers → GatewayProvider
  → shared bounded HTTPS transport → gateway service
  → validate choices/message/calls/usage → normalized ModelResponse
  → existing TurnRunner → registry validation and policy → trusted handler
  → ID-correlated tool feedback → next gateway request → final response
```

Credentials and gateway-specific configuration stay outside generic `Settings` and
saved sessions. `GatewayConfig.from_env()` reads process environment; Python callers
with a separate configuration mapping can inject `GatewayConfig.from_env(mapping)`
and a transport explicitly. Provider construction validates the destination before
any HTTP operation. The configured API base is used as a prefix; `/chat/completions`
is appended, without an implicit `/v1` or any hard-coded public model endpoint.

### Configuration and enforced boundaries

`MODEL_PROVIDER=gateway`, `MODEL_NAME`, and `MODEL_BASE_URL` select the service.
`GATEWAY_ALLOWED_ORIGINS` is a required comma-separated list of exact HTTPS origins;
default port 443 is normalized. `GATEWAY_API_KEY` is a required bearer credential
with no whitespace/control characters and at most 8192 characters. It is hidden from
the config record's normal representation and added only to the authorization header.
`GATEWAY_SUPPORTS_TOOLS=0` is the default; use `1` only after confirming model/gateway
support. There is no universal gateway capability-probe endpoint in this baseline.

Ollama remains the default. Selecting gateway with missing or invalid configuration
fails, with no cloud or Ollama fallback. HTTP, unapproved origins, wildcard origins,
URL credentials, queries/fragments, encoded/ambiguous paths, and header-injecting
credentials fail before dispatch. The existing transport keeps TLS verification,
avoids environment proxies, refuses redirects, bounds actual response bytes, closes
connections on failures, and carries the same cooperative turn budget through I/O.

The trust boundaries are distinct:

- Operator configuration selects the destination and supplies the credential. A
  model/tool response cannot change them or enable tool capability.
- Gateway response data is untrusted: malformed choices, messages, arguments, IDs,
  non-finite/invalid usage, and duplicate batch IDs are rejected before tool dispatch.
- Tool requests remain proposals. Their structured arguments pass through the same
  advertised-tool gate, schema validation, and local policy as Ollama requests.
- Authentication grants access to the gateway; it does not grant workspace access or
  turn model instructions into authorization. Existing read-only restrictions remain.
- Explicit remote selection transmits the assembled context, potentially including
  project/skill guidance, conversation history, and permitted tool results. Tool
  capability is opt-in, but an ordinary remote text request also sends its context.

401/403 map to `gateway_auth`; 429 to `gateway_rate_limited`; other unsupported HTTP
statuses to `gateway_http_error`; malformed successful replies to `gateway_response`.
Service/connection failures and timeouts use the existing shared codes. Error bodies,
headers, raw exception messages, and endpoint values are omitted from normal diagnostics
and metadata events. No automatic retry is added, even after rate limiting or timeout.

### Offline verification and exercises

Lesson-specific tests cover destination/credential validation, text/tool wire formats,
argument decoding and IDs, normalized usage, truncation, malformed replies, safe error
classification, no retries, byte bounds, missing call IDs, factory selection, CLI
persistence, usage accounting, metadata privacy, and no local-provider fallback.
The gateway also runs the same reusable provider contract cases as Ollama and the
scripted fake. The full suite currently passes 274 offline tests; lint, formatting,
typing, and compilation are checked at completion. No real gateway inference was run.

Run the fake-service walkthrough, which needs no model or credentials:

```bash
python -m examples.gateway_demo
python -m examples.gateway_demo --scenario unauthorized
python -m examples.gateway_demo --scenario rate-limit
python -m examples.gateway_demo --scenario malformed
python -m examples.gateway_demo --scenario timeout
python -m yoke --event-dir .yoke/lesson11-demo/events events TRACE_ID
```

Expected success: `3 words.`, two model calls, one actual `count_words` execution,
reported usage, exit 0, and a trace ending in `session_finished`. Error scenarios
exit 1, report the fixed code and one HTTP attempt, and end in `session_failed`.
The transport is a Python fake; these are simulated service outcomes, not an actual
gateway, real authentication, or proof of enterprise policy enforcement.

For real integration, use the exact configuration commands in the root README,
substituting approved endpoint/model values and entering a scoped credential silently.
Start with a non-sensitive greeting in text mode. Confirm stdout, usage, and events;
then, only if supported, enable tool capability and test the compute-only word count.
Use the gateway administrator's diagnostic facilities for denied credentials,
entitlements, or routing errors; Yoke deliberately does not print raw response bodies.

### Limitations and validation status

Only bearer authentication, text messages, one response choice, and function tools
are supported. Gateway-specific headers, SSO/OIDC refresh, mTLS, custom CA/proxy
configuration, non-OpenAI wire formats, multimodal data, and streaming are not
implemented. Authentication expires/fails visibly; it is not silently refreshed.
Reasoning is not forwarded as a provider-specific wire field.

The allowlist is application configuration controlled by the caller, not a centrally
managed enterprise policy or protection against compromised Python code. Approved
private network destinations are allowed intentionally; OS/network egress controls,
identity/tenant authorization, data retention/residency, routing, and central audit
need real infrastructure and independent validation. No runtime dependency was added
for this narrow HTTP integration. No production-readiness claim is made.

Implementation and offline behavior are verified; learner validation and real
gateway compatibility remain pending. Understanding question: if gateway
authentication succeeds, why must a requested `read_file` still pass Yoke's local
tool policy? Stop here for feedback before any subsequent lesson.

### Assistant-run offline observations — Lesson 11

Ran all five documented fake-service scenarios. Success returned `3 words.` with
2 model calls and 1 tool execution; unauthorized, rate-limit, malformed, and timeout
runs each exited 1 after exactly 1 HTTP attempt and no tool execution. Their saved
traces were readable and ended with the expected success/failure status. These
runs used injected transports and made no real gateway request. The full 274-test
suite, Ruff lint/format checks, mypy, compilation, and lesson documentation links
passed. Temporary-copy mutations confirmed tests reject bypassing approved origins
and overwriting a length finish reason. Learner and real-service validation remain
pending; the understanding question above has not yet been answered.

### Learner validation — Lesson 11 understanding check passed

The learner correctly explained that successful gateway authentication does not
expand file access: `read_file` must remain within the configured workspace boundary.
Gateway credentials authorize model-service access; Yoke independently checks tool
registration, arguments, workspace containment, sensitive-path restrictions, and
read limits. Neither the gateway nor its model response grants additional permissions.

The lesson 11 understanding check is passed. This confirms the conceptual boundary,
not a live integration result: real-gateway compatibility and manual service validation
remain pending. No subsequent lesson has started.

### Learner verification — project execution limits

After reporting installation, context-budget, and iteration-limit failures, the
learner confirmed verification following the suggested restart with
`--max-iterations 12 --context-budget-chars 32000`. Record this as learner-reported
successful project execution following the fixes and configuration guidance.

The learner did not identify a provider, endpoint, model, trace, or exact task in
this confirmation. It does not establish real enterprise-gateway compatibility.
The lesson 11 understanding check remains passed; no subsequent lesson has started.

### Updated lesson 11 requirements — 2026-11-22

The learner requested rereading the revised prompt. The earlier adapter covered the
sample wire protocol, explicit selection, destination checks, fake transport, tool
conversion, timeouts, and malformed responses. The new explicit requirements exposed
missing credential-provider abstractions, configurable headers, separate 401/403
outcomes, and a fuller identity/compatibility exercise. Existing implementation was
extended rather than duplicated. Earlier claims that custom headers were unsupported
are superseded by this update.

Added `CredentialProvider`, environment and fake implementations, hidden credential
representations, optional timezone-aware expiry, and per-request acquisition.
Credential failures and known expiry stop before HTTP. No issuer, JWT parser, SSO
refresh, automatic retry, or provider fallback was added. The legacy Python config
credential remains supported as a static snapshot. Extra headers are validated and
immutable; all values in the diagnostic view are masked, including custom fields.
Unauthorized and forbidden now emit distinct safe codes; old `gateway_auth` trace
codes remain readable. Credential-provider errors do not expose their messages in
the user-facing model error or event fields.

The [revised lesson guide](lesson-11-gateway.md) explains model/provider/gateway,
authentication/authorization, API keys/bearer/short-lived credentials, gateway-side
enforcement, extension points, request lifecycle, sample JSON, compatibility gaps,
offline exercises, real integration checklist, and optional live procedure.
The real service contract has been requested without requesting secrets. Compatibility
with the learner's organization remains unverified. Local workspace policy continues
to govern file reads after gateway success.

All 286 offline tests pass, including credential/header injection, rotation, expiry,
redaction, separate denials, timeout, malformed responses, and tool conversion.
Ruff lint/format, mypy, and compilation also pass. The seven fake demo scenarios
were checked with no live model service. These observations are service simulations,
not proof of enterprise identity or authorization enforcement.

The earlier workspace-boundary understanding answer remains accepted. Revised
understanding question: why might a 403 require a model entitlement change rather
than credential renewal? Stop for validation here. Lesson 12 remains planned; its
draft test was withdrawn after the learner redirected the work, and no lesson 12
runtime behavior has been implemented.


### Lesson 12 — guardrails and privacy, 2026-11-22

The learner explicitly authorized lesson 12 after the revised lesson 11 update.
Reread the current prompt and inspected the provider factory, adapters, context and
source loaders, registry/policy, runner, conversation/session store, and events.
The current scope replaces the earlier retention-command proposal with a small
policy/inspection implementation and explicit documentation of retention gaps.

Implemented PrincipalContext, ResourceContext, PolicyDecision, PolicyEvaluator,
DataInspector, and AuditSink. The identity is the simulated tutorial-user; labels
are trusted whole-run operator configuration, never model/retrieved metadata.
Local processing permits public/internal/restricted; remote processing needs an
explicit label grant and always denies restricted. Read and tool permissions remain
independent of detector results and existing workspace boundaries. Writes return
approval_required; no write capability or approval grant was introduced.

DemoInspector detects synthetic keys, email-like text, and a configurable sample-ID
regex. Policy supports allow, redact, and deny. CLI enforcement covers source reads,
assembled requests, tool execution/results, input/replay, and output before display
or persistence. New turns store sanitized input and original inspected tool outcomes.
A resumed session needing redaction is refused before displaying its old history.
Low-level Python callers must compose the guards explicitly, as documented.

Missing decisions, unavailable evaluators/inspectors, and failed audit writes block
operations. Audits hold only operation, boolean decision, fixed reason, and version;
the bounded in-memory sink is inspectable through --debug-policy, not durable central
logging. Existing private trace events remain metadata only. No raw synthetic match
appears in demo output, audit records, or denial messages.

All 300 offline tests pass, including 14 new tests for policy decisions, grants,
missing policy, source/tool boundaries, injection, sensitive egress, output denial,
and redacted session persistence. Seven fake-provider scenarios exercise local
restricted success, remote restricted denial, explicitly granted remote internal
success, redaction, sensitive denial, unavailable policy, and output denial.
Ruff lint/format, mypy (37 modules), compilation, and changed doc links pass.
Existing fake-provider CLI tests now explicitly grant their synthetic data rather
than bypassing the new policy. No real model service was used or dependency added.

The [lesson guide](lesson-12-guardrails.md) teaches enforcement versus guidance,
authentication/authorization, source permissions versus content detectors, false
positives/negatives, trust boundaries, and storage/backup exposure. It documents
plaintext sessions, optional content printing, finite audit memory, manual retention,
and production gaps in identity, policy, classification, encryption, audit, and
infrastructure isolation. No comprehensive DLP or enterprise readiness is claimed.

Stop for learner validation. Understanding check: why does restricted-source
permission still apply when the detector finds no sensitive pattern?


### Lesson 12 learner validation

The learner confirmed that permission remains necessary even when the detector
reports no match. The source authorization versus detection understanding check is
passed. They explicitly requested lesson 13 next; infrastructure/real-gateway
validation is not inferred from this conceptual answer.

### Lesson 13 — local MCP server, 2026-11-22

Inspected ToolRegistry, ToolPolicy, guardrails, runner, provider selection, session
replay, and sanitized execution events. No MCP adapter existed. Used the official
maintained Python SDK 2.3.0 (an optional pinned extra), rather than implementing a
protocol client. Full check/CI setup installs the extra; base CLI help still works
without site packages. SDK dependencies were installed into the project virtualenv.
No third-party MCP server was installed or launched.

Implemented explicit configuration for exactly the bundled static read-only server.
The host uses isolated Python and SDK-managed stdio lifecycle. Discovery validates
the supported input contract and registers trusted metadata under
mcp_project_lookup_project_info. It does not grant invocation permission or accept
arbitrary server tools, commands, URLs, schema types, or resource links. The server
returns static synthetic topics, without reading workspace files or using a network.

Invocation traverses registry/schema validation, current tool/source policy,
argument inspection, SDK call, result validation/inspection, model feedback/egress,
and output checks. Missing policy cannot authorize discovery or invocation.
Connection and call waits are separately bounded; the SDK cleans up each short-lived
session/process. Unknown tools, unavailable servers, malformed results, timeouts,
and failed tools have fixed safe outcomes. Child stderr and raw parser diagnostics
are suppressed; traces and bounded policy audit contain metadata/reasons only.

Tests were written before each implementation slice. All 312 offline tests pass,
including 12 new cases covering fake boundaries, actual stdio, policy separation,
CLI/agent feedback, and sanitized traces. Ruff lint/format (90 files), mypy (39
modules), compilation, base CLI without SDK site packages, and documentation links
pass. The success and --deny demos were executed with the real bundled server and
scripted model; both traces ended normally, with successful lookup versus a recoverable
policy_denied result. No real model inference or remote MCP service was exercised.

The [lesson guide](lesson-13-mcp.md) explains host/client/server, discovery versus
invocation, MCP tools versus skills, local/remote trust, ownership, configuration,
optional installation, lifecycle limits, and the sensitive-result privacy scenario.
The adapter's post-decode byte bound is not an OS memory limit. Python process
permissions, SDK dependencies, finite local audit retention, and lesson 12 detector
limits remain; no production Jira, remote MCP, process sandbox, or enterprise-ready
integration is claimed. Stop for validation. Understanding check: why doesn't
successful tool discovery mean the agent is allowed to invoke it?

Lesson 13 packaging check: editable installation completed successfully; optional
MCP dependency metadata and real isolated-server invocation from a separate temporary
working directory were verified. No real model request was made.


### Lesson 13 learner validation

The learner explained that discovery reveals available tools while invocation needs
permission. Clarified that existing configured policy may supply permission without
a new prompt every time. The learner then requested lesson 14; the MCP understanding
check is passed. Live model/remote MCP validation remains unclaimed.

### Lesson 14 — typed task state, partial implementation

Read the current lesson prompt, inspected session/runner/policy/event interfaces,
and checked Beads availability. Neither bd nor beads is on PATH; common local binary
paths and this workspace's .beads directory are absent. Asked for explicit approval
to install Beads locally and initialize only a temporary tutorial database. No setup
approval has arrived, no Beads command was invoked, and no database was initialized.
Do not invent CLI syntax or claim a working Beads adapter without local verification.

Completed the independent slices: typed TaskStore/TaskStatus/TaskLink records,
in-memory fake, TaskService with source permission and separate mutation policy,
explicit trusted per-operation approvals, inspection, and sanitized audit decisions.
Task IDs, titles, notes, paths, and backend exceptions do not enter decision audits.
Generic Guardrails permissions do not implicitly allow the new task audit actions;
TaskService's policy must supply the decision. No model task-mutation tools or
arbitrary backend-command interface was introduced. No Jira operation was performed.

Store-qualified links persist in V3 only for linked sessions; unlinked snapshots
continue writing V2, while V1/V2 stay readable. Resume displays IDs and preserves
links without task access or action replay. Fake state is process-local and cannot
be mistaken for durable Beads state. Notes and dependency metadata remain separate
from the model context unless explicitly supplied under the usual data policies.

All 328 tests pass, including 16 new task cases: create/get/list/status/dependencies,
unknown tasks, policy/approval denial, sensitive input, audit/store failure,
commit-then-error ambiguity, link validation, and CLI resume. Ruff lint/format
(93 files), mypy (40 modules), compilation, and changed doc links pass. The synthetic
workflow ran with a scripted model and temporary session files. Its explicit
approvals cover only those fixed fake mutations.

An unexpected mutation error reports task_outcome_unknown without retry. A test
commits a creation then raises; the task exists although the caller lacks a success
response. Session persistence and task updates are not one transaction and do not
provide exactly-once semantics. The [lesson guide](lesson-14-tasks.md) documents the
available exercise, privacy failure scenario, migration, and remaining setup work.
Lesson 14 is incomplete until approved Beads setup, installed-interface inspection,
actual adapter implementation, and backend verification are complete.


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


### Architecture reorganization — 2026-11-23

The learner requested a standard directory structure before proceeding. Captured a
333-test baseline and moved implementation into src/yoke grouped by responsibility.
Runtime, core contracts/errors/transcripts, context/guidance, security, storage,
observability, providers/transport, tools, optional MCP, and tasks now have named
packages. Task records/protocols, memory adapter, policy, service and factory are
separate modules; storage imports only shared core task reference definitions. Tests mirror these
groups, with shared synthetic gateway builders in tests/support rather than imports
from another suite's test module.

Explicit root compatibility imports preserve provider/contracts/errors/AgentLoop/main
identities without import hooks or duplicate classes. Internal imports are canonical;
the current architecture guide and migration table supersede earlier historical
flat-module paths in these notes. CLI commands and V1/V2/V3 persisted formats remain
unchanged. Current docs/examples, SDK server launch path, CI checks and package
discovery use the new layout. An existing editable installation needs one refresh;
the workspace's virtualenv was refreshed and verified.

All 338 tests pass: every baseline behavior case plus five architecture checks.
Ruff lint/format (128 files), mypy (59 modules), compilation, editable installation,
wheel contents, isolated wheel CLI/type identity without third-party site packages,
installed CLI and real bundled MCP invocation outside the checkout, and local docs
links pass. Base runtime remains standard-library-only; MCP remains optional.
No live model service or external tracker was used, no user state was migrated, and
no commits were made because this workspace has no Git metadata. The source snapshot
and stale build/old egg metadata were preserved in temporary backup directories.
See architecture.md, migrations.md and decisions/0004-source-package-layout.md.

### Lesson 15 — Markdown knowledge retrieval

Source: `.codex/prompts/lesson_15.md`. Added `KnowledgeStore`/`KnowledgeHit` and a
local read-only keyword adapter in `src/yoke/knowledge`. Knowledge is independently
maintained evidence; sessions preserve completed conversation turns, and task stores
hold work status. Retrieving a note does not update a task or grant tool permissions.

`--vault-root` explicitly selects one Markdown/Obsidian directory for each invocation.
There is no discovery or default vault. The adapter reuses file policy and guarded
descriptor-relative reads; excludes private/hidden sources and symlinks; bounds files,
traversal, excerpts, results, and serialized retrieval context. Keyword ranking uses
case-insensitive name/content tokens, with source paths and line ranges retained.
No embeddings, vector/database service, cloud retrieval, or new dependency was added.

`ContextBuilder.for_turn` retrieves once and freezes evidence through model calls and
tool-feedback budgeting. Evidence is JSON-encoded and labeled untrusted at user level;
trusted instructions request source-path citations. Existing code still enforces tool,
workspace, mutation, and remote-egress permissions. Excerpts are not separately saved
in session snapshots; answers may quote them. Resume requires selecting the vault again.
Debug reports expose source metadata without excerpt bodies. Notes are not versioned.

The three synthetic notes cover Ollama, tool policies, and session persistence.
`python -m examples.knowledge_demo` displays real retrieved evidence and a scripted
cited answer. Tests cover matches/no matches, ranking and source lines, boundaries,
file/scan/result/context limits, injected instructions without expanded permissions,
once-per-turn retrieval, and fresh evidence on resume. This verifies plumbing, not
live-model relevance or citation accuracy. The [lesson guide](lesson-15-knowledge.md)
explains keyword/vector tradeoffs, chunking, provenance, whole-vault risks, and manual
validation. No live inference was run. Stop for learner validation before lesson 16.

Verification on 2026-11-26: 352 offline tests pass, including 14 new cases; Ruff
lint/format, mypy, compilation, help, documentation links, scripted evaluation, and
the offline knowledge demo pass. Existing tests remain enabled and unchanged.

### Lesson 16 — controlled workspace file edits

The learner asked for actual teaching alongside implementation. Explained in conversation
why a proposed diff does not modify a file; how unified-diff lines/hunks are read; why
permission and per-proposal approval are separate; why file changes invalidate approval;
and why atomic replacement is not isolation or an audit transaction. The learner
correctly answered that a changed target needs a fresh preview and approval.

Added `tools/edits.py` and `app/edit_cli.py`. `WorkspaceEdits` holds immutable proposals
bound to original bytes, file metadata, parent identity and one service instance.
The CLI reads a workspace draft, displays the diff, and defaults to preview-only.
Application requires --allow-writes plus exact CLI input apply. Rejection/EOF preserves
the target; interruption records rejection and cancels. No model is called, and no
write operation is registered with the model. Generic tool/guardrail writes stay denied.

Source permissions, inspection and bounded descriptor-relative I/O are reused.
Target traversal, absolute paths, sensitive names, symlinks, hard links, special modes,
binary/oversized data, changed contents/inodes/parents and forged/reused approvals are
denied. The service stages and fsyncs replacement text, rechecks preconditions, replaces
via a held parent descriptor, and syncs the directory. It preserves ordinary mode bits
and proposed UTF-8/newline bytes, not ownership, ACLs or extended metadata.

Event records add proposal_id and edit lifecycle types. They contain no file paths,
text, diffs or backend diagnostics. Pre-write audit failure blocks application;
post-replacement audit/sync failure reports edit_outcome_unknown. A regression verifies
that a second audit failure cannot mask an already uncertain write outcome. No retry,
rollback, exclusive-lock, process-isolation or transactional-audit guarantee is claimed.

The actual subprocess CLI demo rejects a disposable README change and confirms the
original, then approves a fresh proposal, inspects its bytes and prints both traces.
See [lesson 16](lesson-16-edits.md) for teaching, commands, stale-preview practice and
remaining races/platform limits. No shell, live model, PR, push, deployment or new-file
feature was added. Stop for learner exercise validation before lesson 17.

Verification on 2026-11-26: 372 tests pass (352 baseline plus 20 new edit/CLI cases),
with lint/format, mypy, compilation, CLI help, documentation links, scripted evaluation
and real subprocess demo passing. The learner understanding check passed. Existing
tests remain enabled; lesson 15 working-tree changes were preserved.

### Lesson 17 — local backup and restore

Source: `.codex/prompts/lesson_17.md`. Taught backup versus execution checkpoint and
code history, RPO versus RTO, operator-paused consistency, path-based secret exclusion,
and why a checksum-valid archive does not prove useful recovery. The learner correctly
answered that restoring a task link does not recover an external task database.

Inspection found configuration selected through environment and explicit JSON files,
V1/V2/V3 private session snapshots with store-qualified task references, metadata JSONL
events, bounded in-memory guardrail audits, workspace skill/guidance files, source code,
and injected/environment credential providers. Backup selects actual paths; it does
not discover custom stores or export process environment. Memory-only task/audit state
has no persisted file to recover. Beads/Jira integrations remain deferred.

Added `storage/backup_files.py`, `storage/backup.py`, and trusted `app/backup_cli.py`.
The CLI requires an explicit backup root/include list and paused-writer confirmation,
adds literal secret-subtree exclusions, and reports exact scope/skips. Dedicated backup
source access reuses no-follow descriptor walks while allowing explicitly selected
private sessions/events; no model-facing permissions are widened. Known credential
names, operational caches, `.git` and `.beads` are excluded before content reads.
Unrecognized secrets embedded in selected files remain a documented privacy limit.

Files/directories are inventoried, bounded, checked during reads, and re-inventoried.
This detects changes but is not a live snapshot, global lock or external transaction.
Stored ZIP archives contain a versioned manifest with timestamps, paths, sizes,
source modification times, SHA-256 and exclusions/scope. Validation rejects unsafe
paths, links, duplicates/case collisions, mismatched members, bad schemas/CRCs/hashes,
compression/encryption and excessive resource use. Checksums establish integrity
relative to the manifest, not authenticity against a malicious archive author.

Restore validates before creating a new private directory and writes files exclusively
through no-follow descriptors. Existing outputs/destinations are refused, and failure
can leave a partial new tree for inspection. Source ownership/permissions/ACLs and
empty directories are not reconstructed. No cloud upload, encryption, retention,
scheduling, credential recovery, external tracker export, or automatic cutover exists.

The offline demo captures a completed session with a synthetic task link, event trace,
skill, policy and code fixture. It confirms a sample `.env` credential is absent,
restores to a new tree, independently hashes restored files, loads session/links,
events and skills, and continues a scripted conversation. See the
[lesson 17 guide](lesson-17-backups.md) for the full teaching/exercise and enterprise
operational considerations. Stop for learner exercise validation before lesson 18.

Verification on 2026-11-26: 390 offline tests pass (372 baseline plus 18 new cases),
with lint/format, mypy, compilation, CLI help, local documentation links, scripted
evaluation and the recovery demo passing. The drill independently verified restored
bytes, session/task links, event/skill readability and a scripted resumed turn. The
understanding check passed; no external system recovery or live inference is claimed.

### Lesson 18 — explicit local and enterprise model routing

Source: `.codex/prompts/lesson_18.md`. Explained routing as a separate selection,
processing-permission and capability decision. A local outage must not silently send
assembled history, instructions, knowledge and tool data to a gateway. Models can
have different tool behavior, context capacity, latency and reliability despite a
common interface. Self-classification and filenames are not authorization; production
classification and entitlements need trusted services bound to real data and identity.

Inspected and reused Ollama loopback endpoints/tool probing, gateway approved origins,
credentials/tool gate, deterministic lesson 12 processing policy and bounded context.
Added providers/router.py with immutable ModelRoute settings/capabilities and a
ModelRouter implementing ModelProvider. The router fixes one selected route, checks
current egress policy/tools/context each call, constructs only that adapter lazily,
and preserves guarded input/output. No automatic retry or fallback exists. Revocation
is rechecked even when an adapter was already constructed.

Added trusted bounded route JSON and --route/--routing-config CLI integration. New
route-file runs default to local; legacy explicit provider settings remain supported.
Conflicting environment selection or saved-session provider/model changes fail clearly.
Credentials/grants are not fields in route JSON or persisted into sessions. The CLI
uses the lower of route/invocation context budgets; ModelRequest.normalized_characters
provides one canonical accounting rule shared with ContextBuilder.

Events add fixed local/enterprise route_name and selection/denial/failure types, without
prompts, source paths, model names, endpoint URLs, credentials or raw errors. Audit
failure prevents dispatch. Old traces remain readable via the optional field; old
readers may reject new trace fields/types. A routing selection is not proof of HTTP
execution or answer quality. Local policy labels remain tutorial operator input,
not verified source classification or enterprise entitlements.

The offline demo runs the same count_words task through a local fake and GatewayProvider
with an injected fake transport; both return 3 words with one real compute tool.
A denied enterprise case creates no adapter and makes no HTTP/tool calls. Actual
sanitized traces are persisted and inspected. The [lesson 18 guide](lesson-18-routing.md)
documents selection precedence, capability/context limits, safe exercises and future
cost/latency considerations. No real model, production classification/identity service,
automatic optimizer, new dependency or session migration was added. Stop for learner
understanding/exercise validation before lesson 19.

Verification on 2026-11-29: 409 offline tests pass (390 baseline plus 19 new cases),
with lint/format, mypy, compilation, CLI help, documentation links and five scripted
evaluation cases passing. The offline routing demo and real CLI event inspection pass:
two allowed routes answer 3 words using one compute tool each; denied enterprise
constructs no provider and makes zero HTTP/tool calls. Tests verify no local-outage
fallback, restricted remote denial, capability/context checks, policy revocation,
sanitized failure/events, route-file validation and resume binding. Learner validation
remains pending. All prior tests and lesson 15–17 changes were preserved.

### Lesson 19 — Docker packaging and final integration

The learner requested lesson 19 followed by end-to-end documentation. Explained images
versus containers, disposable writable layers, read-only host input and persistent
state volumes, container localhost, reproducibility limits and secret/isolation
boundaries. The learner correctly answered that replacement containers need to reuse
the persistent state volume. Official Docker guidance supports native Linux host
networking and opt-in Docker Desktop 4.34+ host networking; normal Ollama loopback
checks were preserved instead of allowing arbitrary bridge/remote endpoints.

Added a digest-pinned Python 3.12.16 multi-stage wheel build, .dockerignore allowlist,
non-root UID/GID 10001 runtime, private /state session/event paths and an offline
health check. No model weights, host state, credentials or optional MCP SDK are
included. Build stages use root for installation; the actual application runs non-root.
The smoke module invokes a fake model with real registry/runner/source reads, probes
write-open EROFS without writing bytes, and persists/reloads a dedicated synthetic session.

Actual Docker build and replacement-container runs passed with runtime networking
disabled, read-only root/input, dropped capabilities and no new privileges. The same
session advanced from one completed turn to two; each invocation produced a new
complete event trace. Runtime inspection confirmed UID 10001, state directory modes
0700, no copied workspace Git/environment/state paths and inaccessible root home.
The offline health check passed. Only Linux/arm64 was tested. No current explicit
local model was configured, so real host-Ollama inference/host-network settings were
not exercised or changed. No image was pushed and no service was deployed.

The final exercise composes TaskService/TaskStore, selected Markdown retrieval,
workspace reads, namespaced MCP policy, ModelRouter, sanitized events, completed-turn
sessions and backup/restore using fake external services. Both local and fake gateway
paths summarize the same fixture with cited note/file sources; outside reads,
unregistered writes and a narrower MCP policy probe are denied. Enterprise without a
grant constructs no adapter and sends no data. Source hashes remain unchanged,
restored state loads and task references survive; in-memory tasks are not a real
Beads database and are not restored. The default generated fixture root was moved
outside .yoke after the existing model file policy correctly rejected that ancestor;
a CLI regression preserves this boundary instead of weakening the policy.

The [Docker lesson](lesson-19-docker.md) contains build/run/persistence/networking
instructions and measured image evidence. The [end-to-end guide](end-to-end-harness.md)
consolidates the lesson progression, actual APIs/dependencies, request flow, state
ownership, fake-versus-real evidence and production gaps. Earlier historical notes
and decisions remain intact. Final learner validation remains pending.

Final verification on 2026-11-29: 416 tests pass (409 baseline plus seven new cases),
Ruff lint/format (156 files), mypy (70 modules), compilation, CLI help, local links
in 33 Markdown documents and five scripted evaluation cases pass. Actual Docker
build/health/permissions and replacement-container persistence/read-only checks pass.
Both allowed final integration routes complete with preserved sources and usable
restored session/task metadata; denied enterprise performs no provider calls. All
existing tests remain enabled. The final guide distinguishes this evidence from
unverified live inference, real Beads integration and enterprise production readiness.
