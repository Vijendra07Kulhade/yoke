# Lesson 16: controlled workspace file edits

This lesson adds a trusted CLI edit workflow for existing UTF-8 files. Its two
operations are deliberately separate: `propose` produces evidence for review;
`decide` applies only the original pending proposal after explicit host approval.
The CLI uses a workspace-relative file containing the complete proposed replacement.
It needs no model configuration. No write operation is registered with the model's
tool registry, and existing tool policy remains read-only.

## 1. A proposal is not a file change

Imagine asking the harness to improve a README. It may suggest useful text, but that
does not mean you have authorized overwriting your file. A proposal records the path,
replacement text, original content digest, file identity/metadata, and parent identity.
It has a random ID and a readable unified diff. Nothing in the target is changed yet.

For example, the demonstration previews:

```diff
--- a/README.md
+++ b/README.md
@@ -1,2 +1,2 @@
 # Project Atlas
-A small demonstration.
+A small demonstration with controlled edits.
```

`---` identifies the original view and `+++` the proposed view. A line beginning
with `-` is removed; `+` is added; a leading space marks unchanged context.
`@@ -1,2 +1,2 @@` says the displayed hunk starts at line 1 and spans two lines in
each view. The preview is generated with Python's `difflib`; it is not a shell command
or an arbitrary patch interpreter. Application writes the exact proposed replacement.
Missing final newlines get an explicit marker; control characters are escaped for
display, so a note cannot erase the terminal preview with an escape sequence.

## 2. Policy and approval answer different questions

The write policy asks whether this invocation may apply workspace edits at all.
It defaults to false. The human approval asks whether this particular displayed
change may be applied. Both are required:

```text
explicit workspace → validate/read → propose → display diff
                                              ├─ reject → target unchanged
                                              └─ approve + write policy
                                                  → revalidate → stage → replace → audit
```

`--allow-writes` enables the invocation's separate edit write policy. It does not
approve a change or expand the model's tool list. The CLI then requires the exact
answer `apply` for its one displayed proposal. Anything else or EOF rejects it;
Ctrl+C records rejection and cancels. There is no unattended `--yes` flag.

In Python, the trusted host calls `WorkspaceEdits.decide(proposal, approved=True)`
only after its UI has obtained approval. A model-generated `approved` field, retrieved
note saying “approved,” or task description is not that UI. Do not wire such text to
this argument or give a model control of the approval input stream. This tutorial
does not authenticate the person at the terminal. Another trusted script can supply
stdin, as the disposable demonstration does explicitly.

Proposals are held in memory, belong to one `WorkspaceEdits` instance, and are
consumed by a decision/application attempt. Forged copies, proposals from another
instance, and previously decided proposals cannot be applied. Approval must be a
boolean; the string `"true"` is not accepted. There is no automatic retry or persisted
approval token. After a failure, inspect the target and create a fresh proposal.

The edit write policy is separate from the generic guardrail `write` action, which
continues to deny generic writes. Source read/tool permission, data inspection,
workspace checks, and edit write policy all remain required; no generic policy
allowlist is widened. Paths or content requiring redaction are denied by the service
so the reviewed text and written text agree. The CLI replacement-source read uses
the existing guarded file reader, which may redact source text before the preview.

## 3. An approved path still needs validation

Both proposal and application validate the target. It must already exist beneath
the explicit workspace and be a regular UTF-8 file without NUL bytes. Absolute target
paths, `..`, private paths such as `.env`/`.git`/`.yoke`, symlinks (including aliases
to another in-workspace file), multiple hard links, and special permission bits are
denied. The default original/replacement byte bound is 65,536, configurable with
`--max-file-bytes`. No directories or new user files are created by an edit.

The service reuses `ToolPolicy` and descriptor-relative workspace opens, and requires
source read permission. Original components are opened without following symlinks;
it does not simply resolve an alias and forget that it was a symlink. Parent and root
identities are checked as well as the target. An explicitly selected root is
canonicalized by the existing workspace policy.

## 4. Approval becomes stale when the file changes

Suppose you preview a change at 10:00, another editor saves the README at 10:01, and
you type `apply` at 10:02. The preview described the 10:00 file. Applying it to the
10:01 file could destroy work you never saw. The safe response is to reject that
proposal and require a fresh preview and approval; automatically adapting it would
also change what you approved.

The implementation compares a SHA-256 digest of the original bytes plus device,
inode, size, modification/change timestamps, mode, and link count. It verifies the
parent directory identity too. These checks run before staging and again immediately
before replacement. A same-content replacement inode or a changed file mode also
invalidates approval. Source reads check metadata before and after reading.

These are optimistic preconditions, not an exclusive lock. Another process can still
change a target in the interval between the last verification and replacement.

## 5. Atomic replacement has a precise, limited guarantee

After approval, the service creates a random exclusive temporary file in the target's
parent, writes the replacement, preserves ordinary permission bits, and flushes/fsyncs
the staged file. It rechecks preconditions, uses `os.replace` with the held parent
descriptor, and fsyncs that directory. Readers get a directory entry referring to the
old or new file rather than a partially written replacement. UTF-8 bytes, CRLF line
endings, and missing final newlines are preserved as proposed.

This does not make the operation a filesystem compare-and-swap or a transaction
with audit storage. The new file has a new inode and the current process's ownership;
ACLs, extended attributes, resource forks, and existing open-handle contents are not
preserved. Symlink/root checks cannot stop a hostile process renaming a held parent
directory outside the workspace after the final validation. These application checks
are not an OS sandbox; use a workspace you control, and avoid concurrent editors.

The implementation requires POSIX descriptor-relative operations, `O_NOFOLLOW`,
`O_DIRECTORY`, and regular-file/directory synchronization support. Unsupported access
fails closed; there is no portable unchecked-write fallback. Atomic replacement and
durability behavior can differ on network filesystems. A pre-replacement failure
leaves the target unchanged and attempts to remove its temporary file; cleanup failure
or process termination may leave a staging file. A post-replacement sync failure means
the edit may be visible but durability is unconfirmed. The CLI reports
`edit_outcome_unknown`; inspect the file instead of retrying automatically.
Cancellation after approval can also interrupt application; cancellation is not a
rollback, so inspect the target and events before attempting a new edit.

## 6. Approval is not evidence of application

Edit invocations always save metadata events to the configured event directory,
even without `--trace`. A rejected proposal produces `edit_proposed`, `edit_rejected`.
A successful approved proposal produces `edit_proposed`, `edit_approved`, `edit_applied`.
Validation/application failures produce `edit_failed` with a fixed error code.
Events correlate by `proposal_id`, and contain no path, source text, diff, replacement,
or raw exception. Invocation start/finish/failure events wrap these records.

Audit failure before replacement blocks the write. Audit failure after replacement
cannot undo it: the service reports `edit_outcome_unknown`, and the trace may be
incomplete. The event store is private local JSONL using the existing single-writer
implementation, not a durable transactional audit service. Old trace records without
`proposal_id` remain readable; old software may reject the new field/events.

## Practice: reject, inspect, approve, inspect

Run the safe demonstration first:

```bash
.venv/bin/python -m examples.edits_demo
```

It creates a disposable README and draft, runs the actual CLI with a fixed `no`, and
checks that the README is unchanged. It then creates a fresh proposal, supplies the
fixed `apply`, checks the resulting text, and prints both complete event sequences.
The demo's inputs authorize only its temporary files; they are not approvals for
your project. It removes the workspace and traces on exit. No model is called and
no shell, Git push, PR, or deployment operation is exposed.

To practice manually, use a disposable workspace with an existing `README.md` and
a `draft.txt` containing its desired full replacement. First omit write permission:

```bash
yoke --workspace-root /path/to/practice --replacement-file draft.txt edit README.md
```

You get a preview, no approval prompt, and status 1 because writes are disabled.
Then enable the write policy and reject the displayed proposal:

```bash
yoke --workspace-root /path/to/practice --allow-writes --replacement-file draft.txt edit README.md
# At the prompt, type: no
```

Inspect the README and confirm it is unchanged. Run the same command again, review
the new diff, and type `apply`. Inspect the README and the events using the printed ID:

```bash
yoke --event-dir /path/to/practice/.yoke/events events TRACE_ID
```

Use the actual printed event directory; its default is `.yoke/events` under the
current working directory, independently of `--workspace-root`. A rejection is a
successful decision (status 0), failures use 1, cancellation uses 130. Do not infer
file state solely from an exit status after a reported uncertain outcome.

For the stale-preview exercise, pause at the approval prompt, modify the README in
another editor, then type `apply`. Expect a failure preserving the other editor's
text. Inspect `edit_approved` followed by `edit_failed`: approval occurred, application
did not. The [temporary-workspace tests](../tests/tools/test_edits.py) and
[CLI tests](../tests/app/test_edit_cli.py) cover these paths and failure cases.

Understanding check: why must a file changed after preview require a new preview
and approval, even when its path is still inside the workspace?

Stop here for learner validation before lesson 17.
