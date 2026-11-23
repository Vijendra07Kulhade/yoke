# Group implementation by responsibility in a src layout

Status: accepted and implemented, 2026-11-23.

The package accumulated unrelated runtime, storage, security, integration, and task
modules at its root. Task contracts and fake/service implementations also shared one
file, making storage depend on task execution imports merely to validate a link.

Use `src/yoke/` for installed implementation, with `app`, `core`, `runtime`,
`context`, `security`, `storage`, `observability`, `providers`, `tools`,
`integrations/mcp`, and `tasks` packages. Tests mirror those responsibilities, with
shared synthetic fixtures in `tests/support`. Examples remain executable from the
checkout; persisted user stores stay in place.

Keep core dependency-free apart from core/standard-library imports. Separate task
records/protocols from policy, orchestration, the memory adapter, and selection.
Storage imports shared `core/task_refs.py` directly, without loading the task package. Internal implementations import canonical
modules; small explicit root re-exports preserve the established entry points and
shared types. Avoid dynamic import hooks, automatic aliases, or duplicate classes.

A src layout requires an editable or regular install before execution. Packaging,
CI, help instructions, demos, and current lesson links are updated accordingly.
Private module imports and monkeypatch targets move; the migration table documents
all former flat-module locations. CLI commands and persisted session schemas do not
change. Compatibility paths have no removal deadline in this change.

Verification includes all prior behavioral cases, five architectural checks,
editable installation, an isolated wheel CLI/type-identity check without site
packages, installed CLI and local MCP invocation outside the checkout, and current
Markdown links. This is an organization/refactoring change, not another feature or
new dependency/framework. Hosted CI was not executed locally.
