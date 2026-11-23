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
This workspace has no Git metadata or configured remote: the workflow is prepared
for GitHub, but no hosted run or branch-protection configuration is claimed.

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
