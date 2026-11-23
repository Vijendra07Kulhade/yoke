# Save completed tool turns without reasoning

Status: accepted, 2026-11-22.

Yoke V2 sessions save ordered completed tool turns and original outcomes, allowing
resume without executing historical calls. Text-only summaries lose tool evidence;
in-progress event-sourced checkpoints add recovery and idempotency obligations that
are unnecessary for the current read-only harness. Reasoning and injected guidance
are omitted to reduce retained private state, so resume rebuilds guidance and is not
an exact continuation checkpoint. The next successful V1 save upgrades forward to
V2; old releases cannot read it, and multi-writer recovery remains unsupported.
