# Tasks

## 1. Optional package installation

- [x] 1.1 Add the mem-base extra and lazy adapter loading. Verify base-only commands work and memory commands explain the missing extra.
- [x] 1.2 Package the Compose resource and add a distribution check using a constrained local mem-base wheel. Verify clean installation outside both checkouts, package origins, pip check, resource loading and combined MCP extras.
- [x] 1.3 Document editable and wheel installation in CONTRIBUTING.md. Rehearse both workflows without publishing packages.

## 2. Database setup

- [x] 2.1 Add private profiles, credentials, project bindings and provider settings. Test redacted diagnostics, stable identity, atomic configuration saves and dimension mismatch rejection.
- [x] 2.2 Add local init, start, stop and status using Docker Compose. Test unavailable Docker, port conflict, loopback binding, vector support, repeated init and restart persistence.
- [x] 2.3 Add external init and doctor. Verify no Docker calls in external mode, no fallback, extension and privilege diagnostics and separate database/model readiness.
- [x] 2.4 Document both setup paths and permissions. Add isolated Docker fixtures and verify the documented commands through readiness checks from an installed wheel.

## 3. Explicit session extraction

- [x] 3.1 Build the two-part envelope from completed saved turns. Test zero, one and multiple turns, exact chronological coverage, role exclusions, source references and oversize rejection before dispatch.
- [x] 3.2 Implement the mem-base submission adapter and operation receipts. Verify structured payload and metadata with a backend double, reported mutations, unknown outcomes and no automatic retries.
- [x] 3.3 Expose memory extract --session ID and interactive /memory extract. Test destination disclosure, current saved snapshot selection and absence of writes during ordinary turns or exit.
- [x] 3.4 Add scoped list, search, show, update and forget commands. Test foreign IDs, corrected content, confirmed deletion and failure reporting.
- [x] 3.5 Document the full-session input boundary, inferred persistence, size ceiling, model processing and re-extraction after deletion. Check examples against implemented help.

## 4. Automatic project recall

- [x] 4.1 Connect recall to ContextBuilder.for_turn independently of the knowledge vault. Verify one scoped search per turn, provenance, frozen evidence through tool iterations and unchanged session snapshots.
- [x] 4.2 Add optional evidence budgeting and bounded failure handling. Test oversized hits, growing tool context, untrusted instructions, disabled projects and unavailable memory.
- [x] 4.3 Document enablement, recall limits and diagnostics. Verify a fresh session uses memory without granting tool permissions.

## 5. End-to-end verification

- [ ] 5.1 Run opt-in live extraction with facts found separately in latest_exchange and previous_context. Verify both are recalled across processes in local and external modes, including reference resolution, restart, scope isolation, correction and deletion.
- [x] 5.2 Run existing offline gates and distribution checks. Record which Docker and model checks ran or were skipped and verify fixture cleanup preserves unrelated databases and volumes.
