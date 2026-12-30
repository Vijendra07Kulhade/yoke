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

## Initial live acceptance failures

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
external mode. Task 5.1 remained open at that stage. A successful installation or deterministic
adapter test does not establish extraction quality.

No additional models were downloaded. Tests use synthetic session content and
uniquely named disposable databases. Failed live fixtures remove their own
containers and volumes. The local inference stack also reports missing optional
spaCy models. They are not required by the declared memory extra, and the passing
local lifecycle ran without them.

Those failures led to the mem-base conversation-context change described below.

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


## Resolved live acceptance

The mem-base change preserve-conversation-context applies shared context guidance
to the active Mem0 2.2 path and clarifies existing classification rules. The rebuilt
mem-base 0.1.0 wheel was installed into the clean Yoke wheel-test environment.
Using Mem0 2.2.1, existing Mistral and Nomic models and temperature zero, both local
and external live lifecycles passed with the unchanged Yoke reference-resolution
assertion. They covered both sections, cross-process recall, project isolation,
restart, correction and deletion. The direct library suite separately passed clear
and ambiguous references plus its existing tenancy/taxonomy case.

Task 5.1 is now complete. All 17 Yoke tasks have passed their checks. The 448 offline
Yoke tests also pass with the updated library. These results qualify the tested
model/configuration and do not establish universal extraction quality.
