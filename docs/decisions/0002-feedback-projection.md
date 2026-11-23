# Preserve tool outcomes separately from model feedback

Status: accepted, 2026-11-22.

A policy-permitted file can be larger than the model's active context budget.
Yoke reserves a minimum whole result batch before dispatch, shares the remaining
space, and projects file text or returns explicit oversized-output feedback without
rewriting the actual handler outcome. Increasing the default context only moves
the failure threshold; silently dropping result messages breaks call/result pairing.
This choice preserves evidence but requires callers to distinguish successful
execution from incomplete model feedback, and a long active turn can still exhaust space.
