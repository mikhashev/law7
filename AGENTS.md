# AGENTS.md

The only instruction file for AI coding agents in this repository (`CLAUDE.md` just imports it). Human contributors: start with [CONTRIBUTING.md](CONTRIBUTING.md).

Law7 serves official legal texts to AI assistants over MCP, so that every answer can be checked against the publication it came from. A Python pipeline (`scripts/`) fills PostgreSQL and Qdrant; a TypeScript MCP server (`src/`) answers from them; Russia is the first jurisdiction (`Phase 1`).

## Read the chain first

Before changing behaviour, follow the reasoning chain in [CONTRIBUTING.md](CONTRIBUTING.md#how-the-project-thinks): VISION -> SCOPE -> ROADMAP -> Issue -> options and decision -> GLOSSARY -> ADR -> code and tests -> PR -> CI and review -> merge -> SCOPE again. When a question has more than one workable answer, lay out the options neutrally in the issue and let the maintainer decide.

## Where things are

- [README.md](README.md) — what the project is and what works today; [docs/SETUP.md](docs/SETUP.md) — install and connect an assistant.
- [docs/SCOPE.md](docs/SCOPE.md) — what is true today, measured; [docs/ROADMAP.md](docs/ROADMAP.md) — the next stages and what is out of scope.
- [docs/DATA_PIPELINE.md](docs/DATA_PIPELINE.md) — import and sync scripts, batch writes; [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) — restoring the public snapshot.
- [docs/GLOSSARY.md](docs/GLOSSARY.md) — the project's words; [docs/adr/](docs/adr/README.md) — architecture decision records.
- [scripts/tools/ci/README.md](scripts/tools/ci/README.md) — the CI gates and their allowlists.
- Schema: `docker/postgres/init.sql` plus `docker/postgres/migrations/`. Embedding chunks live only in Qdrant; there is no chunk table.

## Key commands

From the repository root:

```bash
npm ci && npm run build && npm test        # MCP server (src/)
uv sync                                    # data pipeline (scripts/): uv only, never pip; add a dependency with `uv add`
python scripts/tools/ci/check_tsc.py       # the four CI gates of .github/workflows/ci.yml
python scripts/tools/ci/check_vitest.py
uv run python scripts/tools/ci/check_ruff.py
uv run python scripts/tools/ci/check_pytest.py
cd docker && docker compose up -d          # PostgreSQL on 5433 (remapped from 5432), Qdrant on 6333 (default)
```

`check_tsc.py` and `check_vitest.py` use only the standard library, so plain `python` keeps `uv` from installing the pipeline's dependencies. Bare `uv run ruff check scripts/` exits non-zero on the recorded legacy baseline; `check_ruff.py` is the pass/fail gate.

## Rules

- **Counts come only from [docs/SCOPE.md](docs/SCOPE.md).** Never write a count of documents, codes, articles, tools or tests from memory or from another document; measure it and update SCOPE.
- **Check the real schema before a database change:** `docker exec law7-postgres psql -U law7 -d law7 -c "\d table_name"`.
- **Never write to the working `law7` database for an experiment.** Use a scratch copy, for example `docker exec law7-postgres createdb -U law7 -T law7 law7_scratch` (no other session may be connected to `law7` while it copies), and point `DB_NAME` in the root `.env` at it.
- **Official sources only, for every country.** Legal data, and anything that decides how it is stored (article numbers, article boundaries, dates), comes only from the jurisdiction's own official publications, never from commercial or aggregator copies such as consultant.ru, garant.ru, kodeks.ru, docs.cntd.ru or pravo.ru, not even to break a tie. What official data cannot settle is kept as published and reported, never guessed. What a test oracle may cite, and the hook that refuses those hosts, are in [CONTRIBUTING.md](CONTRIBUTING.md#official-sources); the Russian channels are in [docs/DATA_PIPELINE.md](docs/DATA_PIPELINE.md).
- **Personal data in official artifacts.** Store official texts as published, but keep personal identifiers the law does not require to be published (SNILS, personal tax numbers, e-mail, embedded in certificates or metadata) out of git, fixtures, manifests, public backups and logs: a real signature or certificate is never committed ([docs/SCOPE.md](docs/SCOPE.md) §1.4).
- **Commit through the hooks** (`git config core.hooksPath scripts/tools/git-hooks`, once per clone); never use `--no-verify` to get past a refusal: fix the text, or the pattern or `config.toml` setting together with its test. Conventions: [CONTRIBUTING.md](CONTRIBUTING.md#commits-and-pull-requests) (English, Conventional Commits, `issue #N` / `PR #N` / `Fixes #N`).
- **Check issue and PR text before posting it:** `python scripts/tools/text_leakcheck.py draft.md` (or `-` for stdin).
- **A fix comes with a test** that fails without it, plus a neighbouring-input check (see *Testing & Database Migration Rules* in [CONTRIBUTING.md](CONTRIBUTING.md), with the migration rules).
- **A new term gets its [docs/GLOSSARY.md](docs/GLOSSARY.md) row in the same PR**, before code or docs use it; then run `python scripts/tools/check_glossary.py`.
- **Refuse honestly.** When history or data is missing, say what is missing and why; never return a plausible-looking wrong answer, in tool output or in your own report.
- **Every claim carries its frame of reference** ([docs/SCOPE.md](docs/SCOPE.md#21-one-rule-every-record-obeys) §2.1): instrument and version for a measurement, source and retrieval date for external data. Verify each claim in a PR description directly; do not infer it.
- **Look before you change:** `git status`, `git log --oneline -20` and the file itself; keep existing patterns; ask when a requirement is ambiguous or a change would break an MCP tool's output contract.
