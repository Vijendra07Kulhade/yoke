# Memory integration verification

Recorded on 2026-12-29. These results apply to this checkout and its locally built
Yoke 0.1.0 wheel, with the sibling mem-base 0.1.0 package and Mem0 2.2.1.

## Passed checks

- 448 offline unittest cases, including 32 memory/CLI cases, with the optional SDK installed.
- Ruff checks and formatting, mypy for all application source, and compile checks.
- Local editable installation of both packages, with pip check.
- Clean wheel installation outside both repositories for the base package, memory
  extra and combined MCP/memory extras, including dependency resolution and resources.
- Docker-managed PostgreSQL setup, pgvector readiness, repeated initialization,
  stop/start persistence and fixture cleanup.
- External PostgreSQL setup with an independently managed fixture, and refusal of
  Yoke's local lifecycle operations in that mode.
- Full deterministic SDK/PostgreSQL contract lifecycles from the rebuilt installed
  wheel in both local and external modes, including section delivery, recall,
  isolation, restart, correction and deletion. These use scripted model responses.
- A local live lifecycle with Mistral and Nomic embeddings using explicitly named
  project facts in both sections. Extraction, cross-process recall, project
  isolation, restart, correction and deletion passed.

## Incomplete live acceptance

The stronger fixture uses the latest exchange's phrase “that project” to refer to
an earlier turn. Both sections are submitted, but the existing Mistral model
sometimes omits earlier facts or stores the latest preference without resolving
its project reference. Clearer payload guidance and temperature zero did not
establish reliable acceptance. Native ordered-message encoding was also tested
and retained both facts, but still left “that project” unresolved. It is the
current adapter encoding because it preserves the SDK's native conversation roles.
The installed Gemma model returned an uncertain SDK extraction outcome, so its
lifecycle did not complete either.

The same stronger fixture did not pass from the installed wheel in local or
external mode. Task 5.1 remains open. A successful installation or deterministic
adapter test does not establish extraction quality.

No additional models were downloaded. Tests use synthetic session content and
uniquely named disposable databases. Failed live fixtures remove their own
containers and volumes. The local inference stack also reports missing optional
spaCy models. They are not required by the declared memory extra, and the passing
local lifecycle ran without them.

The next review should decide whether to improve structured-session extraction in
mem-base or qualify a model that reliably handles this input. Do not archive the
change as fully verified while this acceptance check remains open.

## Yoke module review

The final review fixed receipt handling when a provider returns a mismatched
operation ID. That case now retains an unknown receipt instead of recording a
false confirmation. It also added service-level deadline checks for reads,
strict integer state versions, and safe cleanup diagnostics that preserve a
completed command's result. Interactive state errors preserve the conversation
and do not expose private paths. These cases have regression coverage.

The contract integration mode uses the real mem-base SDK, CLI, context builder
and PostgreSQL with a scripted Ollama-compatible endpoint. It asserts that the
SDK request includes both session sections and supplies deterministic extraction
results and vectors. This covers module wiring independently of model behavior.
It does not replace the open live reference-resolution acceptance check.
