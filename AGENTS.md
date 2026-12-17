# AGENTS.md

Instructions for AI coding agents working in this repository. Human contributors: start with [CONTRIBUTING.md](CONTRIBUTING.md).

## Read the chain first

Before changing behaviour, follow the project's reasoning chain in [CONTRIBUTING.md](CONTRIBUTING.md#how-the-project-thinks): VISION -> SCOPE -> ROADMAP -> Issue -> options and decision -> GLOSSARY -> ADR -> code and tests -> PR -> CI and review -> merge -> SCOPE again, with [docs/GLOSSARY.md](docs/GLOSSARY.md) as the vocabulary for every link. Coverage counts come only from [docs/SCOPE.md](docs/SCOPE.md).

## CI gates

Run all four from the repository root before proposing a change (details: [scripts/tools/ci/README.md](scripts/tools/ci/README.md)):

```bash
uv run python scripts/tools/ci/check_tsc.py
uv run python scripts/tools/ci/check_vitest.py
uv run python scripts/tools/ci/check_ruff.py
uv run python scripts/tools/ci/check_pytest.py
```

`check_tsc.py` and `check_vitest.py` use only the Python standard library: if you change only `src/`, run them with plain `python` so that `uv` does not install the data-pipeline dependencies.

## Two rules

- **Refuse honestly.** When history or data is missing, say what is missing and why; never return a plausible-looking wrong answer.
- **Every recorded claim carries its frame of reference** ([docs/SCOPE.md](docs/SCOPE.md) §2.1): instrument/version for measurements, source and retrieval date for external data.

Commit/PR conventions: see [CONTRIBUTING.md](CONTRIBUTING.md#commits-and-pull-requests). Commit with the hooks on (`git config core.hooksPath scripts/tools/git-hooks`, once per clone); never use `--no-verify` to get past a refusal: fix the text, or the pattern or `config.toml` setting together with its test.
