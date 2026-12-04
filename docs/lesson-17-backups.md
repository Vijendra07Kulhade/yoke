# Lesson 17: back up, restore, and prove recovery

This lesson adds three trusted local CLI operations: `backup`, `verify-backup`, and
`restore`. They require no model configuration, do not register model tools, and do
not upload data. There is no default include list: you select the source root and
every file/directory to capture. The exercise uses disposable synthetic state.

## 1. Backup, checkpoint, and version control solve different problems

| Mechanism | What it preserves | What it does not establish |
| --- | --- | --- |
| Backup | Selected files for later recovery after loss | That a live process can continue where it stopped |
| Checkpoint | Sufficient execution state to continue an interrupted workflow | An independently retained copy after machine loss |
| Version control | Committed code history and reviewed changes | Private sessions, logs, uncommitted files, or excluded credentials |

Yoke's sessions save completed turns, not an in-progress model/tool-loop checkpoint.
Backing up a session preserves that completed history and its task links. Restoring
it does not replay tool effects, restore pending edit proposals, or roll back an
external system. A source-code backup can capture selected current file bytes,
including uncommitted changes, but this backup format excludes `.git` and does not
preserve repository history. Continue using version control for code history.

## 2. Recovery targets make the exercise measurable

**Recovery point objective (RPO)** is the maximum tolerable loss of recent work.
If you back up daily, a failure just before the next backup can lose almost a day.
A five-minute RPO would need a different capture strategy from a daily manual backup.
This implementation does not enforce a backup interval or an RPO.

**Recovery time objective (RTO)** is the maximum acceptable time to restore service.
It includes finding and validating the archive, restoring it, installing compatible
code/dependencies, configuring endpoints, obtaining credentials again, reconnecting
external systems, and testing useful behavior. A fast ZIP extraction is only one
part of RTO. Measure your actual recovery drill; do not infer RTO from archive size.

## 3. Inventory the actual recovery scope

The implementation inspected these existing boundaries:

| Area | Existing location/behavior | Backup handling |
| --- | --- | --- |
| Configuration | `Settings.from_env`; explicit policy/MCP JSON; provider credentials read at request time | Select reviewed non-secret configuration files; process environment is not exported |
| Sessions | `.yoke/sessions`, legacy `.vk_harness/sessions`, or a configured session directory; V1/V2/V3 JSON | Select the actual directory; bytes and store-qualified task references survive |
| Tasks | In-memory fake or host-supplied adapter; task links in V3 sessions | Links are harness metadata; task/database state is not recovered |
| Events/audit | `.yoke/events`, legacy/custom event directory; private metadata JSONL | Select the actual event directory; inspect restored traces with the event store |
| Guardrail audit | Bounded `MemoryAuditSink` held in process | Not a persisted file; cannot be recovered by copying a directory |
| Skills/guidance | Workspace `skills/NAME/skill.json`, `SKILL.md`, and `AGENTS.md` | Explicitly include reviewed paths; restoration does not execute them |
| Workspace code | `src`, tests, examples, docs, package/dependency files | Explicit selections capture current bytes; no Git history or executable permissions are restored |
| Secrets | Environment, `.env*`, key files, credential directories/files | Known paths are excluded; add application-specific exclusions before capture |

Custom stores outside the selected root are not discovered or followed. Use a
carefully chosen common root and explicit relative paths, or separate archives after
pausing all writers. Select the project directory as the root when backing up private
`.yoke` state; the existing root checks reject selecting a sensitive directory itself.
Review the reported `includes`, `files`, `skipped`, and `scope` fields. A zero-file
archive is possible if all selected sources were excluded; it does not recover state.

External Beads/Jira systems need their own documented, verified safe export and restore.
This lesson neither invokes such an export nor copies `.beads`. A link to task
`DEMO-17` is not a backup of that task's fields, dependencies, status, or database.
Credentials are reacquired through the current trusted credential path after recovery.

## 4. Consistency starts by pausing writers

Before backup, finish active turns and stop Yoke processes, edit operations, event
writers, editors, and other processes changing the selected source. `--quiesced` is
your explicit confirmation that you did this; it does not stop processes or acquire
a global lock. Do not write backup trace logs into a selected event directory during
capture; maintenance commands reject `--trace` for this reason.

The reader inventories selected files/directories, checks file identity/metadata
before and after bounded reads, and re-inventories afterward. It compares device,
inode, size, modification/change timestamps, mode, link count, directory membership,
and skipped-source records, aborting on detected changes. The manifest declares
`operator_quiesced_with_change_detection_not_a_snapshot` rather than claiming a live
transactionally consistent snapshot. A write after the last check remains possible.
Atomic session saves alone do not make many session files and event logs one snapshot.

Source access uses descriptor-relative, no-follow reads beneath the selected root.
Symlinks, hard links and special files are skipped and reported; no laptop-wide scan
is performed. Missing selected non-excluded paths fail rather than silently shrinking
the backup. Empty directories are not preserved. Use source/output directories you
control: these checks do not isolate the process or freeze hostile concurrent writers.

## 5. Secret exclusion is a path policy, not proof of secret-free contents

Include paths and additional `--exclude-secret` paths are literal canonical relative
POSIX paths, not globs. A directory include selects its descendants. An exclusion
selects that path/subtree, case-insensitively, and always takes precedence over inclusion.
Absolute paths, traversal, noncanonical aliases, control characters, Windows drive
syntax and backslashes are refused.

Built-in exclusions include `.env*`, `.ssh`, `.aws`, credential/secret directories,
`credentials.json`, `secrets.json`, `tokens.json`, `auth.json`, SSH identities,
`.netrc`, `.npmrc`, `.pypirc`, and `.pem`/`.key`/`.p12`/`.pfx`/`.kdbx` suffixes.
Operational exclusions include `.git`, `.codex`, `.agents`, `.venv`, Python/tool
caches, `.beads`, and staged `.yoke-edit-*` files. The exact versioned name/suffix
lists are embedded in the manifest and defined in
[`backup_files.py`](../src/yoke/storage/backup_files.py).

These checks intentionally do not read excluded file contents. They also cannot
find every password/token in a differently named file, session, source file or note.
The backup reader is trusted maintenance code, separate from model-facing file policy;
it can copy explicitly selected private sessions/events without widening model access.
It does not run the tutorial content inspector or silently redact private transcripts.
Review selected content and exclude additional sensitive files before backup.

The archive is plaintext ZIP, created privately with mode 0600. Its manifest includes
relative paths and timestamps, so metadata is sensitive too. Local file operations
do not perform cloud uploads; choosing a cloud-synchronized folder may cause your
separate sync software to copy it. No encryption, retention, automatic deletion,
access-control service or scheduler is implemented.

## 6. Validate an archive before creating a restore directory

The archive format is `yoke-backup-v1`, containing `manifest.json` and exact
`data/RELATIVE_PATH` members. The manifest records start/completion timestamps, include
and exclusion lists, skipped paths/reasons, source modification timestamps, byte sizes,
SHA-256 checksums, consistency assumptions, and scope limitations.

Only stored ZIP entries are accepted; compression and encrypted entries are refused.
Validation checks format/schema, UTC timestamps, member types, paths, duplicates and
case collisions, file/directory conflicts, member/manifest agreement, size bounds,
ZIP CRCs, and SHA-256. It rejects secret members even if an archive gives them matching
checksums. Restore never calls `extractall` or trusts archive permission bits/links.
Checksums detect accidental changes relative to the manifest; an attacker who can
replace both data and manifest can recompute them. They are not a signature or proof
of authenticity. Establish trust in the archive separately.

| Bound | Value |
| --- | --- |
| Source inventory | 5,000 aggregate entries, including queued entries |
| Payload files | 1,000 |
| One source/payload file | 8 MiB |
| Total payload | 32 MiB |
| Manifest | 1 MiB |
| Archive on disk | 64 MiB |
| Canonical relative path | 1,024 characters |

Archive validation finishes before restore creates anything. Existing restore
destinations, including empty directories and symlinks, are refused. Existing archive
outputs are also refused; archive output must be outside the source root. Failed
backup creation attempts clean up their own incomplete output where possible; a crash
or cleanup failure can leave an invalid archive. Verification will reject corruption.

Restore creates a new private directory (0700), writes files exclusively through
no-follow directory descriptors (0600), and syncs written file contents. It restores
bytes rather than source ownership, ACLs, executable modes, extended attributes or
timestamps; original modification times remain recorded in the archive. Restore
requires POSIX descriptor-relative operations. There is no unchecked cross-platform
fallback or OS sandbox. A write failure/cancellation can leave a partial new directory;
it is not merged into live state or automatically removed. Inspect it, then select a
different new destination for another attempt. Power-loss durability, filesystem
semantics, and coordination with other processes remain operational concerns.

## 7. Perform a recovery drill

Start with the self-contained offline exercise:

```bash
.venv/bin/python -m examples.backup_demo
.venv/bin/python -m unittest tests.storage.test_backup tests.app.test_backup_cli -v
```

The demo creates a completed session with a synthetic task reference, an event trace,
a skill, policy/code fixtures, and a sample `.env` credential. After stopping fixture
writers, it backs up selected paths, validates the archive and confirms the credential
value is absent. It restores into a new directory, independently checks every restored
checksum, loads the session/task reference, inspects events, loads the skill, and
continues the session with a scripted provider. Expected: six validated files, one
restored completed turn becoming two after resume, and no sample credential file.
No real tracker database or live model is contacted. All demo files are temporary.

For a manually reviewed source, use the actual paths in your environment:

```bash
yoke --backup-root /path/to/project --include .yoke/sessions --include .yoke/events --include skills --include policy.json --exclude-secret config/private.json --quiesced backup /path/to/backups/harness-001.zip
yoke verify-backup /path/to/backups/harness-001.zip
yoke --restore-dir /path/to/new-recovery-directory restore /path/to/backups/harness-001.zip
```

All selected non-excluded paths must exist. The output parent and restore parent
must already exist. Inspect the JSON reports: archive verification is not application
validation. Before adopting recovered state, load known session IDs and task links,
inspect event traces, review restored skills/configuration, reinstall compatible
dependencies, reconfigure explicit source roots, reacquire credentials, reconnect
external systems, and run a controlled task. Record elapsed recovery time and the
age of your most recent usable backup to assess RTO and RPO.

Enterprise operations would additionally need approved encryption/key management,
storage access controls and auditing, retention/deletion policies, protected off-machine
copies, scheduling/monitoring, immutable copies where appropriate, and recurring
restore drills. These are design considerations, not features implemented or compliance
claims made by this tutorial. A successful archive-write message is not evidence that
you can recover the service; the restore drill supplies that evidence for its tested scope.

Understanding check: after restoring a session that contains a task ID, what additional
evidence would you need before claiming that the external task system was recovered?

Stop here for learner exercise validation before lesson 18.
