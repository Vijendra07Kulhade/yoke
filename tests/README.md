# Tests

Tests mirror the responsibility packages under `src/yoke/`:

- `app/`: CLI, configuration, entry points, workspace/session interaction and offline container smoke.
- `core/`: records, provider compatibility and architectural dependency checks.
- `runtime/`: turn runner, conversations, agent loop and elapsed/HTTP limits.
- `context/`: context building, skills and feedback projection.
- `security/`: workspace authorization, credentials and data inspection.
- `storage/`: sessions, traces, and backup/restore scope, integrity and archive-boundary tests.
- `observability/`: events and usage accounting.
- `providers/`: adapters, transport, contracts, explicit routing/capability/policy checks and configuration.
- `tools/`: registry, read handlers, and temporary-workspace proposal/approval/edit tests.
- `tasks/`: task stores, selection, approval and session links.
- `knowledge/`: Markdown retrieval, source boundaries, ranking, and bounded context.
- `integrations/`: MCP and combined scripted task/knowledge/tool/routing/state/recovery evaluations.
- `support/`, `fixtures/`: shared synthetic wire builders and operator policy fixtures.

Install once before checking the src-layout project:

```bash
python -m pip install -r requirements-dev.txt -e '.[mcp]'
python -m unittest discover -s tests -v
python -m unittest discover -s tests/providers -p 'test_gateway*.py' -v
python -m unittest tests.core.test_architecture -v
```

Every test directory has `__init__.py` for standard-library discovery. Suites import
shared helpers from `tests.support`, rather than importing another test module.
Unit and integration cases remain identifiable by filename and behavior; no new test
framework or external service is required. MCP cases start only the bundled local
server. Tests use temporary files and scripted transports/models, not live inference.
