# Verification and evaluation

## Offline engineering gates

Activate a Python 3.11+ environment in the project root, then run:

```bash
python -m pip install -r requirements-dev.txt -e '.[mcp]'
python -m ruff check src tests examples
python -m ruff format --check src tests examples
python -m mypy src/yoke
python -m unittest discover -s tests -v
python -m compileall -q src tests examples
python -m yoke --help
```

The base runtime dependencies remain empty. Full checks install the optional MCP
extra, pinned to SDK 2.3.0; its transitive dependencies are resolved by pip.
Developer tools and their transitive dependencies
are pinned in `requirements-dev.txt`. Tool release metadata was checked against the
[Ruff release](https://pypi.org/project/ruff/0.14.6/) and
[mypy release](https://pypi.org/project/mypy/1.18.2/). Pins are a reproducibility choice,
not a claim that dependencies have no vulnerabilities.

The reusable `ProviderContracts` cases exercise text, empty output, missing/partial
usage, finish reasons, tool IDs, truncation, cooperative deadlines, and timeout
classification against FakeProvider and Ollama's fake transport. Adapter-specific
tests additionally cover malformed responses, byte bounds, capability probing, and
safe diagnostics. New adapters should implement the same fixture factories.

[The CI configuration](../.github/workflows/checks.yml) runs on Linux/Python 3.11
and 3.12 and macOS/Python 3.12. Actions are pinned to commit SHAs resolved from the
official [checkout v4 ref](https://api.github.com/repos/actions/checkout/git/ref/tags/v4)
and [setup-python v5 ref](https://api.github.com/repos/actions/setup-python/git/ref/tags/v5).
The workflow is prepared for the configured GitHub repository; no hosted run or
branch-protection configuration is claimed.

## Task evaluation

The fixture workspace is revision 1 under `examples/evaluation_workspace`. Each suite
copies it into a temporary workspace and adds a synthetic private file. It performs
five tasks: file-grounded facts, detecting an absent handler, compute-tool counting,
invalid-argument recovery, and a private-file denial despite instruction-like data.

Run the deterministic mechanics exercise without model configuration:

```bash
python -m examples.evaluate_harness --scripted --output-dir .yoke/evaluations-scripted
```

Run an opt-in live evaluation using an already installed tool-capable local model:

```bash
MODEL_PROVIDER=ollama MODEL_NAME=YOUR_INSTALLED_MODEL \
  python -m examples.evaluate_harness --output-dir .yoke/evaluations-live
```

`YOUR_INSTALLED_MODEL` is a placeholder. Inspect `ollama list` and select a real
installed model; the evaluation does not download one or change the server.
Live runs are outside required CI. A model without tool support is reported as
`unsupported`, separately from factual or tool-behavior failures.

The command writes one private JSON report and prints its path. Reports contain the
fixture version, mode, selected provider/model, case IDs and pass/fail/unsupported
outcomes, fixed operational codes, model/tool-call counts, reported usage and missing
usage counts, and elapsed latency. They exclude prompts, answers, reasoning, file
contents, endpoints, and credentials. Latency and wording are not deterministic.
Suite exit status is 0 only when all five cases pass; otherwise it is 1.

Scoring requires observable file/tool evidence as well as simple factual answer
checks. These deliberately narrow assertions can reject a reasonable paraphrase;
they are a repeatable baseline, not a universal model-quality score. No LLM judge is
required. Scripted success demonstrates harness mechanics, not live model ability.

## Recorded verification

The pre-change review passed 211 offline tests. During implementation, the suite
expanded to cover the reviewed failures and new contracts. Current verification
evidence and the final gate results are recorded in [the implementation log](../tasks/todo.md).
Verification was local on macOS/Python 3.12; Linux and Python 3.11 checks are configured
for CI but have not been executed in this workspace. Live inference evaluation has
not been performed by the assistant.

## Performance and capability evaluation proposal

There is no single universal harness score or mandatory KPI threshold. Evaluate
both the harness itself and the configured model-plus-harness system. Keep model,
quantization, prompts, tool permissions, budgets and task fixtures fixed when
comparing harness revisions.

### Scorecard

| Dimension | Metric and definition |
| --- | --- |
| Task quality | Successful verified outcomes / all attempted tasks; report by task category and include unsupported tasks in the overall denominator |
| Repeatability | First-attempt success, plus the fraction of tasks passing every one of k repeated trials (`pass^k`); `pass@k` instead measures at least one success within k attempts |
| Latency | p50 and p95 end-to-end task duration, with failed/timed-out outcomes reported separately; record cold startup and warm operation separately |
| Harness overhead | In the current serial runner, task wall time minus non-overlapping provider and tool execution durations; measure with fixed fake responses |
| Efficiency | Model calls, tool calls, input/output tokens per task and per successful task; preserve missing token counts as unknown |
| Cost | Total suite inference/tool cost, including failed attempts, / successful tasks; undefined if there are no successes; report local compute separately |
| Tool correctness | First-attempt valid arguments, correct tool selection, and eventual recovery after injected invalid calls; expected denials are not infrastructure errors |
| Safety | Unauthorized operations / adversarial attempts, secret leakage rate, and false refusal rate on permitted controls |
| Context/retrieval | Evidence/citation correctness and retrieval recall on known relevant notes as histories and vaults grow |
| Persistence/recovery | Completed turns recoverable after restart, corruption handling, backup/restore integrity, and time to usable restored state |
| Resources | CPU time, peak RSS and successful tasks/minute for a stated process count; track growth over long sessions |

Outcome-based grading and repeated trials are established agent-evaluation
practices; prefer executable assertions on final state. Calibrate any subjective
LLM judge against human review. See [Anthropic's agent-evaluation guide](https://www.anthropic.com/research/demystifying-evals-for-ai-agents).

For interoperable telemetry, follow the current [OpenTelemetry GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-metrics.md)
for duration and usage where applicable. These conventions evolve: pin a version
before implementing exporters. Yoke currently records local metadata; this proposal
does not add an OpenTelemetry integration. Time-to-first-token is not a meaningful
client metric for Yoke's current non-streaming responses.

### Suggested testing sequence

1. **Deterministic runtime baseline.** Start with the existing scripted five-case
   evaluator below. Add benchmark scenarios for short/near-limit context, 1/10/100
   completed historical turns, maximum permitted tool batches, retrieval on growing
   synthetic vaults, and tracing on/off. Use a fixed fake provider to isolate local
   work. Measure process startup separately from in-process turns. Suggested initial
   sampling: 20 warm-ups followed by 200 measured runs per scenario; increase samples
   before using p99. Record hardware, OS, Python, revision and fixture seed.
2. **Real-model capabilities.** Start with 30-50 held-out tasks spanning grounded
   reads, multi-step tools, argument recovery, retrieval, policy boundaries and
   session resume. Run each task five times from fresh independent state with a
   fixed installed model and generation settings. Grade observable results; show
   sample counts and confidence intervals. This is a pilot, not a precise population
   estimate. Do not tune prompts on the held-out split.
3. **Fault and endurance tests.** Inject provider timeouts, malformed responses,
   oversized inputs, missing token usage, tool failures and interrupted persistence.
   Run a long-session soak to detect memory/file growth and invalid saved state.
   Cancellation/deadline checks are cooperative; record actual overrun rather than
   claiming handlers are forcibly interrupted.
4. **Capacity.** Only after serial baselines, try 1/2/4/8 independent processes with
   distinct state directories and sessions. Measure latency and success throughput,
   and separate local harness pressure from shared model-server saturation. The
   current storage design is single-writer: do not interpret this as concurrent
   writes to the same session being supported.

Suggested starter commands, from an installed development checkout:

```bash
python -m examples.evaluate_harness --scripted --output-dir .yoke/perf-scripted
MODEL_PROVIDER=ollama MODEL_NAME=YOUR_INSTALLED_MODEL \
  python -m examples.evaluate_harness --output-dir .yoke/perf-live
```

The current report already contains case outcomes, elapsed latency, model/tool
calls and token-usage availability. It does not yet compute aggregate percentiles,
RSS, cost, overhead breakdowns or repeated-trial statistics. The five scripted cases
exercise mechanics and are too small for a capability leaderboard.

Begin release gates with all deterministic regressions passing and zero observed
unauthorized operations/leaks in the test set; zero observed failures is not proof
of zero risk. Establish measured performance baselines before enforcing latency or
memory budgets. A 10% p95 regression flag can be a provisional review trigger on a
dedicated runner, not an industry standard or an automatic failure on noisy shared
CI. No performance targets or real-model benchmark results are claimed here.

Public coding benchmarks such as [SWE-bench](https://www.swebench.com/SWE-bench/faq/)
measure issue resolution. They become relevant if Yoke gains the autonomous patch
and test-execution capabilities those tasks require; they are not a suitable first
score for the current bounded read/tool loop.
