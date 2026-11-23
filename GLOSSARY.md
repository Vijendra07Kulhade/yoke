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
