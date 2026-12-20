# Changelog

All notable changes to Law7 are recorded in this file, newest first. It is written for people who run the MCP server or use the data; changes that only affect how the project is built and reviewed are grouped under *Development* at the end of each version.

The format is based on [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/). Versions are the repository's git tags. Coverage counts are not repeated here: they live in [docs/SCOPE.md](docs/SCOPE.md).

A contributor whose pull request changes something a user can see adds a line under *Unreleased* (see [CONTRIBUTING.md](CONTRIBUTING.md#commits-and-pull-requests)).

## [Unreleased]

### Added

- `capture_sample.py --refetch-not-bound` (`law7.capture_sample@0.1.2`) fetches the `.sig` and the PDF once more for each sampled document whose latest check is `not_bound` with `message_digest_mismatch`, and reports per document whether the PDF and the signature hashes are the same as before or changed, with the new verdict: it tells a replaced file from a signature that does not match an unchanged one. Every attempt is recorded; identical bytes reuse their artifact row, a changed file is a new row and the first one is kept, marked `superseded_by` it; an unchanged pair is not checked twice. `--dry-run` lists the documents without a request or a write ([#201](https://github.com/mikhashev/law7/pull/201)).
- [docs/SCOPE.md](docs/SCOPE.md) section 1 (*Provenance*) and section 3.1 report the signature shares of the completed stratified sample of [issue #104](https://github.com/mikhashev/law7/issues/104): how often publication.pravo.gov.ru serves a detached signature and how often it binds the PDF, overall, regional, federal and per year, with their intervals, and the outcome of fetching the `not_bound` documents once more. The 2026-09-14 probe stays as history ([#219](https://github.com/mikhashev/law7/pull/219)).

### Changed

- Migration `016_schema_generalisation.sql` prepares the schema for a second country ([ADR 0004](docs/adr/0004-schema-generalisation.md), [#110](https://github.com/mikhashev/law7/issues/110)): country codes are stored in upper case under a check, so `list-countries` prints `RU` where it printed `ru`, the form every other tool already prints; each country records its text search configuration (`countries.fts_config`, Russia `russian`); `documents` gets the key (`country_id`, `source_id`, `source_doc_id`) of a record of one official source, filled from `eo_number`, which stays as Russia's identifier and becomes nullable for other sources; the new table `official_sources` holds `publication.pravo.gov.ru`; `consolidated_codes` gets `country_id`. No other tool output changes. Apply it after `004` (on a restored backup after `015`), then run `VACUUM (PARALLEL 0, ANALYZE) documents`; the importers of this version write the new key and need it. It stops and changes nothing on a database it does not expect, for example one with an `eo_number` that is not 16 digits or begins with `KREMLIN_`: such rows are corrected by hand first. It holds an exclusive lock on `documents` for several minutes on the full corpus (7 min 4 s measured on the restored backup), so apply it when no client reads or writes ([#213](https://github.com/mikhashev/law7/pull/213)).
- Migration `016_schema_generalisation.sql` locks `documents` before its refusals, so no row can be written between its check of `eo_number` and the backfill, and it looks for `regional_codes` and the other tables of `001_phase7c` only in the current schema, where it reads their columns; before, a table of that name later on the `search_path` could stop it. Apply it as above ([#215](https://github.com/mikhashev/law7/pull/215)).
- `fetch-and-ingest` (`scripts/search_and_ingest.py`) no longer stores a kremlin.ru document under an identifier it made up: it used to store `KREMLIN_{bank id}`, or the `nd` of a pravo.gov.ru/proxy/ips link, as the document's `eo_number`. A document without a publication.pravo.gov.ru eoNumber is now reported as `[SKIPPED] no eoNumber` with the reason and not stored ([ADR 0002](docs/adr/0002-source-adapter-contract-v0.md) D4, [#110](https://github.com/mikhashev/law7/issues/110)). The tool obtains no eoNumber from kremlin.ru, so it currently stores nothing; its search preview is unchanged. Its description, which said that it ingests what it finds into the law7 database, now says that it shows the documents and stores none of them, and README.md and docs/SETUP.md say the same ([#211](https://github.com/mikhashev/law7/pull/211)).

- The public backup `law7_backup_20260211_014519` is withdrawn from download until a new archive passes `docker/check-backup.sh`: it also held a table of article numbers taken from a commercial copy of the codes. README.md, docs/SETUP.md and docs/BACKUP_RESTORE.md no longer link it; its name and SHA256 stay for those who have it.

- The base-code import (`scripts/import/import_base_code.py`) settles an article number from official data only: the page it imports, the neighbouring articles and `scripts/import/verified_article_numbers.json`. A whole number that its neighbours contradict and that data cannot settle is kept as the official page prints it and logged as `Ambiguous article number`; before, the import could store the number a commercial copy of the code listed instead. Articles already stored change only when a code is re-imported ([#176](https://github.com/mikhashev/law7/issues/176)).

- The base-code import (`scripts/import/import_base_code.py`) refuses the 11 code ids whose stored articles migrations `005` to `012` corrected in place (`KoAP_RF`, `TK_RF`, `GK_RF`, `GK_RF_4`, `NK_RF_2`, `GRK_RF`, `UPK_RF`, `VZK_RF`, `ZK_RF`, `ZhK_RF`, `LK_RF`): a re-import deletes every row of a code and would undo those corrections. Each is reported with status `refused` before any request or write, and the script exits with status 1; `--code GK_RF` and `--code NK_RF` still import their other parts. `--allow-corrected-code` imports them into a scratch copy named by `DB_NAME`, never into the database `law7`, to measure whether the parser reproduces the corrections ([issue #182](https://github.com/mikhashev/law7/issues/182), [#209](https://github.com/mikhashev/law7/pull/209)).

### Removed

- The import's requests to the ConsultantPlus website, a commercial copy of the codes: the article-number step that asked it, the `--verify-consultant` option and the standalone scraper `scripts/import/scrape_consultant_structure.py`. Nothing writes the table `article_number_reference` any more ([#176](https://github.com/mikhashev/law7/issues/176)).
- Migration `015_drop_commercial_article_numbers.sql` removes the article numbers taken from that commercial copy: the table `article_number_reference` (5,928 rows in the 2026-02-11 public backup) and the empty columns `code_article_versions.article_number_consultant` and `article_number_pattern`. After restoring the public backup, apply it after `014`; it is idempotent and a no-op on a database built from `init.sql`. `001_fix_article_number_reference.sql` and `002_add_full_unique_constraint.sql` are no longer to be applied ([#176](https://github.com/mikhashev/law7/issues/176)).

### Fixed

- The base-code import (`scripts/import/import_base_code.py`) matches structural headings case-insensitively as label, number, and title (keeping body sentences starting with heading words or decimal references), removes the 40% digit-ratio rule, embedded UI substitutions, and short-part amendment filter inside article bodies, matches standalone UI filters against whole lines only, and carries open articles across `government.ru` pages while deduplicating page-join overlap and repeated headings ([#196](https://github.com/mikhashev/law7/pull/196), [#184](https://github.com/mikhashev/law7/issues/184)).
- The README that `docker/backup.sh` puts in a backup archive gives its counts again: a log line printed into the statistics broke every row of the table (and so the table `docker/check-backup.sh` shows), and the Qdrant point count was read from a field the collection info does not have, so it was always `N/A` ([#220](https://github.com/mikhashev/law7/pull/220)).
- The signature verifier (`scripts/tools/provenance/verify_sig.py`, now `law7.verify_sig@0.1.1`) reads a signer certificate whose length ends in the octet `0x80`: `asn1crypto` took such a length for an indefinite one, re-encoded the certificate and failed on its GOST key (`KeyError: '1.2.643.7.1.1.1.1'`), so the check was `not_measured` with `signature_unparseable`. The same happened to the certificate's public key, and signed attributes of such a length were re-sorted before hashing, which could give a false `not_bound`. Run `capture_sample.py --recheck` before the next capture: it checks the documents checked by 0.1.0 again from the kept signatures, and a capture run would fetch them again instead ([#186](https://github.com/mikhashev/law7/issues/186)).
- The sample capture (`scripts/tools/provenance/capture_sample.py`, now `law7.capture_sample@0.1.1`) takes the first document of every stratum before the second of any, so a run cut short by `--limit` reaches as many strata as it has documents; before, the first 1,000 documents came only from regional strata of 2019 and 2020 ([#104](https://github.com/mikhashev/law7/issues/104)).
- The base-code import (`scripts/import/import_base_code.py`) no longer drops article text. A numbered part after a gap in the numbering, a body paragraph under 10 or over 5,000 characters (for example the note to article 2.4 of the Code of Administrative Offences and the continuation of article 3.5 part 1 on the next kremlin.ru page), and a body that shares an element with its heading are kept, and the container `<div>` of a kremlin.ru page is no longer read as one more paragraph. A heading with no body is skipped with a logged warning by all three parsers, and an import that parses fewer than half the expected articles of a code is reported as `error` and saves nothing. Articles already stored change only when a code is re-imported, which waits on [issue #182](https://github.com/mikhashev/law7/issues/182) ([#170](https://github.com/mikhashev/law7/issues/170), [#171](https://github.com/mikhashev/law7/issues/171)).
- The base-code import (`scripts/import/import_base_code.py`) reports a multi-part code that lists no parts as `error`; since the atomic import of PR #177 it returned `success` with `parts_total: 0`, because no part had failed. The codes listed today all have parts, so their imports are unchanged ([#207](https://github.com/mikhashev/law7/pull/207), [issue #182](https://github.com/mikhashev/law7/issues/182)).
- Archives made by `docker/backup.sh` now contain `.env.example`, so `docker/check-backup.sh` no longer reports a fresh backup as incomplete: the template was copied into the backup directory after the archive had been packed. An archive that `backup.sh` made before this fix lacks the template; take a new backup, or copy `.env.example` from the repository when restoring ([#187](https://github.com/mikhashev/law7/pull/187)).

### Development

- The rule *Official sources only* covers every country and says what a test may cite (AGENTS.md, CONTRIBUTING.md, the country proposal template); the commit hook and the CI Hygiene job refuse an added line that names a commercial source host listed in `scripts/tools/git-hooks/config.toml` ([#176](https://github.com/mikhashev/law7/issues/176)).
- The glossary checker (`scripts/tools/check_glossary.py`, run by the CI Hygiene job) enforces the rule *one row per word*: a term with rows in two places of `docs/GLOSSARY.md`, in two sections or twice in one, fails the check ([#204](https://github.com/mikhashev/law7/pull/204)).
- The four CI gate scripts (`scripts/tools/ci/check_tsc.py`, `check_vitest.py`, `check_ruff.py`, `check_pytest.py`) remove the temporary directory they run their tool into once its report is read; before, every local run left a `law7-<tool>-*` directory in the system temp folder. A report passed with `--tsc-log`, `--json-report` or `--junit-xml` is left in place, and a report the system still holds open does not turn a passing run into a crash ([#217](https://github.com/mikhashev/law7/pull/217)).

## [0.1.2] - 2026-12-17

Tagged for the HTTP transport security fix under *Security*; it also carries everything merged since 0.1.1. The data is still the 2026-02-11 public backup.

### Added

- `scripts/tools/provenance/verify_sig.py`: checks a detached signature of publication.pravo.gov.ru (`/file/sig?eoNumber=…`) against its PDF in pure Python and reports the statuses defined in [docs/SCOPE.md](docs/SCOPE.md) section 1.4 with `law7.verify_sig@0.1.0`, keeping only an allowlist of the signer's certificate fields (no names, SNILS, personal INN or e-mail); `scripts/tools/provenance/capture_sample.py` records a stratified sample of PDFs and signatures in the provenance tables, on a database named only by `--database`, without keeping signature bytes in the database. Migration `014_signature_check_reason.sql` adds `signature_checks.reason`: after restoring the public backup, apply it after `013`. `docker/backup.sh` and `docker/check-backup.sh` refuse a dump that keeps signature bytes or signer fields outside the allowlist. New Python dependencies `gostcrypto` and `asn1crypto`: re-run `uv sync` ([#165](https://github.com/mikhashev/law7/pull/165)).
- Migration `013_source_provenance.sql`: empty tables for provenance records (`source_artifacts`, `source_retrievals`, `signature_checks`) and six nullable provenance columns on `document_content`, cleared automatically when the text changes; design recorded in [ADR 0001](docs/adr/0001-provenance-storage.md). After restoring the public backup, apply it after `003` and `004` ([#155](https://github.com/mikhashev/law7/pull/155)).
- Migrations `005` to `012`, which repair article numbers and article boundaries in the restored backup's code articles (for example KoAP `8.21` back to `8.2.1`, Labor Code article 399 split out of 398), plus a replayable audit of dated legal questions against the MCP tools (`scripts/tools/article-audit.md`). They are optional and overwrite rows of the 2026-02-11 snapshot: apply them to a separate restored database if you need the baseline figures of `docs/SCOPE.md` ([#83](https://github.com/mikhashev/law7/pull/83)).
- [docker/postgres/migrations/README.md](docker/postgres/migrations/README.md): what every migration does, whether it is idempotent, and which ones apply to a restored backup and in what order (`003`, `004`, `013`, then optionally `005` to `012`); never apply a prefix as a glob such as `003_*.sql` ([#160](https://github.com/mikhashev/law7/pull/160)).
- [docs/SETUP.md](docs/SETUP.md) with the full installation, restore and assistant configuration guide that used to be in the README ([#131](https://github.com/mikhashev/law7/pull/131)).
- A *Post-Restore Migrations* section in [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) ([#98](https://github.com/mikhashev/law7/pull/98)).
- [docs/SCOPE.md](docs/SCOPE.md) and [docs/GLOSSARY.md](docs/GLOSSARY.md) define the *anchored*, *reproducible* and *heuristic* states of an object and state which one each kind of Russian data can reach today; nothing in the database is anchored yet ([#142](https://github.com/mikhashev/law7/pull/142)).

### Changed

- `get-article-version` and `trace-amendment-history` label stored article text as `[IMPORTED TEXT]` with its stored record date, and treat a record as a consolidated version only when an applied amendment names that specific article. A record that holds only an editorial note now says the text is unavailable; whole-article repeal notices and complete article-addition notes are shown in full ([#78](https://github.com/mikhashev/law7/pull/78)).
- Validation error texts returned to MCP clients changed with the move to zod 4 (for example `Required` is now `Invalid input: expected string, received undefined`); the message for a fractional article number is unchanged. Update any client that matches these texts ([#96](https://github.com/mikhashev/law7/pull/96)).
- The `query-laws` tool description now states what the search does: PostgreSQL Russian full-text search, with an OR fallback when all-words matching finds nothing; it is still keyword-only ([#100](https://github.com/mikhashev/law7/pull/100)).
- Python 3.11.5 or newer is required for the data pipeline (`requires-python = ">=3.11.5"`); re-run `uv sync` ([#95](https://github.com/mikhashev/law7/pull/95)).
- Node.js 22.12 or newer: `package.json` declares `engines.node >=22.12.0`, which the updated test tooling needs ([#91](https://github.com/mikhashev/law7/pull/91), [#99](https://github.com/mikhashev/law7/pull/99)).
- MCP server dependencies updated: `@modelcontextprotocol/sdk` 1.32, `pg` 8.23 and `@qdrant/js-client-rest` 1.19, whose removed `search()` call is replaced by its Query API ([#91](https://github.com/mikhashev/law7/pull/91)).
- Python dependencies updated, including Pillow 13 (used for OCR rendering of PDF pages) ([#92](https://github.com/mikhashev/law7/pull/92)).
- The license is declared as `AGPL-3.0-or-later` in `package.json` and `pyproject.toml`, matching `LICENSE` with the linking exception in `LICENSE-EXCEPTION.md` ([#99](https://github.com/mikhashev/law7/pull/99)); the documents use the same name ([#135](https://github.com/mikhashev/law7/pull/135)).
- The README is rewritten for an international audience: goal, status, chain of trust, what works today and the tools table ([#131](https://github.com/mikhashev/law7/pull/131)). Core guides (README, DATA_PIPELINE, BACKUP_RESTORE, VISION) are aligned with what SCOPE measures, and stale backup names, ports and the old `docker-compose` spelling are replaced ([#98](https://github.com/mikhashev/law7/pull/98)).
- [docs/ROADMAP.md](docs/ROADMAP.md) is the single public plan, with a *What We Are NOT Doing Right Now* section ([#80](https://github.com/mikhashev/law7/pull/80)).
- Historical planning documents and presentations moved to `docs/archive/` with a banner ([#97](https://github.com/mikhashev/law7/pull/97)), as did `docs/AI_WORKFLOW.md` ([#152](https://github.com/mikhashev/law7/pull/152)). [docs/DISCLAIMER.md](docs/DISCLAIMER.md) gains the legal and personal-data notes salvaged from them ([#97](https://github.com/mikhashev/law7/pull/97)).
- Questions go to GitHub Discussions, and security vulnerabilities to GitHub private vulnerability reporting, as [SECURITY.md](SECURITY.md) describes ([#139](https://github.com/mikhashev/law7/pull/139)).

### Fixed

- `query-laws` and `get-statistics` refuse a `country_code` that is not in the `countries` table with `## Unknown country_code`, naming the available codes, and run no document or count query; before, such a code (for example `US`) silently removed the country filter and the tools answered for every country. `country_code` must now be two ASCII letters, in either case, and the examples no longer name `US` ([#172](https://github.com/mikhashev/law7/issues/172)).
- The base code importer no longer loses a code's stored articles when saving the new ones fails: it checks every article first, then deletes and inserts in one transaction that rolls back on any error. A failed or incomplete save is reported as `error` with the counts found and saved instead of `success`, a multi-part code succeeds only when all its parts do, and `import_base_code.py` exits with status 1 when any requested code was not imported ([#169](https://github.com/mikhashev/law7/issues/169)).
- Article lookups no longer turn a JSON number such as `12.10` into article `12.1`: a fractional number is rejected with a request to send the dotted article number as a string (`"12.10"`); whole numbers such as `105` still work ([#76](https://github.com/mikhashev/law7/pull/76)).
- The base code importer records the correct founding act for Civil Code parts two to four, Tax Code parts one and two and the Criminal Code, and fetches four codes from pravo.gov.ru that it used to skip. This applies to new imports; existing rows are not rewritten ([#77](https://github.com/mikhashev/law7/pull/77)).
- The base code importer has the pravo.gov.ru identifiers of five more codes (APK_RF, GRK_RF, UIK_RF, VZK_RF, VDK_RF) ([#79](https://github.com/mikhashev/law7/pull/79)).
- The base code importer reads inserted, hyphenated and nested superscript article numbers correctly, and the Constitution importer recovers every numbered entry of the official 2020 publication ([#83](https://github.com/mikhashev/law7/pull/83)).
- `.env.example` and `docker/.env.example` use the same database password placeholder, so copying both unchanged no longer leaves the MCP server unable to log in; the two values must match ([#134](https://github.com/mikhashev/law7/pull/134)).
- The README's `claude mcp add` command no longer passes the invalid `--node` flag ([#98](https://github.com/mikhashev/law7/pull/98)).

### Removed

- Superseded documents: `law7_enhancement_roadmap_v2.md`, `FEATURE_REQUEST_ENHANCED_PDF_OCR.md` and `.github/GITHUB_PROJECT_SETUP.md` ([#97](https://github.com/mikhashev/law7/pull/97)).

### Security

- The HTTP transport (`npm run start:http`) listened on every network interface without checking the `Host` header and without authentication, so another machine on the network, or a web page through DNS rebinding, could call every tool, including `fetch-and-ingest`, which runs the ingestion pipeline and writes to the database. It now listens on `127.0.0.1` and answers 403 to a `Host` other than `localhost`, `127.0.0.1` or `[::1]`. Another bind address needs `HOST` together with `ALLOWED_HOSTS` and `HTTP_AUTH_TOKEN` (a bearer token every request except `GET /health` must carry), and a public host name in `ALLOWED_HOSTS` needs `HTTP_AUTH_TOKEN` even on a loopback address, or the server refuses to start. Over HTTP, `fetch-and-ingest` is offered only with `HTTP_ENABLE_INGEST=1`. If you reached the HTTP server from another machine or through a proxy, set these variables as [docs/SETUP.md](docs/SETUP.md) describes; the stdio server is unchanged ([#180](https://github.com/mikhashev/law7/pull/180)).
- npm dependencies: all critical and all but one high `npm audit` advisory closed, including a forced `undici` 7.30.5 under the Qdrant client ([#91](https://github.com/mikhashev/law7/pull/91)); the last high advisory closed by zod 4 ([#96](https://github.com/mikhashev/law7/pull/96)).
- Python dependencies: advisories for Pillow, filelock, urllib3, certifi and black closed ([#92](https://github.com/mikhashev/law7/pull/92)), and for soupsieve and pytest by the Python 3.11.5 floor and pytest 9 ([#95](https://github.com/mikhashev/law7/pull/95)).

### Development

- The commit hook also refuses a SNILS number, signature and certificate files outside the synthetic fixtures, and files that carry the SNILS, INN or e-mail certificate attribute; AGENTS.md and CONTRIBUTING.md add the rule *Personal data in official artifacts* ([#165](https://github.com/mikhashev/law7/pull/165)).
- Commit hooks for private data and commit messages (`git config core.hooksPath scripts/tools/git-hooks`) ([#133](https://github.com/mikhashev/law7/pull/133)), and a CI *Hygiene* job that runs the same checks, gitleaks and the glossary checker on every pull request ([#137](https://github.com/mikhashev/law7/pull/137)); commit-message style only warns for fork pull requests ([#156](https://github.com/mikhashev/law7/pull/156)).
- `scripts/tools/text_leakcheck.py` checks an issue or pull request text before it is posted ([#140](https://github.com/mikhashev/law7/pull/140)).
- `.gitattributes` and the canonical bytes rule for derived text (`scripts/core/canonical_bytes.py`) ([#132](https://github.com/mikhashev/law7/pull/132)).
- Process documents: the reasoning chain in CONTRIBUTING ([#130](https://github.com/mikhashev/law7/pull/130), [#144](https://github.com/mikhashev/law7/pull/144)), `AGENTS.md` as the only instruction file for coding agents ([#130](https://github.com/mikhashev/law7/pull/130), [#136](https://github.com/mikhashev/law7/pull/136), [#152](https://github.com/mikhashev/law7/pull/152)), the ADR folder and process ([#141](https://github.com/mikhashev/law7/pull/141)), the country proposal ([#129](https://github.com/mikhashev/law7/pull/129)) and task ([#158](https://github.com/mikhashev/law7/pull/158)) issue templates, the merge rules ([#158](https://github.com/mikhashev/law7/pull/158)), US spelling ([#135](https://github.com/mikhashev/law7/pull/135)), and the Phase 1 and Phase 2 vocabulary in GLOSSARY ([a2ed02c](https://github.com/mikhashev/law7/commit/a2ed02c)).
- Test and lint tooling bumped with re-measured CI baselines: vitest 5 ([#91](https://github.com/mikhashev/law7/pull/91)), ruff 0.16 and black 26 ([#92](https://github.com/mikhashev/law7/pull/92)), pytest 9 ([#95](https://github.com/mikhashev/law7/pull/95)), `astral-sh/setup-uv` 10.4.2 ([#73](https://github.com/mikhashev/law7/pull/73)); `--generate` in the CI gates keeps the allowlist header and section order ([#93](https://github.com/mikhashev/law7/pull/93)).
- The scrapers' runtime `logs/` directory is no longer tracked ([#157](https://github.com/mikhashev/law7/pull/157)).

## [0.1.1] - 2026-09-14

No pull requests: these changes were committed directly, so each entry links its commit.

### Added

- `consolidated_codes` records each code's founding act: new columns `founding_act_title`, `founding_act_eo_number`, `founding_act_status` (`known`, `none` or `unknown`) and `founding_act_published_at`, and an official pravo.gov.ru URL for every row, in migration `003_consolidated_codes_official_acts.sql` and the `init.sql` seed ([e6ab2b1](https://github.com/mikhashev/law7/commit/e6ab2b1)).
- `consolidated_codes` says what each column describes: new columns `official_url_kind` (`act_publication` or `code_record`), `official_text_eo_number` and `ips_document_type`, and one convention for `founding_act_title`, in migration `004_consolidated_codes_referents.sql` ([fd7e5ec](https://github.com/mikhashev/law7/commit/fd7e5ec)). After restoring the public backup, apply `003_consolidated_codes_official_acts.sql` and then `004`; do not apply one without the other.
- [docs/SCOPE.md](docs/SCOPE.md) names the anchor horizon (the founding acts of most codes predate what publication.pravo.gov.ru holds) and splits an official artifact's state into *available* and *signed* ([2f6fb35](https://github.com/mikhashev/law7/commit/2f6fb35)), and states the rule that every recorded measurement carries its instrument and version ([488e1fd](https://github.com/mikhashev/law7/commit/488e1fd)).

### Fixed

- Wrong founding-act data in `consolidated_codes`: Civil Code parts two to four and Tax Code part two carried part one's act, Tax Code part one had the wrong year, and the Criminal Code had the State Duma adoption date instead of the act date ([e6ab2b1](https://github.com/mikhashev/law7/commit/e6ab2b1)).
- `consolidated_codes` for the Constitution: `founding_act_eo_number` is empty (there is no numbered adopting act), and the eoNumber of the 2020 official text moves to `official_text_eo_number`; names and descriptions of rows that differed from the seed are brought in line ([fd7e5ec](https://github.com/mikhashev/law7/commit/fd7e5ec)).

### Development

- CI gate baselines record the tool version that measured them and fail on a stale allowlist entry; Dependabot no longer opens semver-major version updates ([ced3e47](https://github.com/mikhashev/law7/commit/ced3e47), [694b932](https://github.com/mikhashev/law7/commit/694b932), [d453865](https://github.com/mikhashev/law7/commit/d453865)).
- GLOSSARY v3, with the citation checker validating each citation in a cell ([f7e9e08](https://github.com/mikhashev/law7/commit/f7e9e08), [39edbb4](https://github.com/mikhashev/law7/commit/39edbb4)).

## [0.1.0] - 2026-09-14

First tagged release, at the end of Stage 1 (tool honesty). The data is the frozen snapshot of 2026-02-11, published as a database backup ([docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md)); [docs/SCOPE.md](docs/SCOPE.md) at this tag records the measured state. No pull requests: entries link the commit that made the change, and *Changed*, *Removed*, *Fixed* and *Security* compare with the untagged code that was on GitHub before the tag.

### Added

- An MCP server (stdio, plus an HTTP/SSE entry point, `npm run start:http`) with the tools `query-laws`, `get-law`, `list-countries`, `get-statistics`, `get-code-structure`, `get-article-version`, `trace-amendment-history`, `search-regional-law`, `get-regional-koap-article`, `search-court-decisions`, `get-supreme-court-resolution`, `search-interpretations` and `fetch-and-ingest` ([51457db](https://github.com/mikhashev/law7/commit/51457db), [d2cbc03](https://github.com/mikhashev/law7/commit/d2cbc03)).
- A Python data pipeline: sync of federal documents from the pravo.gov.ru API, an importer of consolidated Russian codes from official sources, scrapers for ministry letters and Supreme Court resolutions, embeddings into Qdrant, and a consolidation engine that has not yet been run on real data.
- Docker Compose services for PostgreSQL (port 5433) and Qdrant (port 6333), and scripts to back up, restore and check a database backup; the public backup of 2026-02-11 with its SHA-256 ([18e719b](https://github.com/mikhashev/law7/commit/18e719b)).
- Tools refuse honestly instead of answering plausibly: `get-article-version` with `as_of_date` returns "No historical version available" (`history_available: false`) because article history has not been generated, and `trace-amendment-history` says the history is not generated ([f5999de](https://github.com/mikhashev/law7/commit/f5999de)); a code with no imported articles yields "Code not imported", and a refusal names the snapshot date and, when the requested date is later, says the corpus is frozen there ([93bfd20](https://github.com/mikhashev/law7/commit/93bfd20)).
- Every tool call is validated against the tool's schema before it runs; invalid arguments are rejected with the reasons ([f5999de](https://github.com/mikhashev/law7/commit/f5999de)).
- [docs/SCOPE.md](docs/SCOPE.md), what the project measures today against where it is going ([9306c73](https://github.com/mikhashev/law7/commit/9306c73)), including what pravo.gov.ru signs ([7ac8ba8](https://github.com/mikhashev/law7/commit/7ac8ba8), [d4a53d9](https://github.com/mikhashev/law7/commit/d4a53d9)), and [docs/GLOSSARY.md](docs/GLOSSARY.md) ([ef12455](https://github.com/mikhashev/law7/commit/ef12455)).

### Changed

- Python tooling moved from Poetry to uv: install with `uv sync`; PyTorch comes from the CUDA 12.8 index, and `fetch-and-ingest` runs Python through `uv run` ([99e7aa8](https://github.com/mikhashev/law7/commit/99e7aa8)).
- `get-statistics` reports the snapshot date, `corpus_last_write_at` (formerly `last_sync_at`), article-version and amendment counters over the consolidated codes, and a body-text length distribution ([f5999de](https://github.com/mikhashev/law7/commit/f5999de), [93bfd20](https://github.com/mikhashev/law7/commit/93bfd20)).
- `LICENSE` holds the canonical AGPL-3.0 text, and the project's linking exception moved to `LICENSE-EXCEPTION.md` ([f165fc6](https://github.com/mikhashev/law7/commit/f165fc6)).

### Removed

- Redis: the Compose service and volume, the `REDIS_*` settings and the `ioredis` dependency; the server never used it ([f5999de](https://github.com/mikhashev/law7/commit/f5999de)).
- The `use_hybrid` parameter of `query-laws`, which was never implemented; search is keyword-only ([f5999de](https://github.com/mikhashev/law7/commit/f5999de)).

### Fixed

- `get-statistics` always reported 0 Qdrant vectors, and dates could shift by a day ([f5999de](https://github.com/mikhashev/law7/commit/f5999de)).
- `get-regional-koap-article` queried columns that do not exist; it now returns a clear "No regional data" result ([f5999de](https://github.com/mikhashev/law7/commit/f5999de)).
- `restore.sh` failed on a parallel restore from standard input, and `init.sql` failed on a fresh container ([4d6e773](https://github.com/mikhashev/law7/commit/4d6e773)).
- The Qdrant container was reported unhealthy because its healthcheck used `curl`, which the image does not ship ([721929d](https://github.com/mikhashev/law7/commit/721929d)).

### Security

- At `LOG_LEVEL=debug` the server logged its configuration with database passwords to stderr, which an MCP client may store; secrets are now redacted ([f165fc6](https://github.com/mikhashev/law7/commit/f165fc6)).

### Development

- CI for the MCP server and the data pipeline, with known-failure allowlist gates, and Dependabot ([f165fc6](https://github.com/mikhashev/law7/commit/f165fc6), [57528cb](https://github.com/mikhashev/law7/commit/57528cb)); the glossary citation checker ([0904eda](https://github.com/mikhashev/law7/commit/0904eda)); Python tests fixed ([45385c0](https://github.com/mikhashev/law7/commit/45385c0)) and the manual scraper scripts moved to `scripts/scrapers_manual` ([8a80af5](https://github.com/mikhashev/law7/commit/8a80af5)).

[Unreleased]: https://github.com/mikhashev/law7/compare/v0.1.2...HEAD
[0.1.2]: https://github.com/mikhashev/law7/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/mikhashev/law7/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/mikhashev/law7/releases/tag/v0.1.0
