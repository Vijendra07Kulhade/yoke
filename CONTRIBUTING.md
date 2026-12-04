# Contributing to Yoke

Open an issue to discuss substantial changes before implementation. Small fixes
and documentation improvements can be submitted directly as pull requests.

## Development setup

Use Python 3.11+ from a checkout:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt -e '.[mcp]'
```

The base runtime has no third-party dependencies. Keep optional integrations behind
extras and avoid importing them during base CLI startup.

## Checks

```bash
python -m ruff check src tests examples scripts
python -m ruff format --check src tests examples scripts
python -m mypy src/yoke
python -m unittest discover -s tests -v
python -m examples.evaluate_harness --scripted
```

Tests use fake providers; live model evaluations are opt-in. Never commit actual
credentials, conversations, traces, backups, or evaluation reports.

## Layout and changes

Implementation belongs in `src/yoke/`; tests mirror its modules in `tests/`.
Keep shared contracts in `core`, orchestration in `runtime`, terminal composition
in `app`, and integrations behind adapters. Preserve compatibility re-exports until
an explicitly documented breaking release. See [architecture](docs/architecture.md)
for the module map.

Include meaningful regression coverage for behavior changes and update affected
documentation. Explain the problem, resulting behavior and validation in pull
requests. Keep unrelated refactors separate. Be respectful and constructive in
issues and reviews.

## Build and share

```bash
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
python scripts/check_distribution.py dist
```

Use a fresh checkout or an output directory without stale releases. The build
creates a source archive and builds the wheel from it. The checker inspects archive
contents and installs the wheel into a temporary environment outside the checkout,
without optional dependencies, before exercising both CLI entry points and the
offline runtime check.

The wheel contains only `yoke` and package metadata. The source archive also
includes tests, examples, docs, specifications and container inputs. `MANIFEST.in`
excludes local state, caches and agent configuration. Compatibility re-exports in
`src/yoke/` are intentional; preserve them until a documented breaking release.

Share the wheel from `dist/`; recipients install it with
`python -m pip install PATH_TO_WHEEL`. Lessons and `python -m examples.*` require
the checkout or source archive.

## Releases

Before release, run all checks, review archive contents, and write user-facing
release notes. Set the version in `pyproject.toml` and match it with the release
tag (`vX.Y.Z`). Before 1.0, document breaking changes with migration instructions.

Publishing is a maintainer action. Confirm ownership and name availability before
publishing to a package index; `yoke` has not been reserved or verified for this
project. Configure credentials or trusted publishing, test on TestPyPI, and upload
the verified artifacts. Never commit credentials. GitHub private vulnerability
reporting also needs to be enabled in repository settings.

Metadata follows the [Python Packaging User Guide](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/).
