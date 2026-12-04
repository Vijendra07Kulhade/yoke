# Yoke

Yoke coordinates model conversations and explicitly permitted tools on a local workspace.

## Language

**Turn**:
One user request and the assistant's ensuing model calls, tool exchanges, and final or partial answer.
_Avoid_: Session, trace

**Completed turn**:
A turn that ends with an accepted final answer. A known truncated or failed answer is not a completed turn.
_Avoid_: Returned response, successful HTTP request

**Session**:
A saved conversation made up of completed turns that can be resumed later.
_Avoid_: Active context, checkpoint

**Trace**:
The ordered execution metadata for one application invocation, which may contain several turns.
_Avoid_: Conversation history, tool transcript

**Tool outcome**:
The actual success or failure and data returned by a permitted operation.
_Avoid_: Tool feedback

**Tool feedback**:
The view of a tool outcome sent back to the model, including any explicit truncation or projection error.
_Avoid_: Original outcome, completed action

**Knowledge**:
Independent reference material retrieved as evidence for a question, with source paths.
_Avoid_: Task status, conversation history, trusted instructions

**Knowledge excerpt**:
A bounded portion of a note with its relative path, line range, and keyword ranking score.
_Avoid_: Full vault, verified fact, permission grant

**Edit proposal**:
A reviewable replacement and diff bound to an existing file's original state; creating it does not modify the target.
_Avoid_: Applied change, approval

**Edit approval**:
A trusted host decision permitting one displayed proposal, subject to current write policy and unchanged-file preconditions.
_Avoid_: Model assertion, completed write

**Backup**:
A separately retained copy of selected files for recovery after loss, with an explicit capture scope.
_Avoid_: Workflow checkpoint, version-control history

**Recovery point objective (RPO)**:
The maximum acceptable loss of recent work, measured in time.
_Avoid_: Backup duration, recovery duration

**Recovery time objective (RTO)**:
The maximum acceptable time to restore useful service, including validation and dependencies.
_Avoid_: Archive extraction time alone

**Model route**:
An explicitly selected provider/model and its declared capabilities, subject to current processing policy.
_Avoid_: Processing permission, automatic fallback

**Container image**:
Packaged application/runtime files used to create a running container.
_Avoid_: Running process, persistent state backup

**Persistent state volume**:
A separately retained mount reused by replacement containers for sessions and event files.
_Avoid_: Container writable layer, backup archive
