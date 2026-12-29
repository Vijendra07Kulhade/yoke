# Spec Delta

## Purpose

Extract reusable memories from explicitly selected sessions and recall them within authorized project boundaries.

## ADDED Requirements

### Requirement: Explicit extraction
Yoke SHALL extract and persist memories only on a direct user command. Before submission it MUST identify the selected session, processing destinations and inferred-write behavior. Ordinary turns and session exit MUST NOT trigger extraction.

#### Scenario: Conversation without extraction
- **WHEN** a user completes turns or exits a memory-enabled session
- **THEN** no extraction or memory write occurs

#### Scenario: Requested extraction
- **WHEN** a user explicitly extracts a selected saved session
- **THEN** Yoke submits the selected content and reports the actual stored mutations without claiming exact-content persistence

### Requirement: Two-part session input
Each extraction SHALL contain latest_exchange with the newest completed user-assistant exchange and previous_context with every earlier completed exchange in chronological order. Both parts SHALL be eligible for extraction and retain source turn references. No turn SHALL appear in both parts.

#### Scenario: Multiple turns
- **WHEN** a session contains completed turns A, B and C
- **THEN** latest_exchange contains C and previous_context contains A followed by B exactly once

#### Scenario: First turn
- **WHEN** a session has one completed exchange
- **THEN** previous_context is empty and latest_exchange contains that exchange

#### Scenario: Empty session
- **WHEN** the selected session has no completed exchanges
- **THEN** extraction fails before any model or database write

### Requirement: Extraction boundaries
Extraction SHALL use saved original user messages and final assistant answers, excluding reasoning, system guidance, tool payloads, injected recall and incomplete turns. Oversized input MUST fail before submission with an actionable diagnostic and MUST NOT silently truncate prior context.

#### Scenario: Tool-assisted session
- **WHEN** an extraction reads a saved tool-assisted conversation
- **THEN** the payload includes the completed user-assistant exchanges without executing saved calls or including tool results

#### Scenario: Input exceeds configured limit
- **WHEN** the complete two-part payload exceeds the extraction input limit
- **THEN** Yoke reports the limit before dispatch and preserves all session content

### Requirement: Project-scoped operations
Memory SHALL require explicit project enablement. All reads and mutations, including ID-based operations, MUST authorize the project scope and retain session provenance.

#### Scenario: Foreign record
- **WHEN** project B searches for or attempts to mutate project A's memory ID
- **THEN** Yoke neither exposes nor changes that memory

### Requirement: Bounded automatic recall
Enabled projects SHALL retrieve relevant stored memories once per turn as untrusted evidence with provenance, within context and latency limits. Recall MUST NOT grant permissions or modify saved original messages.

#### Scenario: Fresh session with tool iterations
- **WHEN** a new session asks a related question and uses tools
- **THEN** bounded relevant memory is available across iterations without repeated retrieval or snapshot duplication

#### Scenario: Memory unavailable
- **WHEN** retrieval fails or no memory fits alongside mandatory input
- **THEN** the conversation proceeds without memory and without switching databases

### Requirement: Inspectable mutation outcomes
Yoke SHALL expose listing, search, inspection, correction and forgetting with confirmed, failed or unknown mutation outcomes. It MUST NOT automatically retry an ambiguous write or claim remote deletion while unconfirmed.

#### Scenario: Submission timeout
- **WHEN** a request times out after a write may have reached the backend
- **THEN** Yoke reports an unknown outcome and provides inspection guidance without automatic retry

#### Scenario: Forget memory
- **WHEN** a scoped deletion is confirmed
- **THEN** the fact no longer appears in subsequent backend recall and original session history remains intact

#### Scenario: Correct memory
- **WHEN** a scoped correction succeeds
- **THEN** inspection and recall show the backend's resulting content with the updated operation provenance
