# Classify completion in one turn runner

Status: accepted, 2026-11-22.

A returned model response can be incomplete even when its HTTP request succeeded.
Yoke uses one `TurnRunner` to classify final, truncated, failed, and cancelled turns
across all CLI modes, while conversations own saves and the CLI owns rendering.
Keeping separate loops was simpler initially but allowed truncated output to be
silently committed; automatic continuation would obscure that limit and add calls.
Absent finish reasons remain supported for adapter compatibility, so completion
classification still cannot prove factual correctness or detect unreported truncation.
