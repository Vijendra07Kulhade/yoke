# Spec Delta

## Purpose

Let users install optional memory capabilities and choose managed local or external PostgreSQL storage.

## ADDED Requirements

### Requirement: Optional memory installation
Yoke SHALL provide a mem-base extra with required Python dependencies and setup resources while retaining a dependency-free base install. Installation MUST NOT start services or enable memory.

#### Scenario: Clean wheel installation
- **WHEN** a user installs the memory extra outside the source checkout
- **THEN** memory help and packaged setup resources are available without Docker running

#### Scenario: Missing extra
- **WHEN** a base-only user invokes a memory command
- **THEN** Yoke explains the optional installation command and ordinary commands remain available

### Requirement: Managed local storage
Explicit local initialization SHALL provision a loopback-only PostgreSQL service with pgvector and persistent storage. Repeated initialization, start and stop MUST preserve credentials and existing data.

#### Scenario: Restart and reinitialization
- **WHEN** a user stores memory, stops and restarts local storage and repeats initialization
- **THEN** the same database and memories remain available

#### Scenario: Docker unavailable
- **WHEN** local initialization cannot reach Docker Compose
- **THEN** Yoke reports remediation and preserves previous configuration

### Requirement: External database ownership
External mode SHALL connect using configured PostgreSQL settings without requiring Docker or managing the server lifecycle. It MUST NOT silently fall back to another database.

#### Scenario: Existing database
- **WHEN** a user configures a reachable external database with pgvector and required privileges
- **THEN** memory operates without Docker and local start and stop refuse to manage that server

#### Scenario: Unreachable database
- **WHEN** the external server becomes unavailable
- **THEN** Yoke reports the failure without creating or using another database

### Requirement: Configuration and diagnostics
Yoke SHALL validate database access, vector support, extraction model access and embedding compatibility separately. Diagnostics MUST conceal credentials and reject incompatible existing collections.

#### Scenario: Dimension mismatch
- **WHEN** configured embeddings are incompatible with an existing collection
- **THEN** setup rejects the configuration without changing existing vectors

#### Scenario: Model offline
- **WHEN** a model endpoint is unavailable while PostgreSQL is healthy
- **THEN** diagnostics identify the model failure and do not claim full readiness
