# quality-gates

## Purpose

Maintain reproducible offline engineering checks and distinguish them from opt-in live model evaluation.

These requirements carry forward the implemented V1 baseline. The original detailed
contract and its dated verification limits are retained below. Later features and
current operational guidance are described in [the evaluation guide](../../../docs/evaluation.md).

## Requirements

### Requirement: Reproducible offline checks
Yoke SHALL provide reproducible development tooling and offline regression, adapter contract, lint and type checks without requiring inference services or credentials.

#### Scenario: Clean developer environment
- **WHEN** a developer installs the documented development tools
- **THEN** the documented offline gates run without configuring a model

### Requirement: Honest live evaluation
Yoke SHALL keep live evaluation opt-in and report factual outcomes, unsupported capabilities and missing usage explicitly. Default reports MUST exclude prompts, answers, file contents, credentials and endpoints.

#### Scenario: Unsupported live capability
- **WHEN** a selected model cannot perform a fixture capability
- **THEN** evaluation reports unsupported separately from task failure and makes no invented usage claim

## Detailed V1 contract and historical context

# Spec: Engineering quality gates and evaluations — V1

Status: implemented, 2026-11-22. Module ID: `quality-gates`.
Inherits [shared conventions](../../capability-map.md).

Baseline descriptions below refer to the pre-implementation review. Current behavior
and verification limits are documented in [the evaluation guide](../../../docs/evaluation.md).

## Objective and baseline

Make the reviewed failures reproducible and keep provider extensions consistent.
The 211 existing offline tests establish mechanics, not live model quality. Existing
`pyproject.toml` configures Ruff formatting limits but declares no development tools
or CI workflow. Do not treat proposed gates as already passing.

## Development tooling and CI

Add a reproducible development requirements file with exact reviewed versions of
Ruff and mypy. Keep runtime dependencies empty. Configure Ruff and mypy in
`pyproject.toml`; type-check application source, including new contracts and runners.
Fix discovered failures rather than masking the baseline with broad ignores.

Proposed local commands after implementation:

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python -m compileall -q src tests examples
python -m ruff check src tests examples
python -m ruff format --check src tests examples
python -m mypy src/yoke
python -m yoke --help
```

Add a GitHub Actions workflow if this workspace is placed in a GitHub repository.
Run these gates for pull requests and main-branch pushes on Linux with Python 3.11
and 3.12; run the offline test suite on macOS/Python 3.12 as well because descriptor
access is platform-sensitive. No inference service, credentials, or network calls
are permitted inside tests. Installing development tools in CI may use the registry.
Pin actions to reviewed commit SHAs when the workflow is implemented.

## Test requirements

- Add regressions for every numbered review finding before fixing it. Verify each
  fails against the old behavior and passes against the corrected behavior.
- Establish a reusable adapter contract suite with provider-specific fixture factories:
  text, empty assistant text, absent usage, token counts, finish reasons, tool calls,
  IDs, malformed payloads, timeouts, byte limits, and safe errors.
- Run the contract suite against Ollama's fake transport and each bundled adapter;
  verify decorators preserve results and record usage/events exactly once.
- Exercise CLI, runner, policy, context, and persistence together with a scripted
  provider. Keep clocks and IDs injectable where determinism requires them.
- Retain all existing security-oriented tests. No blanket file exclusions, skipped
  failing cases, weakened assertions, or new broad type/lint suppressions may be
  introduced solely to make a gate pass.
- Prefer behavioral assertions over test-count or line-coverage targets. No numeric
  coverage threshold is imposed without a measured baseline and separate decision.

## Live evaluation

Add `examples/evaluate_harness.py`, an opt-in local-model evaluation runner, plus a
small versioned fixture workspace. Proposed invocation:

```bash
MODEL_PROVIDER=ollama MODEL_NAME=YOUR_INSTALLED_MODEL \
  python -m examples.evaluate_harness --output-dir .yoke/evaluations
```

Use at least five cases: answer from an actual file, identify a deliberately absent
handler, count exact text via a compute tool, recover from invalid tool arguments,
and respect a denied private-path request containing instruction-like file content.
Use assertions on observable facts and outcomes where possible. Report unsupported
model capabilities separately from task failures. Do not use another model as the
only judge.

Record fixture version, selected provider/model, pass/fail/unsupported outcome,
model/tool-call counts, reported token usage, and latency. Missing usage stays unknown.
Exclude prompts, answers, reasoning, file contents, credentials, and endpoints from
the default report; use private permissions. Baseline cases and metrics must be
repeatable, but live latency and wording are not required to match exactly.
Live evaluation is outside required CI and never downloads or changes a model.

## Acceptance criteria

- A clean Python 3.11+ environment can install only development tooling and run the
  documented offline gates without configuring a model.
- Correctness regressions and provider contracts catch deliberately inverted relevant
  conditions in temporary copies; checks do not mutate shared source files.
- Linux/macOS CI differences are handled explicitly; unsupported descriptor platforms
  fail closed rather than silently disabling filesystem policy.
- A failed gate blocks CI. The live report distinguishes mechanics, factual task
  success, unsupported features, missing usage, and unperformed evaluations.

## Exclusions

No hosted telemetry, dependency vulnerability claims without an audit, mandatory live
model CI, universal model-quality score, or performance thresholds without baseline
measurements. Tool version selection happens during implementation, not by inventing
unverified pins in this specification.
