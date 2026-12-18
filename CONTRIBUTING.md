# Contributing to Law7

Thanks for contributing to Law7. This page explains how to propose, verify, and submit a change.

## Before You Start

- **Small fixes** (a bug, a typo, a broken link, a missing test): fork the repository, create a branch from `main`, and open a pull request directly against `main`.
- **Anything larger** (a new feature, a database migration, a change to MCP tool output contracts, a new dependency): open an [issue](https://github.com/mikhashev/law7/issues) first, using the [Task](.github/ISSUE_TEMPLATE/task.md) template (*What happens*, *What to do*, *Done when*), so scope and design are agreed before you write the code.
- **Looking for something to work on?** Read [docs/ROADMAP.md](docs/ROADMAP.md) (especially *What We Are NOT Doing Right Now*) and check open issues labelled [`good first issue`](https://github.com/mikhashev/law7/labels/good%20first%20issue) or [`help wanted`](https://github.com/mikhashev/law7/labels/help%20wanted).
- **Proposing a new country?** Open an issue with the [Country proposal](.github/ISSUE_TEMPLATE/country_proposal.md) template. Proposals are research about official sources only for now; code pull requests for a new country open once the gates in [issue #120](https://github.com/mikhashev/law7/issues/120) are met (see [docs/ROADMAP.md](docs/ROADMAP.md), *What We Are NOT Doing Right Now*).
- **Security problems:** do not open a public issue. Follow [SECURITY.md](SECURITY.md).

## How the Project Thinks

Every change sits at the end of one chain of reasoning. Read it top-down before changing behaviour; each link answers one question and points to the next:

```text
VISION -> SCOPE -> ROADMAP -> Issue -> options and decision -> GLOSSARY -> ADR -> code and tests -> PR -> CI and review -> merge -> SCOPE
GLOSSARY: the vocabulary for every link above; new terms are written down before they are used
```

1. [docs/VISION.md](docs/VISION.md) — **why** the project exists (`Phase 1` Russia PoC -> `Phase 2` global verifiable layer).
2. [docs/SCOPE.md](docs/SCOPE.md) — **what is true today**, measured against the live database snapshot. Coverage counts live here and nowhere else; never invent or estimate counts from memory.
3. [docs/ROADMAP.md](docs/ROADMAP.md) — the **stages** that come next, and *What We Are NOT Doing Right Now*. A stage with open work links to it through a label filter or an epic issue.
4. [Issues](https://github.com/mikhashev/law7/issues) — **units of work**, each with a *Done when*. A larger goal gets one epic issue that tracks its sub-issues (for example, [issue #120](https://github.com/mikhashev/law7/issues/120) for country adapters).
5. **Options and decision** — when a question has more than one workable answer, the options are discussed in the issue and the maintainer decides.
6. [docs/GLOSSARY.md](docs/GLOSSARY.md) — **new words first**. A change that introduces a project term adds its entry in the same pull request, before the ADR, comments and code use it.
7. [ADR](docs/adr/README.md) (architecture decision record) — **how a design question was settled**: the options considered, the choice, and why. ADRs live in `docs/adr/`; see [Proposing a Decision](#proposing-a-decision).
8. **Code, schemas, and tests** — the change itself, with tests that fail without it.
9. **Pull request** — one focused change that references the issue it implements (see [Commits and Pull Requests](#commits-and-pull-requests)); merged after CI and review.
10. **Back to SCOPE** — after the merge, what changed is measured and recorded in [docs/SCOPE.md](docs/SCOPE.md); a finished stage is marked in the ROADMAP.

**Vocabulary for every link:** [docs/GLOSSARY.md](docs/GLOSSARY.md) is read at every step and written wherever a new word appears, with the owner of each definition. Check it before naming a file, column, badge, or concept (for example, `snapshot` means a frozen state of the whole corpus, not a single article row; `Phase 1`/`Phase 2` are the product phases, while `Phase 0/7A/7C` are legacy labels not used in new text).

Two core rules guide reviews:
- **Refuse honestly rather than returning plausible-looking wrong answers.** When history or data is missing, state what is missing and why.
- **Every recorded claim carries its frame of reference** ([docs/SCOPE.md](docs/SCOPE.md) §2.1): instrument/version for measurements, source and retrieval date for external data.

## Proposing a Decision

A design question with more than one workable answer (a manifest format, a schema shape, an adapter contract) is settled in an architecture decision record. Discuss it in an issue first, then open a pull request that copies [docs/adr/TEMPLATE.md](docs/adr/TEMPLATE.md) to `docs/adr/NNNN-short-title.md` with `status: proposed`. Keep the placeholder `NNNN`: the maintainer assigns the next free number when merging and sets `status: accepted`. An accepted ADR is not edited; a new ADR supersedes it and links back. The full process and the index are in [docs/adr/README.md](docs/adr/README.md).

## Official Sources

The rule below holds for every country. It is the current rule (issue [#176](https://github.com/mikhashev/law7/issues/176)); the maintainer may tighten it, and the adapter contract (issue [#108](https://github.com/mikhashev/law7/issues/108)) is to carry it.

- **Legal data comes from official publications only.** The texts, and anything that decides how they are stored (article numbers, article boundaries, dates of publication and entry into force), come only from the jurisdiction's own *official sources* ([docs/GLOSSARY.md](docs/GLOSSARY.md)): the outlets its law designates for official publication, and the sites of the public authorities that adopt or publish the act. A commercial or aggregator copy is never a source, not even to break a tie; for Russia these are, among others, consultant.ru, garant.ru, kodeks.ru, docs.cntd.ru and pravo.ru. A capture of an official page by a web archive is a copy of that page and is cited together with the page's own URL.
- **What official data cannot settle is reported, not guessed.** When the official text leaves a value ambiguous (for example an article number printed without its dot that the neighbouring articles contradict), the import keeps what the official page prints and logs a warning; it never consults an outside list.
- **What a test oracle may cite.** A *test oracle* ([docs/GLOSSARY.md](docs/GLOSSARY.md)) is the reference a test or an audit compares our output against; it never feeds stored data. It may cite official publications and official PDFs published by public authorities. *Current rule:* a copy made by a commercial system (for example a ConsultantPlus print) is allowed as an oracle only when a public authority publishes it on its own site, and the test names that authority's URL, never the commercial system's.
- **Checked by the hooks and CI.** `checks.py diff` refuses an added line that names a host listed under `[sources] refuse_hosts` in `scripts/tools/git-hooks/config.toml` (a host covers its subdomains), in every file except the documents under `[sources] allow`, which explain this rule. A newly found commercial host goes into that list, with a test.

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
```

### CI Gates (What GitHub Actions Checks)

CI (`.github/workflows/ci.yml`) runs version-pinned allowlist gates documented in [scripts/tools/ci/README.md](scripts/tools/ci/README.md). Note that bare `uv run ruff check scripts/` exits non-zero because of the legacy finding baseline recorded in `scripts/test/known_failures.txt`; `check_ruff.py` is the actual pass/fail gate. Run all four gates locally before opening a PR:

```bash
uv run python scripts/tools/ci/check_tsc.py
uv run python scripts/tools/ci/check_vitest.py
uv run python scripts/tools/ci/check_ruff.py
uv run python scripts/tools/ci/check_pytest.py
```

(`check_tsc.py` and `check_vitest.py` use only the Python standard library and also run with plain `python` if you are only working on `src/`.)

Besides these gates, a separate job, **Hygiene**, runs on every pull request and every push to `main`, over the commits the event brings (history already on `main` is not re-checked). It fails on any refusal; warnings are printed only:

- the private-data and official-sources check of the [commit hooks](#commit-hooks-private-data-and-commit-messages) over the pull request's diff (`git diff <base>...<head> | checks.py diff -`), using the same `checks.py`;
- the commit-message check over every commit in the pull request (`checks.py log <base>..<head>`). For a pull request from a fork it runs with `--style-warnings`: Cyrillic, a bare `#N` and a header outside the Conventional Commits types only warn, while private data in a message still fails. Pull requests are merged by squash, so a fork's branch commit messages never reach `main` (the squash commit is checked on the push to `main`), and rewriting them would only add friction; the fork's branch is public, so private data still blocks;
- [gitleaks](https://github.com/gitleaks/gitleaks) over the same commits, a release binary pinned by version and sha256 in `ci.yml`, with `.gitleaks.toml` when the repository has one;
- `scripts/tools/check_glossary.py` on `docs/GLOSSARY.md`.

Findings are masked (gitleaks with `--redact`), so a secret is not printed into the public log. If you edit [docs/GLOSSARY.md](docs/GLOSSARY.md), run its shape checker before pushing:

```bash
uv run python scripts/tools/check_glossary.py docs/GLOSSARY.md
```

### Docker Services (Optional for Offline Unit Tests)

Unit tests run offline without Docker. If you need a live database (PostgreSQL on port `5433`, Qdrant on port `6333`):

```bash
cd docker
docker compose up -d
```

See [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) to restore the public database snapshot, and test the MCP server with:

```bash
npx @modelcontextprotocol/inspector node dist/index.js
```

If you change article import or article lookup, also replay the [article and edition audit](scripts/tools/article-audit.md) against a local PostgreSQL restore.

## Testing & Database Migration Rules

- **Tests with every fix:** A bug fix comes with a test that fails without the fix, plus at least one neighbouring-input check (adjacent format, boundary value, or negative case) so the fix does not break the case next to the one reported.
- **Live database tests are opt-in:** `scripts/test/db/test_source_provenance_live.py` and the drift comparison in `scripts/test/db/test_consolidated_codes_seed.py` run only when `LAW7_TEST_SCRATCH_DB` names a scratch database (for example `CREATE DATABASE law7_013_scratch TEMPLATE law7` with migrations `003`, `004` and `013` applied); they skip without the variable and refuse `law7`, the working database. Only the database name comes from the variable; `DB_NAME` is never read. The parsing checks of `init.sql` in the seed file always run.
- **Database migrations (`docker/postgres/migrations/`):** the rules for a new migration (an issue first, the next free number after checking open pull requests, idempotent, mirrored in `docker/postgres/init.sql`, a test, an ADR when the design has options) and what each existing migration does and where it applies are in one place: [docker/postgres/migrations/README.md](docker/postgres/migrations/README.md).
- **Code style:**
  - TypeScript: strict mode (`tsc` must pass with 0 errors).
  - Python: `black` (line-length 100) and `ruff` (must not increase the finding count in `scripts/test/known_failures.txt`).
  - Cross-platform paths: use `pathlib.Path` / Node `path`; CI runs on Ubuntu while contributors also run on Windows and macOS.

## Commits and Pull Requests

- **Workflow:** fork the repository, create a feature/fix branch from `main`, run the checks above, and open a pull request against `main`.
- **Write in English** using **Conventional Commits**: `<type>(<scope>): <description>` (`feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `ci`, `chore`). The `commit-msg` hook reads the same list from `scripts/tools/git-hooks/config.toml`, and a test keeps the two equal.
- Write explicit references (`issue #12`, `PR #12`) rather than bare `#12`, so commit history remains unambiguous outside GitHub's UI.
- **Keep each pull request focused on a single problem.** Split unrelated changes into separate PRs so each can be reviewed and merged independently.
- **Record user-visible changes in [CHANGELOG.md](CHANGELOG.md).** A pull request that changes something a user of the MCP server or the data can see (tool output or input, the data or its migrations, setup requirements) adds a line under *Unreleased*, in the right group (Added, Changed, Fixed, Removed, Security), says what the user has to do if anything, and links the pull request. Changes to CI, hooks or process documents go in one line under *Development*.
- **No private data** in code, tests, fixtures, or commit messages (no credentials, tokens, real personal paths, or live `.env` values).
- **Personal data in official artifacts.** Official texts are stored as published, but personal identifiers that the law does not require to be published must not go into git, fixtures, manifests, public backups or logs. That covers identifiers embedded in certificates or metadata, such as SNILS, personal tax numbers and e-mail: a detached signature from the portal names the official who signed it, so no real signature or certificate is committed (the tests use synthetic ones), `signer_observed` keeps an allowlist of certificate fields ([docs/SCOPE.md](docs/SCOPE.md) §1.4), and `docker/backup.sh` refuses a dump that breaks either rule. The commit hook refuses a SNILS number and a binary or base64 file that carries the SNILS or INN certificate attribute.
- **Check an issue or PR text before posting it:** `python scripts/tools/text_leakcheck.py draft.md` (or `-` to read stdin). It runs the private-data checks of the commit hooks below with the same settings, and also refuses a path inside a directory `.gitignore` excludes (read from `.gitignore`; build output and virtual environments listed under `[text]` in `scripts/tools/git-hooks/config.toml` pass), an absolute drive-letter path, and a relative path that leaves the repository (`../`); write repository paths from the repository root, even when quoting a document's relative link. Add `--cite <commit>` to check that every `path:N` / `path:N-M` reference names a file that exists at that commit with at least that many lines; a citation outside the repository is counted, not printed. Findings name the draft by its file name only. Exit status: 0 clean, 1 findings, 2 usage error.
- **No DCO sign-off is required** at this stage.

### Merging

- `main` accepts changes only through pull requests. A pull request merges when the required checks pass: **Node (MCP server)**, **Python (data pipeline)** and **Hygiene**. Force pushes and deleting `main` are blocked.
- **Squash** a pull request whose commits are iterations of one change; the squash subject ends with `(#N)` and its body keeps the closing keyword (`Fixes #N`).
- **Rebase** when each commit should stay in the history on its own, for example one commit per major dependency bump, or a change that follows the reasoning chain (GLOSSARY, ADR, schema, tests) step by step.
- Merge commits are disabled, so the history stays linear. A branch is deleted automatically after its pull request merges.

### Commit Hooks (Private Data and Commit Messages)

The repository is public, and a commit message cannot be fixed by a later commit. Two local hooks in `scripts/tools/git-hooks/` check a commit before it exists. CI runs the same checks on every pull request (the Hygiene job under [CI Gates](#ci-gates-what-github-actions-checks)), so the hooks are a convenience: they refuse a commit before it is made and pushed, where CI can only refuse the pull request after. Enable them once per clone:

```bash
git config core.hooksPath scripts/tools/git-hooks
```

- `pre-commit` refuses a commit whose **added lines or new file names** carry private data: a public IP address used as one (URL host, `host:port`, `user@host`, `ip=` / `host=` assignment), an e-mail address outside the allowlist, a password in a URL, an API key, token or private key header, a home path with a user name (`C:\Users\<name>`, `/c/Users/<name>`, `/mnt/c/Users/<name>`, `/home/<name>`, `/Users/<name>`), a SNILS number with a valid check number, or a term of your local denylist. Lock files and `fixtures/official/` directories are skipped for these. It also refuses a signature or certificate file by name (`*.sig`, `*.p7s`, `*.p7m`, `*.cer`, `*.crt`, `*.der`) outside `scripts/test/fixtures/synthetic/`, and an added binary file, or a base64 or PEM block in added lines, that contains the SNILS, INN or e-mail certificate attribute; these two checks skip nothing. It also refuses an added line that names a commercial source host ([Official Sources](#official-sources)) outside the files allowed under `[sources]` in `config.toml`, and prints the host in full. Findings are printed masked; a name (denylist term, user name) is printed by its kind and place only.
- `commit-msg` refuses Cyrillic (the only part of "write in English" a script can check), a bare `#N` (write `issue #N`, `PR #N` or `Fixes #N`; a squash-merge subject ending in `(#N)` passes), a subject outside the Conventional Commits types listed above, and the same private data. A long body, or a denylisted name followed by a quotation, only warns.

Both run `scripts/tools/git-hooks/checks.py` (standard library only) under the first of `python3`, `python` and `py -3` that starts and is Python 3.11 or newer. With none on `PATH` the hooks fail closed: the commit is refused, not let through unchecked. Project settings (e-mail allowlist, commit types, skipped paths, body length) live in `scripts/tools/git-hooks/config.toml`; the check code holds none of them. The same checks run by hand:

```bash
python scripts/tools/git-hooks/checks.py text draft.md            # an issue or PR draft
git diff main... | python scripts/tools/git-hooks/checks.py diff -  # a whole branch
python scripts/tools/git-hooks/checks.py log origin/main..HEAD      # its commit messages
```

**Local denylist.** Names no pattern can know (people, places, unrelated local projects) go in an untracked file: one term per line, `#` for comments, matched case-insensitively; a line `person: NAME` only adds `NAME` to the quoted-name warning. The default file is `info/private-denylist` inside the repository's git directory (`.git/info/private-denylist` in an ordinary clone, shared by its worktrees), where it can never be committed; set the environment variable `PRIVATE_DENYLIST` to use another file. The check refuses to run with a denylist that git tracks.

**Escape hatch.** `git commit --no-verify` skips both hooks locally. Use it deliberately and say so in the pull request. It does not skip CI: the Hygiene job runs the same checks over the pull request, and a test checks the whole tracked tree as if it were added today. A false positive is settled by fixing the pattern in `checks.py` or the setting in `config.toml`, with a test; a refused commit message, by rewriting the commit before the merge.

## AI-Assisted Development

If you use AI coding assistants, point them at [AGENTS.md](AGENTS.md), the only instruction file for agents in this repository. Every claim in a PR description (test counts, official legal citations, database row checks) must be verified directly rather than inferred.

## Questions?

- Check existing [issues](https://github.com/mikhashev/law7/issues), [Discussions](https://github.com/mikhashev/law7/discussions) and [docs/](docs/).
- Open questions and early ideas go to [Discussions](https://github.com/mikhashev/law7/discussions).
- To agree on the approach to a concrete change before writing code, open an [issue](https://github.com/mikhashev/law7/issues/new/choose).

## Code of Conduct & License

- Participation is governed by [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- By contributing, you agree that your contributions are licensed under the repository's [AGPL-3.0-or-later license](LICENSE) with the Section 7 linking exception ([LICENSE-EXCEPTION.md](LICENSE-EXCEPTION.md)). No CLA or copyright assignment is required.
