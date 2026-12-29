# Yoke reliability and architecture improvements — V1

For the proposed memory initiative, see the [memory capability map](memory-capability-map.md).

Status: implemented, 2026-11-22. See [implementation evidence](../tasks/todo.md).

This document records the earlier reliability scope and its historical baseline.
Later lessons add gateway/policy/MCP/tasks, knowledge, approved edits, backup/routing
and Docker packaging. See [the end-to-end guide](../docs/end-to-end-harness.md) for
the consolidated current implementation and its verification/production limits.

## Objective and baseline

Make ordinary local agent runs finish predictably, distinguish partial output from
completed work, and support persisted tool-assisted conversations. Preserve the
small provider interface, explicit tool registration, and enforced workspace policy.

This proposal follows the workspace code review. At review time, 211 offline
`unittest` tests passed. Probes reproduced truncated responses being saved as
completed turns, a permitted 13,000-byte file exhausting the default context, and
an unrelated malformed trace blocking session inspection. HTTP response reads
were also unbounded. These are existing defects, not regressions introduced here.
The workspace has no Git metadata, so this baseline identifies current files,
not an immutable commit. Record a commit when implementation starts in a repository.

## Assumptions

- Python 3.11+; synchronous, single-process local application.
- Standard library only at runtime. Development tools may be separate dependencies.
- One writer per session and trace. No hosted service or arbitrary untrusted plugins.
- Existing commands, provider injection, private storage, and read-only policy remain
  supported unless a module specification explicitly changes their behavior.
- Numeric defaults below are accepted implementation choices, not measured optima.

## Capability map

Each module has its own acceptance criteria and can be reviewed separately.
Dependencies below describe the target design; small correctness fixes may ship
against current interfaces before structural extraction.

| Module ID | Responsibility | Depends on | Specification |
| --- | --- | --- | --- |
| execution-core | Shared contracts, completion classification, turn orchestration, errors | — | [Execution core](specs/execution-core/spec.md) |
| tool-context | Ranged reads, bounded model-facing results, whole-turn context selection | execution-core | [Tool context](specs/tool-context/spec.md) |
| execution-limits | Response byte limits, cooperative deadlines, cancellation | execution-core | [Execution limits](specs/execution-limits/spec.md) |
| trace-inspection | Isolate malformed traces and expose partial inspection | — | [Trace inspection](specs/trace-inspection/spec.md) |
| agent-sessions | Versioned completed tool turns and interactive agent mode | execution-core, tool-context | [Agent sessions](specs/agent-sessions/spec.md) |
| quality-gates | Regression tests, adapter contract tests, CI, live evaluations | — | [Quality gates](specs/quality-gates/spec.md) |
| documentation | Operational README, preserved lessons, architecture and migration guidance | execution-core, tool-context, execution-limits, trace-inspection, agent-sessions, quality-gates | [Documentation](specs/documentation/spec.md) |

Suggested delivery order: establish quality gates; fix completion handling and trace
inspection; extract shared execution; add tool-context and execution-limits; add
agent-sessions. Update documentation with each shipped capability. This is an order
of capabilities, not an implementation task list.

## Defaults

| Setting | Value | Meaning |
| --- | --- | --- |
| Context budget | 12,000 characters | Existing normalized JSON counting stays authoritative |
| Model calls per turn | 6 | Existing maximum iterations |
| Tool calls per response | 8 | Existing batch maximum |
| HTTP response limit | 4 MiB | Actual bytes read per response, including capability probes |
| Run timeout | 300 seconds | Cooperative elapsed-time budget for one turn |
| Socket inactivity timeout | 120 seconds | Existing setting; capped by remaining run time where possible |
| Requested file page | 100 lines | Optional range, bounded by existing file-byte policy |
| Session file limit | 8 MiB | Bounded read and write, with no silent history deletion |

Tool feedback has no independent fixed character allowance: it receives a fair
share of the space remaining in the actual assembled context. See tool-context.

## Shared conventions and boundaries

All module specifications inherit these conventions unless stated otherwise.

Source lives in `src/yoke/` with responsibilities grouped into named packages;
provider adapters are in `src/yoke/providers/`, trusted tools in `src/yoke/tools/`,
and offline tests mirror package areas under `tests/`. Executable
examples/evaluations in `examples/`, and operational documentation in `docs/`.
Specifications live in `spec/specs/`; proposed changes live in `spec/changes/`. No application framework is introduced.

Use snake_case functions, PascalCase classes, annotations on public interfaces,
100-character lines, dataclasses for validated records, and protocols at real
dependency seams. Example of the intended style (proposed interface):

```python
def send(self, text: str) -> RunResult:
    result = self._runner.run(ModelRequest.from_prompt(text), history=self.session.messages)
    if result.status is RunStatus.COMPLETED:
        self._save_completed_turn(result)
    return result
```

Always validate external data, preserve policy checks and private-file permissions,
keep diagnostic messages safe, and add behavioral regression tests for changed logic.
Never discard failing tests, silently drop tool-call pairs, retry side effects,
persist reasoning by default, or claim successful completion for a known partial run.
Changes to the assumptions above require a specification revision before implementation.

## Verification commands

Existing commands, runnable from the project root with a Python 3.11+ environment:

```bash
python -m unittest discover -s tests -v
python -m compileall -q src tests examples
python -m yoke --help
```

Development-tool installation and gate commands are configured by quality-gates
and documented in the operational README. Runtime dependencies remain empty.

## V1 exclusions and accepted decisions

Distributed execution, multi-writer storage, automatic retries, automatic continuation
of truncated output, exact token budgeting, output-token reservation, summarization,
MCP, shell/write/network tools, and durable in-progress checkpoints are deferred.
Hard preemption of arbitrary Python handlers is also deferred; the cooperative
deadline must never be advertised as a process isolation guarantee.

Implementation proceeded under the user's instruction to rename the project Yoke
and implement these specifications. Numeric defaults, nonzero exit codes, V1-to-V2
upgrade on successful save, and omission of saved reasoning follow the module specs.
Existing legacy state/settings remain compatibility inputs; see the migration guide.
Hosted CI and live inference remain unperformed, as recorded in the evaluation guide.
