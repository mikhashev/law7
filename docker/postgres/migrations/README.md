# Database migrations

The PostgreSQL schema comes from two places:

- `docker/postgres/init.sql`, which PostgreSQL runs once, when the `law7-postgres` container starts on an empty data volume (`docker/docker-compose.yml` mounts it into `/docker-entrypoint-initdb.d/`);
- the SQL files in this folder, which nothing runs automatically.

There is no migration runner and no table that records which files a database has had. A file is applied by hand, from the repository root (Bash, Git Bash or WSL):

```bash
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/<file>.sql
```

When in doubt about what a database already has, look at it (`\d table_name`). Try a migration on a scratch copy first, never on the working `law7` database (see [AGENTS.md](../../../AGENTS.md), *Rules*).

Three kinds of database are meant below:

- **fresh database**: built by the current `init.sql` on an empty volume;
- **restored backup**: the public backup `law7_backup_20260211_014519`, captured on 2026-02-11 and loaded by `docker/restore.sh`, which applies no migration ([BACKUP_RESTORE.md](../../../docs/BACKUP_RESTORE.md)). It was withdrawn on 2026-12-18 and can no longer be downloaded. In this README, *restored backup* without a date always means this archive;
- **2026-12-20 backup**: the public backup `law7_backup_20261220_145012`, taken on 2026-12-20 at 07:50 UTC from the working database `law7` and loaded the same way. It already has the effects of `003_consolidated_codes_official_acts` to `016` and the two column comments of `001_add_source_column`; no file is applied to it ([Order on a restored backup](#order-on-a-restored-backup), [What the 2026-12-20 backup contains](#what-the-2026-12-20-backup-contains)). The superseded `law7_backup_20261220_124603`, taken the same day at 05:46 UTC before `016`, needs only `016`.

## Every migration

| File | Purpose | Idempotent | Already in `init.sql` | Applies to |
|---|---|---|---|---|
| [001_add_source_column.sql](001_add_source_column.sql) | Adds `source` (where the text came from) to `consolidated_codes` and `code_article_versions`, with an index and a comment on each. | yes | partly | fresh database; the restored backup already has `code_article_versions.source` (see [What the 2026-02-11 backup contains](#what-the-2026-02-11-backup-contains)) |
| [001_fix_article_number_reference.sql](001_fix_article_number_reference.sql) | Lets `article_number_reference` record articles missing from the source: makes `article_number_source` nullable and replaces the three-column unique constraint by two partial unique indexes. | no | no | none any more: `015` drops the table, so the file fails on every database once `015` has run, and on a fresh database, which never had the table. The restored backup already has its effects. Kept as a record |
| [001_phase7_countries.sql](001_phase7_countries.sql) | Adds country configuration columns to `countries` and `jurisdiction_level` / `jurisdiction_id` (with two indexes) to `documents`; fills Russia's row; marks every document without a level as `federal`. | yes | no | fresh database; restored backup not determined; the 2026-12-20 backup has `documents.jurisdiction_level` |
| [001_phase7c_regional_courts_ministry.sql](001_phase7c_regional_courts_ministry.sql) | Creates the regional (`regional_documents`, `regional_codes`, `regional_code_articles`), court (`court_decisions`, `practice_reviews`, `legal_positions`) and ministry (`government_agencies`, `official_interpretations`) tables with their indexes and `updated_at` triggers, and seeds three agencies. | no | partly | fresh database, where it fails as written ([Known gaps](#known-gaps), 1 and 2); the restored backup already has these tables |
| [002_add_full_unique_constraint.sql](002_add_full_unique_constraint.sql) | Adds a full unique index on `article_number_reference (code_id, article_number_source, article_number_consultant)`, which the importers' `ON CONFLICT` on those three columns needed. | no | no | none any more, as for `001_fix_article_number_reference`: it fails where the table does not exist, which after `015` is every database. The restored backup already has the index. Kept as a record |
| [002_add_official_interpretations_unique_constraint.sql](002_add_official_interpretations_unique_constraint.sql) | Deletes duplicate `official_interpretations` rows, then adds the unique constraint `official_interpretations_unique_doc` that the upsert of `import_ministry_letters.py` needs. | no | no | fresh database, after `001_phase7c`; restored backup not determined; the 2026-12-20 backup has the constraint |
| [003_add_download_urls_column.sql](003_add_download_urls_column.sql) | Adds `official_interpretations.download_urls`, the PDF and DOCX links of a letter. | yes | no | fresh database, after `001_phase7c`; the restored backup already has it |
| [003_consolidated_codes_official_acts.sql](003_consolidated_codes_official_acts.sql) | Anchors every `consolidated_codes` row to its founding act: adds the `founding_act_*` columns, a check on `founding_act_status` and the unique index on (number, date), and corrects every row. | yes | yes, in the form `004` leaves it | restored backup |
| [004_consolidated_codes_referents.sql](004_consolidated_codes_referents.sql) | Makes explicit what each `consolidated_codes` column describes: adds `official_url_kind`, `official_text_eo_number` and `ips_document_type`, applies one title convention and brings names and descriptions to the seed values. | yes | yes | restored backup |
| [005_koap_article_numbers.sql](005_koap_article_numbers.sql) | KoAP: restores the dot lost in four inserted article numbers (8.21 to 8.2.1 and so on). | yes | no | restored backup |
| [006_labor_article_boundaries.sql](006_labor_article_boundaries.sql) | TK_RF: renumbers 3.363 to 336.3 and splits article 399 out of the end of article 398. | yes | no | restored backup |
| [007_civil_article_boundaries.sql](007_civil_article_boundaries.sql) | GK_RF: recovers articles 452 and 453 from the text embedded in article 451. | yes | no | restored backup |
| [008_imported_repeal_notices.sql](008_imported_repeal_notices.sql) | GK_RF and TK_RF: marks as repealed the current rows whose text is a notice repealing the whole article. | yes | no | restored backup |
| [009_koap_collapsed_numbers.sql](009_koap_collapsed_numbers.sql) | KoAP: restores the dots in 39 further collapsed article numbers (1.31 to 1.3.1 and so on), keeping row IDs. | yes | no | restored backup |
| [010_code_article_numbers.sql](010_code_article_numbers.sql) | NK_RF_2 and GK_RF_4: restores flattened superscript numbers (2142.1 to 214.2.1 and so on). | yes | no | restored backup |
| [011_verified_article_numbers.sql](011_verified_article_numbers.sql) | GRK_RF, UPK_RF and VZK_RF: restores dotted numbers (81 to 8.1 and so on) and removes a foreign tail from GRK_RF 8.1. | yes | no | restored backup |
| [012_verified_land_housing_forest_numbers.sql](012_verified_land_housing_forest_numbers.sql) | ZK_RF, ZhK_RF and LK_RF: removes a decimal point put inside integer article numbers (8.6 to 86 and so on). | yes | no | restored backup |
| [013_source_provenance.sql](013_source_provenance.sql) | Adds the empty provenance schema of issue #103: `source_artifacts`, `source_retrievals`, `signature_checks`, six nullable provenance columns on `document_content` and the trigger that clears them when the text changes. | yes | yes, verbatim | restored backup; a no-op on a fresh database |
| [014_signature_check_reason.sql](014_signature_check_reason.sql) | Adds `signature_checks.reason` (issue #104): why a signature check is not `content_bound`, NULL exactly when it is, with the constraint `signature_checks_reason_check`. Rows checked before it get `signature_not_served` or `not_recorded`. Also replaces four comments `013` wrote (`source_artifacts.raw_bytes`; `signature_checks.content_bound`, `signer_authority`, `signer_observed`) with the definitions and allowlist of `docs/SCOPE.md` §1.4, since `013` is merged and not edited. Needs `013`. | yes | yes, verbatim | restored backup, after `013`; a no-op on a fresh database |
| [015_drop_commercial_article_numbers.sql](015_drop_commercial_article_numbers.sql) | Drops what held article numbers taken from a commercial copy of the codes, which nothing reads or writes since issue #176: the table `article_number_reference` (with its key, indexes and id sequence), the index `idx_code_article_versions_consultant_number` and the columns `code_article_versions.article_number_consultant` and `article_number_pattern`. Without `CASCADE`: an object that depends on the table stops it. | yes | nothing to mirror: `init.sql` creates none of these objects | restored backup, which has all of them; a database that ran the removed import code; a no-op on a fresh database |
| [016_schema_generalisation.sql](016_schema_generalisation.sql) | Schema generalisation for a second country (issue #110, [ADR 0004](../../../docs/adr/0004-schema-generalisation.md)): `countries.code` upper case under a check, with `fts_config`; the table `official_sources`; on `documents` the key (`country_id`, `source_id`, `source_doc_id`) and `source_doc_id_kind`, backfilled from `eo_number`, which becomes a nullable alias held equal by a check, and the portal columns fenced to `publication.pravo.gov.ru`; `country_code` upper case under a check on the tables of `001_phase7c`, and an empty text-keyed `regional_codes` converted to that file's shape; `consolidated_codes.country_id` and the founding-act index extended with it. Refuses, and changes nothing, on a shape it does not expect (an `eo_number` that is not 16 digits or begins with `KREMLIN_`, a non-empty text-keyed `regional_codes`, and the other cases its header lists). Needs `004`. Duration, measured on 2026-12-19 on the restored backup (`law7.dump` of `law7_backup_20260211_014519` after `003`, `004`, `013`, `014` and `015`), on the maintainer's Windows machine with Docker PostgreSQL 15.18, while another session was writing to a different database of the same server: `016` took 7 min 4 s and holds an exclusive lock on `documents` for that time, so no query against `documents` is answered meanwhile; `VACUUM (PARALLEL 0, ANALYZE) documents` then took 2 min 39 s. Apply it only when no client reads or writes. | yes | yes, verbatim | restored backup, after `004`; the superseded `law7_backup_20261220_124603`, the only file it needs; a database that ran `001_phase7c`; already in the 2026-12-20 backup (`145012`); a no-op on a fresh database |

### How the columns were checked

*Idempotent* and *Already in `init.sql`* were read from the SQL of each file and of `init.sql` at the commit that added this README; no database was used. *Applies to* combines that reading with the evidence under [What the 2026-02-11 backup contains](#what-the-2026-02-11-backup-contains) and [What the 2026-12-20 backup contains](#what-the-2026-12-20-backup-contains).

**Idempotent** means a second run on the same database raises no error and changes nothing.

- `yes` for `001_add_source_column`, `001_phase7_countries` and `003_add_download_urls_column`: only `ADD COLUMN IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, `COMMENT ON` and updates to fixed values. A second run of `001_phase7_countries` marks `federal` only documents still without a level, so documents loaded between the two runs are marked too.
- `yes` for `003`, `004`, `013` and `014`: `ADD COLUMN IF NOT EXISTS`, `CREATE ... IF NOT EXISTS`, `CREATE OR REPLACE`, a `DO` block that adds a constraint only when `pg_constraint` lacks it, and updates to fixed values. For `013` the offline test `scripts/test/test_source_provenance_sql.py` (`test_only_idempotent_statements`) checks this too.
- `yes` for `016`: every statement is guarded by the existence and the current shape of its object (`IF NOT EXISTS`, `to_regclass`, `information_schema`, `pg_constraint`, `pg_get_indexdef`), every `UPDATE` by its precondition, and its one `INSERT` has `ON CONFLICT DO NOTHING`. `scripts/test/test_schema_generalisation_sql.py` checks the statements, and `scripts/test/db/test_schema_generalisation_live.py` runs the file twice on a scratch database and on the legacy shapes of the working database.
- `yes` for `015`: only `DROP TABLE`, `DROP SEQUENCE`, `DROP INDEX` and `DROP COLUMN`, each with `IF EXISTS`. `scripts/test/test_drop_commercial_article_numbers_sql.py` checks the statements, and `scripts/test/db/test_drop_commercial_article_numbers_live.py` runs the file twice on a scratch database.
- `yes` for `005` to `012`: every update and insert requires the stored title or body to match an MD5 digest, the expected source and version date, and an empty destination number. After one run those conditions no longer hold, so a second run matches no row (`007` also inserts with `ON CONFLICT DO NOTHING`; `008` requires `NOT is_repealed`; `009` also recognises the output of an earlier version of itself).
- `no` for `001_fix_article_number_reference` and `002_add_full_unique_constraint`: `CREATE UNIQUE INDEX` without `IF NOT EXISTS`. Both run inside `BEGIN; ... COMMIT;`, so a second run fails and changes nothing.
- `no` for `001_phase7c_regional_courts_ministry`: its seven `CREATE TRIGGER` statements have no `OR REPLACE`, and its agency seed uses `ON CONFLICT DO NOTHING` on a table whose only unique key is a generated UUID, so a run that gets that far inserts the three agencies again.
- `no` for `002_add_official_interpretations_unique_constraint`: `ADD CONSTRAINT` without a guard. Its `CREATE INDEX CONCURRENTLY` also cannot run inside a transaction, so the file fails under `psql --single-transaction`.

**Already in `init.sql`** compares the objects and values a file creates with those `init.sql` creates.

- `yes, verbatim` for `013`, `014` and `016`: `init.sql` copies their statements under a header naming each file, and `scripts/test/test_source_provenance_sql.py` (`test_init_sql_mirrors_the_migration_statement_for_statement`), `scripts/test/test_signature_check_reason_sql.py` and `scripts/test/test_schema_generalisation_sql.py` fail when the two differ. For `016`, `init.sql` also seeds Russia as `'RU'`.
- `yes` for `003` and `004`, read together: `init.sql` has every column they add, the unique index `uq_consolidated_codes_founding_act`, both checks (an inline `CHECK` gets the name `consolidated_codes_<column>_check`, the name the `DO` blocks test for), and all 14 comments they write. The values of their two `UPDATE ... FROM (VALUES ...)` statements, `004` applied over `003`, were compared with the `INSERT INTO consolidated_codes` of `init.sql` for every row and seeded column, with no difference. `003` alone is older: it writes titles in the `Кодекс Российской Федерации от ...` form, the 2020 text eoNumber as the founding act of KONST_RF, and older comments, which `004` replaces. Run `003` and `004` together or not at all.
- `partly` for `001_add_source_column`: `init.sql` has `consolidated_codes.source`, `idx_consolidated_codes_source` and the comment on `consolidated_codes.source`, but not `code_article_versions.source`, `idx_code_article_versions_source`, or the comment on that column.
- `partly` for `001_phase7c_regional_courts_ministry`: `init.sql` has the function `update_updated_at_column()` and a table named `court_decisions` with a different set of columns (no `court_type`, `decision_type` or `binding_nature`); the other seven tables are not in `init.sql`.
- `nothing to mirror` for `015`: it only drops objects that `init.sql` never creates, so a fresh database already has the schema `015` leaves; `scripts/test/test_drop_commercial_article_numbers_sql.py` fails if `init.sql` names one of them.
- `no` for the rest. `article_number_reference` is not in `init.sql`: `scripts/import/import_base_code.py` (with the two partial indexes of `001_fix_article_number_reference`) and `scripts/import/scrape_consultant_structure.py` created it to hold article numbers taken from a commercial copy of the codes. Issue #176 removed that code, and `015` drops the table; `001_fix_article_number_reference` and `002_add_full_unique_constraint` stay as a record and are not to be applied. `005` to `012` repair rows of the backup, and `init.sql` seeds no article rows.

## Duplicate prefixes

Four files start with `001_`, two with `002_` and two with `003_`. They are historical: seven of them were first committed between 2026-01-22 and 2026-02-04, numbered independently of one another, and `003_consolidated_codes_official_acts.sql` reused `003` on 2026-09-14. From `004` on, every prefix belongs to one file.

The file names stay as they are, because `docs/BACKUP_RESTORE.md`, `docs/SCOPE.md`, `docs/SETUP.md` and `init.sql` cite migrations by file name. Among the duplicates, name order satisfies every dependency: `001_phase7c` creates `official_interpretations` before the `002_` and `003_` files that alter it, `001_fix_article_number_reference` comes before `002_add_full_unique_constraint`, and `003_consolidated_codes_official_acts` comes before `004`. Never apply a prefix as a glob (`003_*.sql`): the two `003_` files belong to different databases.

## Order on a restored backup

`docker/restore.sh` applies no migration, and the public backups need different files. This is the order of [BACKUP_RESTORE.md, *Post-Restore Migrations*](../../../docs/BACKUP_RESTORE.md#post-restore-migrations) and of [SCOPE.md §3](../../../docs/SCOPE.md#3-how-to-re-measure). Do not apply the `001_` and `002_` files or `003_add_download_urls_column.sql` to any of them.

### The 2026-12-20 backup (`145012`)

None. The backup `law7_backup_20261220_145012` already has `016` and every file before it that a restored backup needs, and `VACUUM (PARALLEL 0, ANALYZE) documents` ran on its source database after `016` ([What the 2026-12-20 backup contains](#what-the-2026-12-20-backup-contains)). Running `016_schema_generalisation.sql` again on a restored copy of it changed no row (restore test on a scratch database, 2026-12-20).

### The superseded 2026-12-20 backup (`124603`)

1. [016_schema_generalisation.sql](016_schema_generalisation.sql), then, outside a transaction, `VACUUM (PARALLEL 0, ANALYZE) documents`. It needs no other file: the backup `law7_backup_20261220_124603` already has `004` and the rest up to `015`. It holds an exclusive lock on `documents` for the time its row in the table above gives (measured on the 2026-02-11 backup), so apply it when no client reads or writes. The two column comments of `001_add_source_column` are missing from it too; run that file's two `COMMENT ON COLUMN` statements if you want them.

The corrections `005` to `012` are already applied in both 2026-12-20 backups, so neither holds the unmodified 2026-02-11 rows of `code_article_versions` that the baseline figures of `docs/SCOPE.md` were measured on.

### The 2026-02-11 backup (withdrawn)

1. [003_consolidated_codes_official_acts.sql](003_consolidated_codes_official_acts.sql)
2. [004_consolidated_codes_referents.sql](004_consolidated_codes_referents.sql), which needs `003`: it comments on the index `003` creates.
3. [013_source_provenance.sql](013_source_provenance.sql)
4. [014_signature_check_reason.sql](014_signature_check_reason.sql), which needs `013`.
5. [015_drop_commercial_article_numbers.sql](015_drop_commercial_article_numbers.sql), which removes the table and columns of numbers taken from a commercial copy that the backup carries. It needs no other migration.
6. [016_schema_generalisation.sql](016_schema_generalisation.sql), which needs `004`: run after `004`, a re-run of `004` would write back the founding-act index comment that `016` replaces. Then, outside a transaction, `VACUUM (PARALLEL 0, ANALYZE) documents`, since its backfill writes every `documents` row once (`PARALLEL 0` because the container's shared memory was too small for a parallel vacuum of that table on 2026-12-19).
7. Optional: `005` to `012`, in number order. They overwrite the unmodified 2026-02-11 rows of `code_article_versions`, so apply them to a separate restored database if you need the baseline figures of `docs/SCOPE.md`.

   A base re-import (`scripts/import/import_base_code.py`) deletes every row of a code, which would undo these corrections, so it refuses the 11 code ids they touch until the parser is shown to reproduce them ([DATA_PIPELINE.md](../../../docs/DATA_PIPELINE.md), *Codes corrected by migrations*; issue #182).

### What the 2026-12-20 backup contains

The backup `law7_backup_20261220_145012` (SHA256 `d9e8b9f4…3417cfa`), taken on 2026-12-20 at 07:50 UTC. Its schema was read on 2026-12-20 from the archive itself: `postgresql/law7.dump` piped through `pg_restore --schema-only` (PostgreSQL 15.18), without restoring it. Its source database had `016` applied from 05:58 to 06:05 UTC, then `VACUUM (PARALLEL 0, ANALYZE) documents`, and the two comments of `001_add_source_column` at 06:44 UTC (pull request #222).

- **Contains** the effects of `003_consolidated_codes_official_acts`, `004`, `005` to `012` (applied to the working database on 2026-12-20, [SCOPE.md](../../../docs/SCOPE.md) §1, *Consolidated codes*), `013`, `014` (the constraint `signature_checks_reason_check`) and `015` (no `article_number_reference` table, no `code_article_versions.article_number_consultant`).
- **Contains** the effects of `016_schema_generalisation`: the table `official_sources`, `countries.fts_config`, `documents.source_doc_id_kind`, `consolidated_codes.country_id`. A restore test on 2026-12-20 into a scratch database also found the rows `016` writes: country `RU` with `fts_config` `russian`, one `official_sources` row, `documents.source_doc_id` filled in all 1,136,605 rows and `consolidated_codes.country_id` in 23 of 23.
- **Contains** the effects of `001_phase7_countries` (the column `documents.jurisdiction_level`), `002_add_official_interpretations_unique_constraint` (the constraint `official_interpretations_unique_doc`) and `003_add_download_urls_column` (`official_interpretations.download_urls`).
- **Contains** both indexes of `001_add_source_column` (`idx_consolidated_codes_source`, `idx_code_article_versions_source`) and both its column comments, on `consolidated_codes.source` and `code_article_versions.source`.
- **Contains** the rows of the signature sample of issue #104 in `source_artifacts`, `source_retrievals` and `signature_checks`: hashes and keys only, no signature or PDF bytes, signer fields within the allowlist of `docs/SCOPE.md` §1.4. `docker/check-backup.sh` ran the personal data guard on the archive on 2026-12-20 and it passed. The row counts are in `docs/SCOPE.md` (*Public backup*).
- **Not checked**: the shape of the tables of `001_phase7c_regional_courts_ministry`.

The superseded `law7_backup_20261220_124603` (SHA256 `8624cca3…80bbe5bd`), taken on 2026-12-20 at 05:46 UTC, was read the same day from the schema of the working database before `016`: it has the same effects except those of `016` (no `official_sources` table, no `consolidated_codes.country_id`) and the two column comments of `001_add_source_column`.

### What the 2026-02-11 backup contains

Read from the code, not checked against a database, except where an item says otherwise:

- **Contains** `article_number_reference`, the effects of `001_fix_article_number_reference` and `002_add_full_unique_constraint`, and two columns that no file in this repository creates. Read on 2026-12-18 with `pg_restore --list` and `pg_restore --schema-only` (PostgreSQL 15.18) from `postgresql/law7.dump` of the archive `law7_backup_20260211_014519.tar.gz` (SHA256 `70a1d8fc…95f8b2`, as published): the table with 5,928 rows, a nullable `article_number_source`, the indexes `idx_article_number_reference_matched_unique`, `idx_article_number_reference_missing_unique` and `article_number_reference_full_unique`; and on `code_article_versions` the columns `article_number_consultant` and `article_number_pattern`, empty in all 6,232 rows, with the index `idx_code_article_versions_consultant_number`. `015` removes all of them.
- **Contains** `code_article_versions.source` (`001_add_source_column`): migrations `005` to `012` were written against the backup and filter on that column.
- **Contains** the tables of `001_phase7c_regional_courts_ministry`, with `court_decisions` in that file's shape rather than the shape `init.sql` gives it: `docs/SCOPE.md` §1 reports interpretations and court decisions loaded and the regional and reference tables empty, and `src/tools/search-court-decisions.ts` and `src/tools/search-interpretations.ts` read columns that only that file defines. Issue #153 records one column where the backup's `court_decisions` and `init.sql` differ.
- **Contains** `official_interpretations.download_urls` (`003_add_download_urls_column`), as `docs/BACKUP_RESTORE.md` and `docs/SCOPE.md` §3 state.
- **Does not contain** `003_consolidated_codes_official_acts`, `004`, `005` to `012`, `013`, `014` or `015`. Each was first committed after 2026-02-11 (2026-09-14, 2026-12-16, 2026-12-17 and 2026-12-18) and is written against the backup's state: `003` and `004` describe the restored rows they correct, `005` to `012` repair its rows, and `013` was measured on a restored copy after it was applied (`docs/SCOPE.md` §1).
- **Not determined**: whether the backup has the effects of `001_phase7_countries`, `002_add_official_interpretations_unique_constraint`, and the index and comments of `001_add_source_column`. All were first committed before 2026-02-11, so they may be in it. Settling it needs a fresh restore of the archive, inspected with `\d`; the working database may have had migrations applied since. Do not re-run these files to find out: `002_add_official_interpretations_unique_constraint` is not idempotent, and `001_phase7_countries` marks every document without a level as `federal`.

## Known gaps

Found while writing this README by reading the SQL; not fixed here.

1. `001_phase7c_regional_courts_ministry.sql` cannot finish under `ON_ERROR_STOP=1` on a database where it creates `regional_documents`: the index `idx_regional_documents_jurisdiction` names a column `jurisdiction_id` that the file's own `CREATE TABLE regional_documents` does not define. The file has no transaction, so the tables created before that statement stay.
2. On a fresh database the same file also fails on `idx_court_decisions_court_type` and `idx_court_decisions_binding` (the `court_decisions` of `init.sql` has neither column) and on `CREATE TRIGGER update_court_decisions_updated_at` (`init.sql` already creates it). Because it uses `CREATE TABLE IF NOT EXISTS`, it cannot give a fresh database the `court_decisions` that `search-court-decisions` reads.
3. `init.sql` has no `code_article_versions.source`, which `scripts/import/import_base_code.py` inserts. A fresh database needs `001_add_source_column.sql` before an import.
4. Closed by `016`: `001_phase7_countries.sql` updates `countries` `WHERE code = 'RU'`, and `init.sql` seeded Russia as `'ru'`, so on a fresh database that update matched no row. `init.sql` now seeds `'RU'` and `016` upper-cases the stored codes, so the comparison matches on a database built from the current `init.sql` or migrated by `016`, without editing `001` ([ADR 0004](../../../docs/adr/0004-schema-generalisation.md), D1). Run before `016` on a restored backup, it still matches no row.

Issue #149 proposes a CI check that a fresh database and a migrated one end with the same schema.

## Rules for a new migration

1. **Open an issue first**, as `CONTRIBUTING.md` requires.
2. **Number:** take the highest prefix on `main` plus one, three digits, after checking that no open pull request has taken it:

   ```bash
   git fetch origin
   git ls-tree --name-only origin/main docker/postgres/migrations/
   gh pr list --repo mikhashev/law7 --state open --limit 100 --json number,title,files \
     --jq '.[] | select(any(.files[]; .path | startswith("docker/postgres/migrations/"))) | "\(.number) \(.title)"'
   ```

   Never reuse a prefix and never rename an existing file.
3. **Make it idempotent:** a second run must raise no error and change nothing. Use `CREATE TABLE IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`, `CREATE OR REPLACE` for functions and triggers, and a `DO` block that adds a constraint only when `pg_constraint` lacks it. Guard every `UPDATE`, `INSERT` and `DELETE` by its precondition (the stored value or its digest, an empty destination), as `005` to `012` do. Wrap the statements in `BEGIN; ... COMMIT;` (no `CREATE INDEX CONCURRENTLY` inside). Run the file twice on a scratch database before opening the pull request.
4. **Mirror it in `init.sql`**, so a fresh database ends with the same schema. Migration `013` is the model: `init.sql` copies its statements verbatim under a header naming the file, and `test_init_sql_mirrors_the_migration_statement_for_statement` in `scripts/test/test_source_provenance_sql.py` fails when the two differ. A change to seeded rows goes into the matching `INSERT` of `init.sql` (`003` and `004`, guarded by `scripts/test/db/test_consolidated_codes_seed.py`). A repair of rows that exist only in the restored backup has nothing to mirror; say so in the file header.
5. **Add or extend a test:** an offline test that parses the SQL and runs in CI (`scripts/test/test_source_provenance_sql.py`), a live test that runs only against a scratch database (`scripts/test/db/test_source_provenance_live.py`, `LAW7_TEST_SCRATCH_DB`), or, for a repair of backup rows, a backup test (`src/test/tools/*-backup.test.ts`, `LAW7_TEST_PUBLIC_BACKUP=1`).
6. **Write an ADR** in `docs/adr/` when the schema change has more than one workable design, before the code ([process](../../../docs/adr/README.md)); `013` follows [ADR 0001](../../../docs/adr/0001-provenance-storage.md).
7. **Add its row** to the table above, and, if it applies to a restored backup, add it to the post-restore list in `docs/BACKUP_RESTORE.md` (and to `docs/SCOPE.md` §3 if it changes a measured figure).
