# Proposal

## Why

Yoke needs reusable project memory across sessions. Integrating the existing mem-base library lets users request extraction from a session and reuse its facts without introducing a second memory engine.

## What Changes

- Offer the optional `yoke[mem-base]` package extra, preserving the dependency-free base installation.
- Support Docker-managed local PostgreSQL with pgvector and externally managed PostgreSQL.
- Extract only on explicit user request, supplying the latest completed exchange separately from all previous completed turns.
- Expose stored mutations and project-scoped inspection, recall, correction and forgetting.
- Add bounded automatic recall for explicitly enabled projects and isolate memory failures from ordinary conversation.
- Verify installation using editable checkouts and clean local wheel installation before publication.

## Capabilities

### New Capabilities

- `memory-setup` covers optional installation, database configuration, ownership and readiness.
- `session-memory` covers explicit session extraction, project isolation, inferred mutations, recall and lifecycle operations.

### Modified Capabilities

## Impact

Work affects packaging, packaged Compose resources, CLI commands, private configuration, session selection, context assembly and tests. It uses mem-base from the sibling memory-svc checkout without requiring library changes. The historical memory capability map's SQLite and hosted Mem0 direction is superseded by self-hosted Mem0. Approval-before-persistence is replaced by explicit authorization to submit a session for inferred persistence, with resulting changes shown afterward. Session snapshot and tool-policy contracts remain intact.
