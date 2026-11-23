> Historical lesson material from the pre-Yoke baseline. Package names, test counts,
> and runtime limitations below describe that lesson. For current behavior, see
> [the Yoke README](../README.md) and [migration guide](migrations.md).

# Lesson 10: integrated harness evaluation

This exercise composes the existing interfaces. It adds an example and integration
tests; it changes no production runtime module, provider contract, policy, or
session format. The default run uses scripted responses. Live Ollama evaluation
is offered separately and has not been run by the assistant.

## Actual module structure

```text
vk_harness/
  __init__.py, __main__.py
  cli.py                       CLI, text sessions, agent command, event inspection
  config.py, factory.py         settings and explicit adapter selection
  provider.py                  ModelProvider and shared normalized request/response types
  providers/
    __init__.py
    ollama.py                  Ollama serialization, capability checks, normalization
    fake.py                    scripted offline provider and captured requests
  transport.py                 HTTP request, socket timeout, connection cleanup
  conversation.py              text turns and full transcript commits
  sessions.py                  Session, SessionStore, private JSON snapshots
  agent.py                     bounded model/tool feedback loop
  context.py                   required instructions, selected history, tool groups, budget
  instructions.py              bounded root AGENTS.md loading
  skills.py                    metadata discovery and explicit body loading
  policy.py                    registered-tool and workspace path constraints
  tools/
    __init__.py, __main__.py
    registry.py                definitions, argument checks, policy gate, dispatch
    builtin.py                 count_words, get_current_time, file tool registration
    workspace.py               bounded descriptor-based reads and listings
    options.py                 shared workspace configuration
    cli.py                     direct tool invocation
  usage.py                     reported tokens, missing counts, cache provenance
  events.py                    event schema, recorder, observation wrapper
  event_store.py               private local JSONL storage and inspection
```

`examples/integrated_session.py` assembles these components for this evaluation;
`tests/test_lesson10_integration.py` tests the resulting workflow. There is no
separate production runtime hidden in the example.

## The task and one actual request lifecycle

The exercise sends this request:

> Inspect the sample repository and explain its structure, major components, and
> the path a request follows through the application.

The workspace is `examples/workspace`. Its README and `hello.py` describe a
synthetic greeting example. It contains no HTTP handler or agent runtime. A correct
explanation should identify that absence rather than invent an application
request path. The function's hypothetical execution is `name → greet(name) →
greeting string`; it is inspected as text, never executed by these tools.

The harness's own request path is distinct:

1. Construct workspace policy and its read interface. Load root `AGENTS.md`, discover
   metadata, and explicitly select `repository-explainer`.
2. Create a new Session and EventRecorder linked to its ID. Save the empty session
   before attempting inference.
3. Assemble the stable system instruction, project guidance, selected skill body,
   current request, and registered tool definitions with ContextBuilder.
4. Call ObservedProvider → UsageTrackingProvider → ModelProvider. In live mode,
   factory selection creates OllamaProvider, which calls HTTP transport and
   normalizes the reply. Offline mode injects FakeProvider at the same interface.
5. For structured calls, validate the advertised name and arguments, enforce
   ToolPolicy, and invoke the registered read-only implementation. Emit policy
   and tool outcome events without copying arguments or file contents.
6. Append assistant tool requests and corresponding tool results to the current
   in-memory message chain. Assemble context again and call the model again.
7. On a final answer, save only the original user request and final assistant text
   using the existing version 1 text-session format. Finish the event trace.
8. Produce an explicit evaluation report containing identifiers, state locations,
   actual tool outcomes and inspected files, context metadata, usage, and answer.

The offline run actually performed:

| Model call | Scripted response | Tool operations actually executed |
| --- | --- | --- |
| 1 | Request a directory listing | `list_files(path=".")` |
| 2 | Request both evidence files | `read_file(path="README.md")`, then `read_file(path="hello.py")` |
| 3 | Return the final explanation | None |

Tool choices and final prose were scripted; file operations were real, with the
same validation and policy used in normal execution. This checks integration,
not the reasoning quality of Gemma or its adherence to the skill.

## Recorded offline evidence

The assistant's first standalone evaluation completed with:

- Session ID: `e27ec47f6e5046a692add161b057bef1`.
- Trace ID: `c7afbb962baf4605824337b27fcf29a0`.
- Transcript: `.vk_harness/lesson10/sessions/e27ec47f6e5046a692add161b057bef1.json`.
- Events: `.vk_harness/lesson10/events/c7afbb962baf4605824337b27fcf29a0.jsonl`.
- Three model calls, three successful tool executions, one saved completed turn,
  no denied calls, and no failures.
- One required system message on every call; root Project Atlas guidance; selected
  metadata name `repository-explainer`, description “Explain a repository's purpose
  and files using evidence from permitted read tools.”
- Context sizes: 3,325 → 3,954 → 5,069 normalized JSON characters, within the
  existing 12,000-character budget. These are not tokenizer measurements.
- Three returned responses, with all input/output counts unreported. Ledger sums
  are zero and missing counters are three; zero is not evidence of free inference.

These generated state files are under the ignored `.vk_harness/` directory, not
tracked source. New runs generate different IDs. The report printed by the example
is application output: it intentionally includes the answer and inspected file
paths. Event files remain metadata-only and omit those contents.

The additional fake-provider tests verify denied outside reads, unavailable model
failure, iteration exhaustion before executing the final batch, and reloading a
completed transcript with a fresh provider and rebuilt guidance. A denied tool
can be handled and still yield a final answer. A fatal model/limit failure leaves
the new session empty and emits `session_failed`, without saving a partial turn.

## Saved state versus rebuilt state

| State | Persists? | On restart |
| --- | --- | --- |
| Session ID, provider/model selection, completed user/final-answer pair | Yes, session JSON | Load by session ID |
| Execution events and their trace/session IDs | Yes, separate JSONL files | Inspect; they are not model messages |
| System instruction | Application code | Reapply through ContextBuilder |
| Project guidance and skill files | Workspace source files | Reload from the explicit workspace and reselect the skill |
| Active tool calls/results and continuation reasoning | In memory only | Not reconstructed by text-session resume |
| Active context selection | Derived per model call | Rebuild under the current budget |
| Usage tracker, counters, registry, policy, endpoint and timeout | Runtime configuration/state | Recreate for the new invocation |

The example's persisted question/final-answer pair supports **text follow-up**.
It does not checkpoint or resume the agent loop, restore tool output, persist
usage totals, or make model calls and disk saves one transaction. A crash after
inference but before the transcript save can leave an empty session. Configuration
and guidance loading precede trace creation, so early setup errors may have no
trace. A hard kill can leave a trace without a terminal event.

## Run the evaluation

From the repository root with the virtual environment active:

```bash
python -m unittest discover -s tests -p test_lesson10_integration.py -v
python -m examples.integrated_session
python -m vk_harness --event-dir .vk_harness/lesson10/events events TRACE_ID_FROM_REPORT
python -m vk_harness --session-dir .vk_harness/lesson10/sessions list
```

Expected offline report: `status: completed`, `provider: fake`, `model_calls: 3`,
`saved_turns: 1`, three successful tools, `inspected_files: [README.md, hello.py]`,
`denied_calls: 0`, and an empty failures list. Fake responses are not live results.
Reopening a fake transcript with a provider requires the same explicit dependency
injection used by the tests; the regular CLI does not bundle a fake provider factory.

For the **optional live run**, use your installed model and configured local URL:

```bash
MODEL_PROVIDER=ollama MODEL_NAME=gemma4:12b \
  python -m examples.integrated_session --live --output-dir .vk_harness/lesson10-live
python -m vk_harness --event-dir .vk_harness/lesson10-live/events events TRACE_ID_FROM_LIVE_REPORT
```

This creates a new session, uses the local Ollama adapter, and reports the tools
the model actually requested. It downloads no model. Transport remains restricted
to loopback HTTP(S). Set `MODEL_REQUEST_TIMEOUT` if the existing 120-second socket
inactivity timeout is insufficient. The example retains the existing default
iteration, batch, and context limits. No automatic retries are added.

For a live-created transcript, resume a text conversation with:

```bash
python -m vk_harness --session-dir .vk_harness/lesson10-live/sessions \
  --event-dir .vk_harness/lesson10-live/events --trace \
  --workspace-root examples/workspace --skill repository-explainer \
  resume SESSION_ID_FROM_LIVE_REPORT
```

At `you>`, use `/history` to inspect the stored exchange, or ask a text follow-up.
This text-only resume does not enable new file reads or resume agent execution.
The saved model choice is reused with the current endpoint configuration.

Evaluate the live result against actual evidence:

- Did it really list/read the relevant files? Inspect `tools` and `inspected_files`;
  do not accept citations in prose as proof of a read.
- Does its explanation fit the small Atlas sample and acknowledge missing request
  handling, rather than confusing the sample with the harness runtime?
- Do the context reports show the system, project guidance, and selected skill?
- Were calls denied or failures handled? Does the trace match the final status?
- Does the completed user/final-answer pair appear under the reported session ID?

`status: completed` means the loop and save completed. It does not certify answer
accuracy, goal satisfaction, or perfect skill adherence. Live results have not yet
been supplied and no live inference was run by the assistant for this lesson.

## Implemented boundaries and limitations

Implemented features include provider-owned normalization; Ollama and fake adapters;
bounded model/tool iteration; registered compute/read/list tools; workspace policy;
selected context; explicit project/skill guidance; reported usage/cache provenance;
completed text-session persistence; local events, inspection, and cancellation.

Policy checks tool registration, argument shape, allowlists, root containment,
sensitive path names, file types, and size/list limits. Descriptor-based reads
reduce symlink-swap races. Project/skill text cannot change these checks. These
are application checks for the supported tools, not OS isolation of arbitrary
Python. Trusted developer-supplied tool code can perform its own I/O; private-name
filters are not content-based secret detection, hard-link provenance checks, or
a guarantee against every concurrent filesystem change.

The input budget is approximate; there is no exact tokenizer or output reservation.
Socket timeout is not an overall deadline. Model quality and tool/skill adherence
vary. The registry executes Python functions in process and does not implement MCP.
Only Ollama is a bundled live adapter; a real enterprise gateway still needs one.
A real response cache, automatic skill selection, summarization, retrieval, durable
agent checkpoints, streaming, writes/shell/network tools, distributed telemetry,
and multi-writer storage are future ideas, not implemented features.

To add a provider, implement `ModelProvider.complete(ModelRequest) -> ModelResponse`
in `providers/`, normalize that provider's JSON there, and pass its constructor in
an explicit factory mapping through the existing `provider_factory` injection.
No caller-side parsing of gateway payloads belongs in AgentLoop or the usage layer.
To add a tool, define its parameters and trusted access metadata and register the
callable with ToolRegistry before the loop advertises definitions. Review its
implementation and policy needs; a skill is not a tool registration mechanism.

## Relevant Pi and Goose concepts

Pi similarly separates short skill metadata from full task instructions and can
load bodies when needed. Our registry uses explicit selection and a local
`skill.json`/plain `SKILL.md` format, rather than claiming Pi/Agent Skills format
compatibility. Pi extensions can register tools and providers; our corresponding
seams are the Python registry and provider factory. See [Pi skills](https://docs.pi.dev/latest/skills)
and [Pi extensions](https://docs.pi.dev/latest/extensions).

Goose connects tools and data through MCP and supplies model connections and
saved conversations. The comparable concepts here are ModelProvider, tool
dispatch, and SessionStore, implemented as a smaller in-process Python exercise.
We do not implement MCP or a Goose-equivalent agent backend. See the
[Goose project README](https://github.com/aaif-goose/goose#readme).

## Understanding and feedback

Before finishing the lesson, explain in your own words:

1. Why the agent loop sends tool results back to the model and what stops the loop.
2. Where you would add an enterprise gateway provider and a new permitted tool.
3. Which state survives restart, and how saved history differs from active context.
4. What policy enforces even if project instructions, a skill, or the model asks otherwise.

Share the evaluation results and any confusing behavior. Stop here for feedback;
the live evaluation and understanding check remain pending.
