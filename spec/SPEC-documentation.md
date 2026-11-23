# Spec: Operational and architecture documentation — V1

Status: implemented, 2026-11-22. Module ID: `documentation`.
Depends on the other modules for their shipped behavior; update incrementally.
Inherits [shared conventions and commands](capability-map.md).

Baseline descriptions below refer to the pre-implementation review. Current behavior
and verification limits are documented in [the evaluation guide](../docs/evaluation.md).

## Objective and review baseline

Give a new user a short, accurate path to running the harness and give maintainers
one place to understand its execution and persistence contracts. The current README
mixes operational instructions with a lengthy, cumulative lesson history.

## Required artifacts

- Root `README.md`: purpose, Python requirement, quick start, installed-model setup,
  current commands, architecture overview, test commands, and links to deeper docs.
  Target no more than 250 lines, excluding generated content if any.
- `docs/lessons/`: preserve historical lesson content, examples, understanding
  questions, and dated learner observations. Link from the README; do not delete
  history or relabel historical observations as fresh verification.
- `docs/architecture.md`: shared turn lifecycle; contract/adapter/registry seams;
  guidance injection; whole-turn context selection; operational limits; completed
  snapshots versus metadata events; trusted tool code versus enforced file policy.
- `docs/migrations.md`: Python interface changes, exit statuses, ranged-read defaults,
  optional execution context for adapters, V1-to-V2 session writes, and downgrade limits.
- `docs/evaluation.md`: offline mechanics versus live quality, fixture/report format,
  reproducible commands, known unsupported capabilities, and recorded baseline status.
- `docs/decisions/`: short numbered ADRs for completion classification and shared
  orchestration, feedback projection, and V2 transcript/privacy decisions. Record
  rationale, rejected alternatives, and limits when each decision is adopted.

## Accuracy and user experience

The current README must describe only implemented behavior. Keep proposed behavior
in `spec/` until its capability ships. Update CLI help and examples in the same change
that introduces a flag, result schema, or exit status. Historical material may retain
old examples if clearly marked with the lesson/version it describes.

Distinguish approximate character budgets from model tokens, socket inactivity from
cooperative deadlines, atomic replacement from durable workflow recovery, and policy
checks from OS isolation. Do not imply that persisted sessions freeze project
instructions, skill bodies, workspace policy, endpoints, or model quality.

## Acceptance criteria

- A reader can find setup, a text prompt, an opted-in tool session, resume, tracing,
  offline tests, and live evaluation from the root README.
- Every documented command is classified as runnable now, a shipped-version example,
  or historical. Placeholder model names are clearly labelled.
- Relative documentation links resolve, lesson material remains accessible, and dated
  validation notes retain who ran them and what was actually verified.
- Migration documentation enumerates incompatible Python interfaces and V2 downgrade
  behavior before the corresponding release is presented as ready.
- Help, command examples, configuration defaults, and exit-code tables agree with
  CLI tests and the accepted module specifications.

## Verification and exclusions

Check Markdown links locally; run shared offline commands and help. Use scripted
providers for executable examples where live inference is unnecessary. Check live
commands for argument correctness without claiming a live run took place.
Do not restructure existing documentation as part of this specification-only change.
Deferred: hosted docs, automated publishing, generated reference sites, and a new
documentation framework.
