# Contributing to Law7

Thank you for looking. This page has everything you need to propose and land a change.

## Before You Start

- **Small fixes** (a bug, a typo, a broken link, a missing test): open a pull request directly against `main`.
- **Anything larger** (a new feature, a database migration, a change to MCP tool output contracts, a new dependency): open an [issue](https://github.com/mikhashev/law7/issues) first so scope and design are agreed before you write the code.
- **Looking for something to work on?** Read [docs/ROADMAP.md](docs/ROADMAP.md) (especially *What We Are NOT Doing Right Now*) and check open issues labelled [`good first issue`](https://github.com/mikhashev/law7/labels/good%20first%20issue) or [`help wanted`](https://github.com/mikhashev/law7/labels/help%20wanted).
- **Security problems:** do not open a public issue. Follow [SECURITY.md](SECURITY.md).

## How the Project Thinks

Read the repository top-down before changing behaviour:

1. [docs/VISION.md](docs/VISION.md) — why the project exists (`Phase 1` Russia PoC -> `Phase 2` global verifiable layer).
2. [docs/SCOPE.md](docs/SCOPE.md) — what is true today, measured against the live database snapshot. Coverage counts live here and nowhere else; never invent or estimate counts from memory.
3. [docs/ROADMAP.md](docs/ROADMAP.md) — what comes next and what is deliberately deferred.
4. [docs/GLOSSARY.md](docs/GLOSSARY.md) — the project's words and who owns each definition. Check it before naming a file, column, badge, or concept (for example, `snapshot` means a frozen state of the whole corpus, not a single article row; `Phase 1`/`Phase 2` are the product phases, while `Phase 0/7A/7C` are legacy labels not used in new text).
5. Code, schemas, and tests.

Two core rules guide reviews:
- **Refuse honestly rather than returning plausible-looking wrong answers.** When history or data is missing, state what is missing and why.
- **Every recorded claim carries its frame of reference** ([docs/SCOPE.md](docs/SCOPE.md) §2.1): instrument/version for measurements, source and retrieval date for external data.

## Set Up and Run the Checks

All commands start from the repository root.

### TypeScript (MCP Server — `src/`)

```bash
npm ci
npm run build
npm test
```

### Python (Data Pipeline — `scripts/`)

Use `uv`, never `pip` directly:

```bash
uv sync
uv run pytest -q
uv run ruff check scripts/
```

### CI Gates (What GitHub Actions Checks)

CI (`.github/workflows/ci.yml`) runs version-pinned allowlist gates documented in [scripts/tools/ci/README.md](scripts/tools/ci/README.md). Run them locally before opening a PR so new lint warnings, type errors, or test failures do not turn CI red:

```bash
python scripts/tools/ci/check_tsc.py
python scripts/tools/ci/check_vitest.py
uv run python scripts/tools/ci/check_ruff.py
uv run python scripts/tools/ci/check_pytest.py
```

If you edit [docs/GLOSSARY.md](docs/GLOSSARY.md), also run its shape checker:

```bash
uv run python scripts/tools/check_glossary.py docs/GLOSSARY.md
```

### Docker Services (Optional for Offline Unit Tests)

Unit tests run offline without Docker. If you need a live database (PostgreSQL on port `5433`, Qdrant on port `6333`; Redis was removed on 2026-09-14):

```bash
cd docker
docker compose up -d
```

See [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) to restore the public database snapshot, and test the MCP server with:

```bash
npx @modelcontextprotocol/inspector node dist/index.js
```

## Testing & Database Migration Rules

- **Tests with every fix:** A bug fix comes with a test that fails without the fix, plus at least one neighbouring-input check (adjacent format, boundary value, or negative case) so the fix does not break the case next to the one reported.
- **Database migrations (`docker/postgres/migrations/`):**
  - Open an issue first if adding a new migration.
  - Pick the **next free numeric prefix** at the time of work (historical `001`–`003` filenames already contain duplicates, so prefix numbers are not a strict global sequence).
  - Write migrations to be **idempotent and self-guarded** (re-running on an already-migrated database must be a no-op, and updates must verify preconditions rather than assuming row state).
  - Keep `docker/postgres/init.sql` in sync when changing schema or seeded rows.
- **Code style:**
  - TypeScript: strict mode (`tsc` must pass with 0 errors).
  - Python: `black` (line-length 100) and `ruff` (must not increase the finding count in `scripts/test/known_failures.txt`).
  - Cross-platform paths: use `pathlib.Path` / Node `path`; CI runs on Ubuntu while contributors also run on Windows and macOS.

## Commits and Pull Requests

- **Write in English** using **Conventional Commits**: `<type>(<scope>): <description>` (`feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `chore`).
- Reference related issues and PRs explicitly as `issue #12` or `PR #12` rather than bare `#12`.
- **Keep PRs focused on one problem.** If an audit finds two unrelated defects (for example, an MCP refusal wording bug and a parser/migration issue), split them into separate PRs.
- **No private data** in code, tests, fixtures, or commit messages (no credentials, tokens, real personal paths, or live `.env` values).
- **No DCO sign-off is required** at this stage.

## AI-Assisted Development

If you use AI coding assistants, see [docs/AI_WORKFLOW.md](docs/AI_WORKFLOW.md). Every claim in a PR description (test counts, official legal citations, database row checks) must be verified directly rather than inferred.

## Code of Conduct & License

- Participation is governed by [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- By contributing, you agree that your contributions are licensed under the repository's [AGPL-3.0 license](LICENSE) with the Section 7 linking exception ([LICENSE-EXCEPTION.md](LICENSE-EXCEPTION.md)). No CLA or copyright assignment is required.
