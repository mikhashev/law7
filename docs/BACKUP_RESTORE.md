# Backup and Restore Guide

This guide explains how to create and restore database backups for the law7 project.

## Table of Contents

- [Overview](#overview)
- [Quick Start: Download Latest Backup](#quick-start-download-latest-backup)
- [Creating Backups](#creating-backups)
- [Verifying Backups](#verifying-backups)
- [Restoring from Backup](#restoring-from-backup)
- [Post-Restore Migrations](#post-restore-migrations)
- [Sharing Backups](#sharing-backups)
- [Troubleshooting](#troubleshooting)

## Overview

The law7 project uses two databases:

| Database | Purpose | Backed Up? | Size (approx) |
|----------|---------|------------|---------------|
| PostgreSQL | Legal documents metadata, consolidated codes, court decisions, interpretations | Yes | ~217 MB |
| Qdrant | Optional vector embeddings (`law_chunks` collection) | Yes | ~2–300 MB (when populated) |

*Note: Redis was removed on 2026-09-14 and is not part of the stack or backups.*

**Total backup size**: 238,992,896 bytes compressed (the 2026-12-20 archive `law7_backup_20261220_145012`); 233,747,042 bytes for the superseded `law7_backup_20261220_124603`; ~218 MB for the withdrawn 2026-02-11 archive

### What Gets Backed Up

- **PostgreSQL**: All tables (`documents`, `document_content`, `consolidated_codes`, `code_article_versions`, `amendment_applications`, `court_decisions`, `official_interpretations`, reference tables)
- **Qdrant**: The `law_chunks` collection snapshot
- **Configuration**: `.env.example` template (not actual credentials)

### Database Statistics (Current Backup)

See [SCOPE.md](SCOPE.md) for the statistics `docker/check-backup.sh` printed for `law7_backup_20261220_145012.tar.gz` (data up to 2026-02-06) and for the authoritative measured counts (documents, annotation rows, consolidated code articles, court decisions, interpretations, Qdrant vectors, and snapshot freshness). SCOPE.md says for each figure the database it was measured on; most were measured on the withdrawn 2026-02-11 archive or a restored copy of it.

## Quick Start: Download Latest Backup

### Public Backup

| Property | Value |
|----------|-------|
| **File** | `law7_backup_20261220_145012.tar.gz` |
| **Size** | 238,992,896 bytes |
| **SHA256** | `d9e8b9f4771c58702baac2c91d5327161bbe98bc667e6db4d17d0457c3417cfa` |
| **Taken** | 2026-12-20 07:50 UTC by `docker/backup.sh` from the working database `law7` (the time in the file name is UTC+7) |
| **Contents** | `postgresql/law7.dump`, `qdrant/law_chunks.snapshot`, `.env.example`, `README.md` |
| **Download** | [Google Drive](https://drive.google.com/file/d/13EvWy8XcA1Ao183rxLaNY-Vx-1LMIFoS/view?usp=sharing); direct link for `curl` below |

It passed `docker/check-backup.sh` before publication (2026-12-20): all required files present, and the [personal data guard](#personal-data-guard) found no signature bytes and no signer field outside the allowlist. Its documents are those of the 2026-02-11 archive (publish dates up to 2026-02-06; no crawl has run since). Unlike that archive it already holds the effects of migrations `003_consolidated_codes_official_acts` to `016`, the audited article corrections `005`–`012` included, the two column comments of `001_add_source_column`, and the provenance rows of the signature sample of issue #104: hashes and keys only, no signature or PDF bytes. After restoring it, no SQL migration and no `VACUUM` is needed ([Post-Restore Migrations](#post-restore-migrations)).

### Superseded Archive

`law7_backup_20261220_124603.tar.gz` (233,747,042 bytes, SHA256 `8624cca3cb4c64038894b78a7c32951561201d1585c0498499eea85080bbe5bd`), taken on 2026-12-20 at 05:46 UTC, was the public backup until `law7_backup_20261220_145012` replaced it the same day. It was taken before `016` and the two column comments of `001_add_source_column` were applied to the working database. If you have it, restore it the same way and apply only `016`, then `VACUUM`: see [The superseded 2026-12-20 archive](#the-superseded-2026-12-20-archive-124603).

### Withdrawn Archive

The previous public backup was withdrawn on 2026-12-18 and can no longer be downloaded: it also held a table of article numbers taken from a commercial copy of the codes, which migration 015 removes (pull request [#191](https://github.com/mikhashev/law7/pull/191)). For those who already have it:

| Property | Value |
|----------|-------|
| **File** | `law7_backup_20260211_014519.tar.gz` (no longer downloadable) |
| **Size** | 218 MB |
| **SHA256** | `70a1d8fc6b27b67ad7f12f03f017d02b5f68a0c895447159039800965895f8b2` |

It needs more post-restore migrations than the current archive: see [The 2026-02-11 archive](#the-2026-02-11-archive-withdrawn).

### Quick Restore (5 minutes)

```bash
# 1. Clone repository and configure credentials (keep root .env and docker/.env passwords in sync)
git clone https://github.com/mikhashev/law7
cd law7
cp .env.example .env
cp docker/.env.example docker/.env

# 2. Download the archive into docker/backups/ and check its SHA256 (prints "...tar.gz: OK";
#    on macOS use "shasum -a 256 -c -" instead of "sha256sum -c -")
mkdir -p docker/backups
curl -fL -o docker/backups/law7_backup_20261220_145012.tar.gz \
  "https://drive.usercontent.google.com/download?id=13EvWy8XcA1Ao183rxLaNY-Vx-1LMIFoS&export=download&confirm=t"
(cd docker/backups && echo "d9e8b9f4771c58702baac2c91d5327161bbe98bc667e6db4d17d0457c3417cfa  law7_backup_20261220_145012.tar.gz" | sha256sum -c -)

# 3. Start Docker services and restore backup
cd docker
docker compose up -d --wait
./restore.sh law7_backup_20261220_145012
cd ..

# No post-restore SQL migration and no VACUUM: this archive already holds 016
# (see "Post-Restore Migrations" below for older archives).
```

### Legal Disclaimer

**IMPORTANT**: This backup contains legal documents from official Russian government portals (`publication.pravo.gov.ru`, `kremlin.ru`, `government.ru`). See [DISCLAIMER.md](DISCLAIMER.md) for full details.

- **Official government documents** are not objects of copyright under Russian Civil Code Article 1259(6)(1)
- **NOT for official use** in court or government bodies
- **NO guarantee of accuracy, completeness, or timeliness**
- Always verify against original sources for official purposes

The **software and database structure** are licensed under AGPL-3.0-or-later with an additional permission under Section 7 (see [LICENSE](../LICENSE) and [LICENSE-EXCEPTION.md](../LICENSE-EXCEPTION.md)).
The **official legal texts themselves** are not objects of copyright under Russian law (Civil Code Article 1259(6)(1)).

## Creating Backups

### Quick Start

```bash
cd docker
./backup.sh
```

This creates a timestamped backup in `docker/backups/`:
```
backups/
└── law7_backup_20261220_145012/
    ├── README.md
    ├── .env.example
    ├── postgresql/
    │   └── law7.dump
    └── qdrant/
        └── law_chunks.snapshot
```

### Archive Created

The script also creates a compressed archive ready for sharing:
```
law7_backup_20261220_145012.tar.gz
law7_backup_20261220_145012.tar.gz.sha256
```

### Prerequisites

Ensure containers are running before backing up:
```bash
cd docker
docker compose up -d
```

### What the Script Does

1. Checks dependencies (docker, curl, tar, sha256sum)
2. Verifies containers are running
3. Runs the [personal data guard](#personal-data-guard) and stops if it refuses
4. Dumps PostgreSQL using `pg_dump -Fc` (custom compressed format)
5. Creates Qdrant snapshot via REST API
6. Generates README with database statistics
7. Creates tar.gz archive with SHA256 checksum

### Personal Data Guard

A backup is meant to be shared, so it must not carry personal data that the law does not require to be published. A detached signature from publication.pravo.gov.ru holds the certificate of the official who signed the act, with identifiers such as SNILS, a personal INN and an e-mail address ([SCOPE.md](SCOPE.md) §1.4). Before `pg_dump`, `backup.sh` runs `docker/public-dump-guard.sql` on the database and refuses to dump it when:

- a `detached_signature` row of `source_artifacts` keeps its bytes in `raw_bytes` (the capture tool never writes them; keep signature files outside the database and the repository, `--keep-sig-dir`);
- a `source_artifacts` row of any type keeps `raw_bytes` that contain the DER encoding of a certificate attribute holding a personal identifier (SNILS, INN, OGRNIP, e-mail): the object identifiers the commit hook refuses (`refuse_oids` in `scripts/tools/git-hooks/config.toml`);
- a `source_artifacts.bytes_uri` is not a store key such as `sig/<sha256>.sig`, for example an absolute path or a `file:` URI that names a folder on someone's machine;
- a `signature_checks.signer_observed` holds a key outside the allowlist of SCOPE.md §1.4, or an `INN_LE` value that is not exactly 10 digits (a 12-digit INN is a person's).

`check-backup.sh` runs the same SQL on an archive: it restores only `source_artifacts` and `signature_checks` from the dump into a throwaway database inside the `law7-postgres` container, checks them and drops the database. It needs that container running, and it refuses the archive if the guard refuses. A dump made before migration 013 has no such tables and passes.

Check a database without making a backup, for example a scratch copy:

```bash
cd docker
LAW7_BACKUP_DB=law7_scratch ./backup.sh --guard-only
```

## Verifying Backups

### Quick Verification

```bash
cd docker
./check-backup.sh backups/law7_backup_20261220_145012.tar.gz
```

### What Gets Checked

1. Archive integrity (tar.gz format)
2. SHA256 checksum (if available)
3. Required files presence
4. Database statistics from README
5. File sizes
6. The [personal data guard](#personal-data-guard) on the dump's provenance tables (needs the `law7-postgres` container)

### Output Example (Illustrative)

```
======================================================================
                    Law7 Backup Verification
======================================================================

[====] Verifying Archive Integrity
[SUCCESS] Archive integrity: OK
[INFO] Archive size: 218.xx MB

[====] Verifying SHA256 Checksum
[SUCCESS] Checksum verification: PASSED

[====] Required Files Check
[SUCCESS]   [FOUND]  postgresql/law7.dump
[SUCCESS]   [FOUND]  qdrant/law_chunks.snapshot
[SUCCESS]   [FOUND]  .env.example
[SUCCESS]   [FOUND]  README.md

[====] Database Statistics
(Prints the table recorded in the archive's README.md — compare against docs/SCOPE.md)
```

## Restoring from Backup

### Quick Start

```bash
cd docker
./restore.sh law7_backup_20261220_145012
```

### Prerequisites for Restore

1. **Docker and Docker Compose v2** (`docker compose`) installed
   - Download from https://www.docker.com/products/docker-desktop/
2. **2+ GB free disk space**
3. **Ports available**: `5433` (PostgreSQL), `6333` (Qdrant) — or configure alternatives in `.env`
4. **Git** (to clone repository)

### Step-by-Step Restore

#### 1. Clone the Repository

```bash
git clone https://github.com/mikhashev/law7
cd law7/docker
```

#### 2. Copy and Extract Backup

```bash
# If you have the tar.gz archive
cp /path/to/law7_backup_*.tar.gz backups/
cd backups
tar -xzf law7_backup_*.tar.gz
cd ..

# OR if you already have the extracted directory
# Just copy it to backups/
```

#### 3. Configure Environment

```bash
# docker-compose.yml reads its Postgres credentials from docker/.env
# (see docker/.env.example, the canonical template for that file).
cp .env.example .env
# OR restore the credentials shipped inside the backup itself:
cp backups/law7_backup_*/.env.example .env

# Also create the repo-root .env with matching DB_PASSWORD for the MCP server and Python scripts:
cp ../.env.example ../.env

# Edit if needed (nano, vim, or any text editor)
nano .env
```

Common changes in `.env`:
```bash
# Change ports if conflicts exist
DB_PORT=5434
```

#### 4. Start Containers

```bash
docker compose up -d
```

Wait for containers to be healthy (10-20 seconds).

#### 5. Restore Database

```bash
./restore.sh law7_backup_20261220_145012
```

The script will:
1. Validate the backup
2. Extract the archive (if needed)
3. Drop and recreate PostgreSQL database
4. Restore PostgreSQL data (parallel, 4 jobs)
5. Gather planner statistics with a database-wide `ANALYZE` (on a failure the script reports it, restores Qdrant and verifies as usual, then exits with status 1; it took 4.5 s on a scratch restore of `law7_backup_20261220_145012`, 2026-12-20, PostgreSQL 15.18)
6. Delete existing Qdrant collection (if exists)
7. Upload Qdrant snapshot
8. Verify the restore

#### 6. Apply Post-Restore Migrations

`restore.sh` loads the dump as it is and does **not** automatically apply SQL migrations under `docker/postgres/migrations/`. The 2026-12-20 archive `law7_backup_20261220_145012` needs none; the superseded `law7_backup_20261220_124603` needs only `016`; the withdrawn 2026-02-11 archive needs `003`, `004` and `013` to `016`, and optionally the audited article corrections (`005`–`012`). See [Post-Restore Migrations](#post-restore-migrations) below.

#### 7. Verify Restore

```bash
# Check PostgreSQL document count
docker exec law7-postgres psql -U law7 -d law7 -c "SELECT COUNT(*) FROM documents;"

# Check Qdrant collection info
curl http://localhost:6333/collections/law_chunks

# Check code article versions
docker exec law7-postgres psql -U law7 -d law7 -c "SELECT COUNT(*) FROM code_article_versions;"
```

Compare these counts (or the output of the `get-statistics` MCP tool) against [SCOPE.md](SCOPE.md).

### Confirm Prompt

The restore script asks for confirmation before proceeding:
```
This will REPLACE the current database with the backup.
Continue? (y/N):
```

## Post-Restore Migrations

`restore.sh` loads the dump as it is and applies no SQL file under `docker/postgres/migrations/`. A published SHA-256 checksum verifies the raw `.tar.gz` archive **before** extraction and local SQL migrations; a migration the source database did not have when the archive was taken is not inside `law7.dump`. Which migrations a restore needs therefore depends on the archive.

Every migration, what it does, whether it is idempotent, whether `init.sql` already contains it and which databases it applies to: [docker/postgres/migrations/README.md](../docker/postgres/migrations/README.md).

### The 2026-12-20 archive

`law7_backup_20261220_145012.tar.gz` (SHA256 `d9e8b9f4771c58702baac2c91d5327161bbe98bc667e6db4d17d0457c3417cfa`) was taken on 2026-12-20 at 07:50 UTC from the working database `law7`, after `016_schema_generalisation` had been applied to it (05:58–06:05 UTC), then `VACUUM (PARALLEL 0, ANALYZE) documents`, and after the two column comments of `001_add_source_column` had been applied to it (06:44 UTC, pull request [#222](https://github.com/mikhashev/law7/pull/222)). It has the effects of `003_consolidated_codes_official_acts`, `004`, the audited article corrections `005`–`012`, `013`, `014`, `015` (no `article_number_reference` table; the corrected `code_article_versions` rows, [SCOPE.md](SCOPE.md) §1) and `016` (the table `official_sources`, `consolidated_codes.country_id`, `countries.fts_config`), of the earlier `001_phase7_countries` (`documents.jurisdiction_level`), `002_add_official_interpretations_unique_constraint` (the constraint `official_interpretations_unique_doc`) and `003_add_download_urls_column` (`official_interpretations.download_urls`), and both indexes and both column comments of `001_add_source_column`. The schema was read on 2026-12-20 from the archive's own `postgresql/law7.dump` with `pg_restore --schema-only` (PostgreSQL 15.18), without restoring it.

Apply nothing: no SQL migration and no `VACUUM` (`restore.sh` runs `ANALYZE` itself). A restore test on 2026-12-20 into a scratch database (`pg_restore` exit 0 in 3 min 34 s) found the effects of `016` in place (country `RU` with `fts_config` `russian`, one `official_sources` row, `documents.source_doc_id` filled in all 1,136,605 rows, `consolidated_codes.country_id` filled in 23 of 23 rows) and the comment on `consolidated_codes.source`; running `016_schema_generalisation.sql` again on it changed no row.

The article corrections `005`–`012` are already applied in this archive, so it cannot reproduce the unmodified 2026-02-11 rows of `code_article_versions`; only the 2026-02-11 archive can.

### The superseded 2026-12-20 archive (`124603`)

`law7_backup_20261220_124603.tar.gz` (SHA256 `8624cca3cb4c64038894b78a7c32951561201d1585c0498499eea85080bbe5bd`), taken on 2026-12-20 at 05:46 UTC, lacks the effects of `016` (no `official_sources` table, no `consolidated_codes.country_id`) and the two column comments of `001_add_source_column`, which were applied to the working database after it was taken. If you restored it, apply only `016`, then `VACUUM`; the comments are optional (the two `COMMENT ON COLUMN` statements of `001_add_source_column.sql`). `016` holds an exclusive lock on `documents` for several minutes (duration measured on the 2026-02-11 archive: [migrations README](../docker/postgres/migrations/README.md)), so run it before connecting any client. Run from the repository root (Bash / Git Bash / WSL — stdin redirection `<` is not supported in Windows PowerShell 5.1):

```bash
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/016_schema_generalisation.sql
docker exec law7-postgres psql -U law7 -d law7 -c "VACUUM (PARALLEL 0, ANALYZE) documents;"
```

### The 2026-02-11 archive (withdrawn)

`law7_backup_20260211_014519.tar.gz` (SHA256 `70a1d8fc6b27b67ad7f12f03f017d02b5f68a0c895447159039800965895f8b2`, no longer downloadable) was captured on `2026-02-11`, so migrations added after that date are not inside its `law7.dump`.

> **Important:** Do **not** run `003_*.sql` as a glob. `docker/postgres/migrations/003_add_download_urls_column.sql` is an earlier migration already present in the 2026-02-11 dump; only the explicit files listed below are post-backup migrations.

#### 1. Schema and `consolidated_codes` Founding-Act Alignment (Recommended for All Restores)

These migrations are idempotent. `003` and `004` align the restored `consolidated_codes` table with `docker/postgres/init.sql` (required for the opt-in drift comparison in `scripts/test/db/test_consolidated_codes_seed.py`); `013` adds the provenance schema that `init.sql` already contains (required for `scripts/test/db/test_source_provenance_live.py`), `014`, which needs `013`, adds the reason of a signature check, `015` drops the article numbers the archive holds from a commercial copy of the codes, and `016`, after `004`, generalises the schema for a second country:

- `docker/postgres/migrations/003_consolidated_codes_official_acts.sql` — verified founding acts, dates, and official URLs for all registered codes
- `docker/postgres/migrations/004_consolidated_codes_referents.sql` — explicit `official_url_kind`, `official_text_eo_number`, and `ips_document_type` referents
- `docker/postgres/migrations/013_source_provenance.sql` — the empty provenance schema of issue #103: `source_artifacts`, `source_retrievals`, `signature_checks`, nullable provenance columns on `document_content` and the trigger that clears them when the text changes. Schema only: no row is added or changed. It applies to a restored backup and to a fresh database alike; on a database built from the current `init.sql` it is a no-op.
- `docker/postgres/migrations/014_signature_check_reason.sql` — `signature_checks.reason` (issue #104), NULL exactly when a check is `content_bound`. On a restored backup it adds an empty column; rows checked before it, if any, get `signature_not_served` or `not_recorded`. A no-op on a database built from the current `init.sql`.
- `docker/postgres/migrations/015_drop_commercial_article_numbers.sql` — drops the table `article_number_reference` (5,928 rows in the 2026-02-11 archive), its indexes and id sequence, and the empty columns `code_article_versions.article_number_consultant` and `article_number_pattern` with their index: article numbers once taken from a commercial copy of the codes, which nothing reads or writes since issue #176. No other row or column changes. A no-op on a database built from the current `init.sql`, which never had them.
- `docker/postgres/migrations/016_schema_generalisation.sql` — the schema generalisation of issue #110 ([ADR 0004](adr/0004-schema-generalisation.md)): country codes stored in upper case (`ru` becomes `RU`) with each country's text search configuration (`fts_config`); the table `official_sources`; on `documents` the key (`country_id`, `source_id`, `source_doc_id`) backfilled from `eo_number`, which stays as Russia's alias; `consolidated_codes.country_id`. It refuses, and changes nothing, on a shape it does not expect, for example an `eo_number` that is not 16 digits. Needs `004`. The backfill writes every `documents` row once: run the `VACUUM` below after it. Its other effects on a fresh database are already in `init.sql`.

Run from the repository root (Bash / Git Bash / WSL — stdin redirection `<` is not supported in Windows PowerShell 5.1):

```bash
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/003_consolidated_codes_official_acts.sql
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/004_consolidated_codes_referents.sql
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/013_source_provenance.sql
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/014_signature_check_reason.sql
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/015_drop_commercial_article_numbers.sql
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/016_schema_generalisation.sql
docker exec law7-postgres psql -U law7 -d law7 -c "VACUUM (PARALLEL 0, ANALYZE) documents;"
```

#### 2. Audited Article Corrections (`005`–`012`)

These migrations apply verified article-number, article-boundary, and repeal-notice fixes to `code_article_versions` while preserving original import timestamps:

- `005_koap_article_numbers.sql`
- `006_labor_article_boundaries.sql`
- `007_civil_article_boundaries.sql`
- `008_imported_repeal_notices.sql`
- `009_koap_collapsed_numbers.sql`
- `010_code_article_numbers.sql`
- `011_verified_article_numbers.sql`
- `012_verified_land_housing_forest_numbers.sql`

> **Baseline vs. migrated database (per [SCOPE.md](SCOPE.md) §3):** Applying `005`–`012` updates `code_article_versions` in place and **overwrites the unmodified 2026-02-11 baseline**. Keep an unmigrated restore if you need to reproduce the raw baseline figures in `SCOPE.md`. To run the article audit (`LAW7_TEST_PUBLIC_BACKUP=1 npm test` or `node scripts/tools/audit_articles.mjs`; see [article-audit.md](../scripts/tools/article-audit.md)), apply `005`–`012` to a **separate** restored database (or accept modifying `law7` in place for day-to-day local queries).

Run from the repository root (Bash / Git Bash / WSL — set `TARGET_DB` to your separate audit database, or `law7` if migrating your working database in place):

```bash
TARGET_DB=law7_audit   # or law7 to migrate the working database in place
for migration in \
  docker/postgres/migrations/005_koap_article_numbers.sql \
  docker/postgres/migrations/006_labor_article_boundaries.sql \
  docker/postgres/migrations/007_civil_article_boundaries.sql \
  docker/postgres/migrations/008_imported_repeal_notices.sql \
  docker/postgres/migrations/009_koap_collapsed_numbers.sql \
  docker/postgres/migrations/010_code_article_numbers.sql \
  docker/postgres/migrations/011_verified_article_numbers.sql \
  docker/postgres/migrations/012_verified_land_housing_forest_numbers.sql
do
  docker exec -i law7-postgres psql -U law7 -d "$TARGET_DB" -v ON_ERROR_STOP=1 < "$migration" || exit 1
done
```

## Sharing Backups

### What to Share

Share these files:
```
law7_backup_20261220_145012.tar.gz
law7_backup_20261220_145012.tar.gz.sha256
```

### How to Share

Options:
1. **File sharing service**: Google Drive, Dropbox, OneDrive, WeTransfer
2. **Direct download**: Host on a web server
3. **Git LFS**: For version-controlled backups (large files)

### What Your Friend Needs

Tell them to:
1. Install Docker Desktop
2. Clone this repository: `git clone https://github.com/mikhashev/law7`
3. Follow restore instructions above

### Verification Before Sharing

```bash
./check-backup.sh backups/law7_backup_*.tar.gz
```

## Troubleshooting

### Port Already in Use

**Error**: `port is already allocated`

**Solution**: Change ports in `docker/.env`:
```bash
DB_PORT=5434       # Instead of 5433
# Qdrant URL in .env must also match
```

### Out of Memory During Restore

**Error**: `memory exhausted` or `out of memory`

**Solution**: Restore PostgreSQL with single thread:
```bash
docker exec -i law7-postgres pg_restore -U law7 -d law7 -j 1 \
    --clean --if-exists --no-owner --no-acl < postgresql/law7.dump
```

### Qdrant Collection Already Exists

**Error**: `collection already exists`

**Solution**: Manually delete before restore:
```bash
curl -X DELETE "http://localhost:6333/collections/law_chunks"
./restore.sh law7_backup_20261220_145012
```

### Checksum Verification Failed

**Error**: `SHA256 checksum mismatch`

**Solutions**:
1. Re-download the backup
2. Check if file was corrupted during transfer
3. Verify with sender: `sha256sum law7_backup_*.tar.gz`

### Containers Not Starting

**Error**: Containers fail to start

**Solutions**:
```bash
# Check Docker is running
docker ps

# Check logs
docker compose logs postgres
docker compose logs qdrant

# Re-create containers
docker compose down -v
docker compose up -d
```

### Permission Denied on Scripts

**Error**: `Permission denied: ./backup.sh`

**Solution**: Make scripts executable:
```bash
chmod +x docker/backup.sh
chmod +x docker/restore.sh
chmod +x docker/check-backup.sh
```

**Windows (Git Bash)**:
```bash
# Run with bash explicitly
bash docker/backup.sh
```

### Windows-Specific Issues

**Git Bash**: Scripts should work natively.

**WSL**: Scripts work natively.

**PowerShell/CMD**: Use Git Bash or WSL to run scripts.

### Backup Too Large

If backup is too large to share:
1. Exclude Qdrant (can rebuild from PostgreSQL):
   - Edit `backup.sh` to skip Qdrant
   - Recipient runs content sync to rebuild embeddings
2. Split archive:
   ```bash
   split -b 500M law7_backup.tar.gz law7_backup.tar.gz.part.
   ```
   Recipient joins:
   ```bash
   cat law7_backup.tar.gz.part.* > law7_backup.tar.gz
   ```

### Slow Restore

Restore speed depends on:
- Disk I/O speed
- Docker performance
- Database size

**Tips**:
- Use SSD for Docker storage
- Allocate more resources to Docker Desktop
- Close other applications during restore

## Advanced Usage

### Automated Backups

Create a cron job or scheduled task:

**Linux/macOS (cron)**:
```bash
# Edit crontab
crontab -e

# Add: Daily backup at 2 AM
0 2 * * * cd /path/to/law7/docker && ./backup.sh
```

**Windows (Task Scheduler)**:
1. Open Task Scheduler
2. Create Basic Task
3. Trigger: Daily at 2:00 AM
4. Action: Start a program
   - Program: `C:\Program Files\Git\bin\bash.exe`
   - Arguments: `-c "cd /c/path/to/law7/docker && ./backup.sh"`

### Backup to Remote Location

```bash
# After backup, send to remote server
./backup.sh
scp backups/law7_backup_*.tar.gz user@server:/backups/

# Or use rclone for cloud storage
./backup.sh
rclone copy backups/law7_backup_*.tar.gz remote:law7-backups/
```

### Partial Restore (PostgreSQL Only)

If you only need to restore PostgreSQL:
```bash
docker exec law7-postgres psql -U law7 -d postgres -c "DROP DATABASE IF EXISTS law7;"
docker exec law7-postgres psql -U law7 -d postgres -c "CREATE DATABASE law7;"

# pg_restore -j (parallel) cannot read from standard input, so copy the dump
# into the container first (see docker/restore.sh):
docker cp postgresql/law7.dump law7-postgres:/tmp/law7.dump
docker exec law7-postgres pg_restore -U law7 -d law7 -j 4 --no-owner --no-acl /tmp/law7.dump
docker exec law7-postgres rm -f /tmp/law7.dump
```

### Export to SQL (Plain Text)

For human-readable backup:
```bash
docker exec law7-postgres pg_dump -U law7 -d law7 > law7.sql
```

Restore:
```bash
docker exec -i law7-postgres psql -U law7 -d law7 < law7.sql
```

## Additional Resources

- [SCOPE.md](SCOPE.md) - Measured current state and baseline vs. migrated rules
- [ROADMAP.md](ROADMAP.md) - Planned stages and out-of-scope list
- [README.md](../README.md) - Project overview
- [SETUP.md](SETUP.md) - Installation and setup
- [DATA_PIPELINE.md](DATA_PIPELINE.md) - Data pipeline documentation
- [article-audit.md](../scripts/tools/article-audit.md) - Replaying the article audit on a migrated backup
- [PostgreSQL Documentation](https://www.postgresql.org/docs/current/backup.html)
- [Qdrant Snapshots](https://qdrant.tech/documentation/concepts/snapshots/)
