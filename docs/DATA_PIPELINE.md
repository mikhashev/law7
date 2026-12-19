# Law7 Data Pipeline Guide

This guide explains how to populate and maintain the Law7 database with legal documents from official Russian government sources.

## Official Data Sources

The Law7 data pipeline uses only official Russian government sources for legal documents:

| Source | URL | Purpose | Documents |
|--------|-----|---------|-----------|
| **pravo.gov.ru** | http://pravo.gov.ru/ | Official Russian legal publication portal (primary API source) | Federal laws, presidential decrees, government resolutions |
| **kremlin.ru** | http://kremlin.ru/ | Presidential administration website | Constitution, presidential decrees (KONST_RF) |
| **government.ru** | http://government.ru/ | Government website | Government resolutions, procedure codes (APK_RF, GPK_RF, UPK_RF) |

### Source Details

**pravo.gov.ru** (Primary)
- Official portal for legal publications
- Provides REST API for document access
- Contains federal laws, decrees, resolutions from 2011-present
- Document metadata includes: type, number, date, signing authority
- API endpoint: `http://publication.pravo.gov.ru/api`

**kremlin.ru**
- Source for the Russian Constitution
- Presidential decrees and orders
- Used for importing KONST_RF code

**government.ru**
- Government resolutions and orders
- Procedural codes (arbitration, civil procedure, criminal procedure)
- Used for importing APK_RF, GPK_RF, UPK_RF codes

**The rule, for every country:** legal data, and anything that decides how it is stored (article numbers, article boundaries, dates), comes only from the jurisdiction's official publications, never from a commercial or aggregator copy, not even to resolve an ambiguity. What a test may cite, and the commit-hook check that refuses commercial hosts, are under *Official Sources* in [CONTRIBUTING.md](../CONTRIBUTING.md#official-sources).

### Data Quality & Provenance Status

- Documents are fetched only from official Russian government portals (`publication.pravo.gov.ru`, `kremlin.ru`, `government.ru`, plus ministry/court scrapers where configured).
- Article numbers of the base codes are settled from official data only: the imported page, its neighbouring articles and `scripts/import/verified_article_numbers.json`. A whole number that its neighbours contradict and that this data cannot settle is kept as printed and logged as `Ambiguous article number` (issue #176); the import no longer asks a commercial copy.
- `text_hash` on `document_content`, `code_article_versions`, and `court_decisions` is an MD5 of the stored extracted text for local change detection — **not** a cryptographic hash of the official source artifact.
- Source artifact SHA-256 hashing, detached `.sig` capture, signed manifests, and automated amendment consolidation are planned for Stages 3–5 (see [SCOPE.md](SCOPE.md) and [ROADMAP.md](ROADMAP.md)).

## Minimum Setup for AI Users

> **Fastest path (~5 minutes):** Instead of running multi-hour imports from scratch, restore the public database backup — see [BACKUP_RESTORE.md](BACKUP_RESTORE.md).

> **Fresh import from official sources:** Run these 3 steps to get the consolidated legal codes working in MCP.

```bash
# 0. Configure credentials (keep root .env and docker/.env passwords in sync)
cp .env.example .env
cp docker/.env.example docker/.env

# 1. Start Docker services (PostgreSQL, Qdrant)
cd docker && docker compose up -d && cd ..

# 2. Import base legal codes (~6 hours; see docs/SCOPE.md for measured counts and KAS_RF status)
uv run python scripts/import/import_base_code.py --all

# 3. Build and start the MCP server
npm ci && npm run build
npm start
```

**What you get after these 3 steps:**
- ✅ Consolidated Russian legal codes (see [SCOPE.md](SCOPE.md) for measured counts; `KAS_RF` is tracked separately)
- ✅ `get-code-structure` - Browse code structure and articles
- ✅ `get-article-version` - Inspect stored imported article text
- ✅ `get-statistics` - Live database statistics and snapshot date

**Optional: Federal document search (`query-laws`):**
```bash
# Step 4: Sync recent federal metadata from pravo.gov.ru
# Note: --start-date currently has a known pagination bug (see docs/ROADMAP.md Stage 5);
# prefer --daily for incremental updates until Stage 5 fixes date-range filtering.
uv run python scripts/sync/initial_sync.py --daily

# Step 5: Populate document_content.full_text (required for query-laws; --skip-embeddings skips Qdrant)
# Note: query-laws runs Russian full-text search over document_content.full_text
# with plainto_tsquery (all words), falling back to an OR of the words through
# to_tsquery when that returns no rows, and does not query Qdrant in Phase 1.
# Full corpus run with embeddings takes ~16–26 hours (see Step 3 below).
uv run python scripts/sync/content_sync.py --skip-embeddings
```

After Steps 4–5 (`--skip-embeddings` is sufficient), you also get:
- ✅ `query-laws` - Keyword search over synced `document_content.full_text` (Russian full-text search with `plainto_tsquery`, all words, falling back to an OR of the words through `to_tsquery` when that returns no rows)

---

## Overview

The data pipeline consists of three main stages:

**Quick Start Order** (recommended when importing from scratch):
```
Step 1: Import Base Codes (import_base_code.py)  → Import consolidated legal codes (~6 hours)
Step 2: Document Sync (initial_sync.py)         → Fetch federal document metadata from API (daily: minutes; full history: 100+ hours)
Step 3: Content + Embeddings (content_sync.py)   → Extract API annotations and optional Qdrant vectors (~16–26 hours full corpus; optional in Phase 1)
```

**Note**: Step 1 (Import Base Codes) is independent and can be run alone to populate the foundational consolidated codes. Steps 2–3 add federal document metadata and optional annotations/vectors. See [SCOPE.md](SCOPE.md) for exact measured counts in the current public backup snapshot.

## Prerequisites

```bash
# Start services
cd docker && docker compose up -d

# Verify services are running
docker compose ps
# Should show: postgres (5433), qdrant (6333)
```

## Step 1: Import Base Legal Codes (Quick Start - Do This First!)

> **Quick Start**: Run this first to import the core consolidated legal codes (Civil Code, Labor Code, Criminal Code, etc.; see [SCOPE.md](SCOPE.md) for measured counts and `KAS_RF` status). This is completely independent from the document sync steps below.

```bash
# List all available codes
uv run python scripts/import/import_base_code.py --list

# Import all codes
uv run python scripts/import/import_base_code.py --all

# Import specific code
uv run python scripts/import/import_base_code.py --code GK_RF

# Show all available options
uv run python scripts/import/import_base_code.py --help
```

**Available options:**
| Option | Purpose |
|--------|---------|
| `--code CODE` | Import specific code (e.g., GK_RF, TK_RF, UK_RF) |
| `--all` | Import all 23 codes |
| `--source {auto,kremlin,pravo,government}` | Source to use (default: auto) |
| `--list` | List all available codes |
| `--verbose` | Enable verbose logging |
| `--allow-corrected-code` | Also import the codes that migrations `005`–`012` corrected, into a scratch copy only (see below) |

**Replacing a code's articles**: every parsed article is checked first (number, text and title present, no value longer than its column). The stored rows of the code are then deleted and the new ones inserted in one transaction, which commits only when the number of unique article numbers stored equals the number parsed. Any failure rolls it back and leaves the previous articles in place. The delete covers every row of the `code_id` in `code_article_versions`, whatever its `version_date`, so a re-import also removes versions written by consolidation (issue #169 leaves open whether it should keep them). A code, or a part of a multi-part code, whose save failed is reported with status `error`, the counts found and saved, and the reason; the script then exits with status 1 (0 when every requested code imported, and for `--list` and `--help`).

**Codes corrected by migrations**: migrations `005` to `012` corrected rows of `code_article_versions` in place (article numbers, boundaries, repeal flags) in 11 code ids: `KoAP_RF`, `TK_RF`, `GK_RF`, `GK_RF_4`, `NK_RF_2`, `GRK_RF`, `UPK_RF`, `VZK_RF`, `ZK_RF`, `ZhK_RF` and `LK_RF` (`CORRECTED_CODE_IDS` in `scripts/import/import_base_code.py`). A re-import would delete those rows and store the parser's output instead, and the migrations' guards would never match again, so the import refuses these code ids before any request or write: each is reported with status `refused` and the script exits with status 1. A multi-part code is refused part by part: `--code GK_RF` refuses `GK_RF` and `GK_RF_4` and imports `GK_RF_2` and `GK_RF_3`; `--code NK_RF` imports `NK_RF` and refuses `NK_RF_2`. The refusal stays until a re-import into a scratch copy shows that the parser reproduces the corrections ([issue #182](https://github.com/mikhashev/law7/issues/182); the migrations are listed in [docker/postgres/migrations/README.md](../docker/postgres/migrations/README.md)). For that measurement, `--allow-corrected-code` imports them into the database `DB_NAME` names; it never applies to the database `law7`.

**Article count**: a code, or a part of one, whose parse finds fewer articles than half the expected count in `KNOWN_ARTICLE_COUNTS` (`scripts/import/import_base_code.py`) is not saved: it is reported with status `error`, the count found and the threshold, and the stored articles stay as they were. A count between the threshold and the expected count is only logged as a warning.

**What the parsers keep** (issues #170 and #171). The kremlin.ru, pravo.gov.ru and government.ru parsers read only leaf blocks: a `<p>`, `<div>`, `<h3>` or `<h4>` that holds no other such block. kremlin.ru wraps all the paragraphs of a page in one unnamed `<div>`; that container is never read as text, so a page is neither repeated inside the open article nor turned into one heading. A heading is only the text of its own block, up to its first `<br>`; the rest of the block is body text. Inside an article:

- no paragraph is dropped for its length;
- no numbered paragraph is dropped for its number. When a part number skips ahead of the expected one (`1.`, a repeal note, `3.`), the kremlin parser keeps the paragraph, logs the gap and lists it under `numbering_gaps` in its parse result;
- a part number printed as `3<sup>1</sup>.` is read as `3.1.`. kremlin.ru prints such numbers as plain digits (`31.`), and those are kept as printed;
- an article heading followed by no body text is handled the same way by all three parsers: the article is skipped, the warning `heading without body` is logged, and its number is listed under `headings_without_body` in the parse result. An empty text could not be stored anyway;
- structural headings (`Раздел`, `Подраздел`, `Глава`, `§`) are matched case-insensitively as label, number, and title so uppercase headings are dropped while body sentences starting with heading words or decimal references (such as `Глава 10.1 настоящего Кодекса...`) are kept;
- digit-heavy paragraphs and short numbered parts carrying parenthetical amendment notes are kept;
- UI noise filters match whole standalone lines only (`re.fullmatch`), never substrings inside article text;
- the `government.ru` parser carries an open article across pages, deduplicating overlapping page-join text and repeated headings when a bodyless heading sits at the bottom of a page.

kremlin.ru splits its pages at a character count, sometimes inside a word (`инс` / `танции`) and sometimes between two words with no space left on either side (`в случае` / `исполнения`). The two cases look the same in the HTML, so the text of consecutive pages is still joined with a paragraph break.

**Independence Note**: This step is completely independent from Steps 2-3.
It can be run anytime, even in parallel.

---

Imports the foundational Russian legal codes from official sources.

**Available codes:**

| Code | Name (Russian) | Name (English) | kremlin.ru | pravo.gov.ru | government.ru |
|------|----------------|----------------|------------|--------------|---------------|
| KONST_RF | Конституция Российской Федерации | Constitution | ✅ | ✅ | - |
| GK_RF | Гражданский кодекс | Civil Code Part 1 | ✅ | ✅ | - |
| GK_RF_2 | Гражданский кодекс ч.2 | Civil Code Part 2 | ✅ | ✅ | - |
| GK_RF_3 | Гражданский кодекс ч.3 | Civil Code Part 3 | ✅ | ✅ | - |
| GK_RF_4 | Гражданский кодекс ч.4 | Civil Code Part 4 | ✅ | ✅ | - |
| UK_RF | Уголовный кодекс | Criminal Code | ✅ | ✅ | - |
| TK_RF | Трудовой кодекс | Labor Code | ✅ | ✅ | - |
| NK_RF | Налоговый кодекс | Tax Code Part 1 | ✅ | ✅ | ✅ |
| NK_RF_2 | Налоговый кодекс ч.2 | Tax Code Part 2 | ✅ | ✅ | ✅ |
| KoAP_RF | Кодекс об административных правонарушениях | Administrative Code | ✅ | ✅ | ✅ |
| SK_RF | Семейный кодекс | Family Code | ✅ | ✅ | - |
| ZhK_RF | Жилищный кодекс | Housing Code | ✅ | ✅ | - |
| ZK_RF | Земельный кодекс | Land Code | ✅ | ✅ | ✅ |
| APK_RF | Арбитражный процессуальный кодекс | Arbitration Procedure Code | ✅ | - | ✅ |
| GPK_RF | Гражданский процессуальный кодекс | Civil Procedure Code | ✅ | - | ✅ |
| UPK_RF | Уголовно-процессуальный кодекс | Criminal Procedure Code | ✅ | - | ✅ |
| BK_RF | Бюджетный кодекс | Budget Code | - | - | ✅ |
| GRK_RF | Градостроительный кодекс | Urban Planning Code | - | - | ✅ |
| UIK_RF | Уголовно-исполнительный кодекс | Criminal Executive Code | - | - | ✅ |
| VZK_RF | Воздушный кодекс | Air Code | - | - | ✅ |
| VDK_RF | Водный кодекс | Water Code | - | - | ✅ |
| LK_RF | Лесной кодекс | Forest Code | - | - | ✅ |
| KAS_RF | Кодекс административного судопроизводства | Administrative Procedure Code | ✅ | - | - |

**Import System Features:**
- Automatic source fallback (kremlin → pravo → government)
- Context-based article number validation for fractional articles
- Quality checking to detect source formatting errors
- Hybrid validation using surrounding articles and known ranges

**Current Status:**
- See [SCOPE.md](SCOPE.md) for measured counts of registered/imported codes and articles in the current public backup (`KAS_RF` import is tracked separately).
- Founding-act metadata lives in `consolidated_codes` (aligned by post-restore migrations `003_consolidated_codes_official_acts.sql` and `004_consolidated_codes_referents.sql`).
- Audited article-number and boundary corrections for the 2026-02-11 snapshot live in migrations `005`–`012` — see [BACKUP_RESTORE.md](BACKUP_RESTORE.md) and [article-audit.md](../scripts/tools/article-audit.md).

## Step 2: Document Metadata Sync

Fetches document metadata from `publication.pravo.gov.ru` and stores it in PostgreSQL.

> **Known limitation (`--start-date`):** Date-range pagination in `initial_sync.py` currently has an open bug tracked in [ROADMAP.md](ROADMAP.md) (Stage 5 — Freshness as a Contract). Prefer `--daily` for incremental runs or verify page bounds before running historical date-range backfills.

```bash
uv run python scripts/sync/initial_sync.py --start-date YYYY-MM-DD --end-date YYYY-MM-DD
```

**Options:**
- `--start-date` - First document date to fetch (default: 2020-01-01; see known pagination caveat above)
- `--end-date` - Last document date to fetch (default: today)
- `--block` - Filter by publication block (e.g., `president`, `government`, `all`)
- `--batch-size` - Documents per batch (default: 30, API max: 30)
- `--daily` - Run daily sync (yesterday to today)

**Examples:**

```bash
# Daily sync (recommended for cron/scheduler)
uv run python scripts/sync/initial_sync.py --daily

# Sync only federal government documents
uv run python scripts/sync/initial_sync.py --block government

# Historical range (subject to the --start-date pagination caveat above)
uv run python scripts/sync/initial_sync.py --start-date 2022-01-01
```

**Current Status:**
- See [SCOPE.md](SCOPE.md) for exact document counts, snapshot date, and content coverage in the public backup, or run the SQL queries in [Database Statistics](#database-statistics) against your local PostgreSQL instance.

## Step 3: Content Parsing + Embeddings (Optional in Phase 1)

Extracts API metadata/annotations (`title`, `name`, `complexName`) into `document_content` and optionally generates Qdrant embeddings.

> **Scope note:** `document_content` stores the API annotation/heading layer, **not** full PDF bodies (official `pravo.gov.ru` PDFs are mostly raster scans without an embedded text layer; see [SCOPE.md](SCOPE.md)). Populating `document_content.full_text` (via `--skip-embeddings`) is required for `query-laws`, which runs Russian full-text search over `document_content.full_text` with `plainto_tsquery` (all words), falling back to an OR of the words through `to_tsquery` when that returns no rows; Qdrant vectors remain optional and unused in Phase 1.

### Quick Start

```bash
# Parse API annotations only (no GPU/Qdrant required)
uv run python scripts/sync/content_sync.py --skip-embeddings

# Parse API annotations AND generate optional Qdrant embeddings in one pass
uv run python scripts/sync/content_sync.py --recreate-collection
```

**Current Status:**
- See [SCOPE.md](SCOPE.md) for measured `document_content` length distribution and Qdrant vector counts in the public backup.

**Estimated time for a full corpus sync:**
- Content parsing: 4-6 hours
- Embeddings (RTX 3060): 12-20 hours
- Total: ~16-26 hours

### Advanced Options

```bash
# Test with 100 documents first
uv run python scripts/sync/content_sync.py --limit 100 --recreate-collection

# Only parse content (skip embeddings) - for testing
uv run python scripts/sync/content_sync.py --skip-embeddings

# Only generate embeddings from existing content (resume mode)
uv run python scripts/sync/content_sync.py --skip-content --recreate-collection
```

**All Options:**
| Option | Purpose |
|--------|---------|
| `--limit N` | Process only N documents (testing) |
| `--skip-content` | Skip parsing, use existing content |
| `--skip-embeddings` | Skip embedding generation |
| `--recreate-collection` | Clear Qdrant and start fresh |

### What the Script Does

1. **Fetches documents** from PostgreSQL (by publish_date DESC)
2. **Parses content** from API metadata (title, name, complexName)
3. **Stores content** in `document_content` table
4. **Generates embeddings** using deepvk/USER2-base (GPU-accelerated)
5. **Stores vectors** in Qdrant for semantic search
6. **Automatic cleanup** - memory management, GPU cache clearing

### Memory Management

The script includes automatic memory cleanup:
- Clears embedding cache after each document
- Forces garbage collection every 50 documents
- Clears CUDA cache (if using GPU)
- Logs memory usage throughout

**Expected memory usage:**
- Model loading: ~500MB (CPU) / ~800MB (GPU)
- Per document: ~10-50MB spikes during processing
- Peaks around 2-3GB with RTX 3060

### Monitoring Progress

```bash
# Watch the logs
uv run python scripts/sync/content_sync.py --recreate-collection

# You'll see output like:
# [DOC 1/N] Постановление Правительства... (0 chars, type: xxx)
# [DOC 2/N] Указ Президента... (0 chars, type: xxx)
# ...
# [MEMORY] After 0 documents: 1234.5 MB
# Batch complete. Total chunks: 1234
```

### Checking Results

```bash
# Check content in database
docker exec law7-postgres psql -U law7 -d law7 -c "
SELECT
  COUNT(*) as total,
  COUNT(full_text) as with_content
FROM document_content;
"

# Check Qdrant collection
curl http://localhost:6333/collections/law_chunks
```

## Verification

### MCP Tools Testing

```bash
# Build and test MCP server
npm run build
npx @modelcontextprotocol/inspector node dist/index.js
```

**Test queries in MCP Inspector:**

1. **List all codes:**
   ```json
   {"name": "get-code-structure"}
   ```

2. **Get specific code structure:**
   ```json
   {
     "name": "get-code-structure",
     "arguments": {"code_id": "TK_RF", "include_articles": true, "article_limit": 10}
   }
   ```

3. **Get specific article:**
   ```json
   {
     "name": "get-article-version",
     "arguments": {"code_id": "TK_RF", "article_number": "80"}
   }
   ```

4. **Search laws:**
   ```json
   {
     "name": "query-laws",
     "arguments": {"query": "трудовой договор", "limit": 5}
   }
   ```

5. **Get statistics:**
   ```json
   {"name": "get-statistics"}
   ```

### Database Statistics

```bash
# Document counts by year
docker exec law7-postgres psql -U law7 -d law7 -c "
SELECT
  EXTRACT(YEAR FROM publish_date) as year,
  COUNT(*) as count
FROM documents
GROUP BY EXTRACT(YEAR FROM publish_date)
ORDER BY year DESC;
"

# Content coverage
docker exec law7-postgres psql -U law7 -d law7 -c "
SELECT
  COUNT(*) as total_documents,
  COUNT(dc.full_text) as with_content,
  COUNT(dc.full_text) * 100.0 / COUNT(*) as coverage_percent
FROM documents d
LEFT JOIN document_content dc ON d.id = dc.document_id;
"

# Code article counts
docker exec law7-postgres psql -U law7 -d law7 -c "
SELECT
  code_id,
  COUNT(*) as articles,
  COUNT(*) FILTER (WHERE is_current = true) as current,
  COUNT(*) FILTER (WHERE is_repealed = true) as repealed
FROM code_article_versions
GROUP BY code_id
ORDER BY code_id;
"
```

## Troubleshooting

### Issue: "value too long for type character varying(1000)"
**Fix:** Already fixed - `documents.name` is now TEXT type

### Issue: "CUDA out of memory"
**Solutions:**
- Reduce `EMBEDDING_BATCH_SIZE` in `.env` (default: 32)
- Close other GPU applications
- Use CPU: set `EMBEDDING_DEVICE=cpu` in `.env`

### Issue: "Connection refused" errors
**Fix:** Ensure Docker services are running:
```bash
cd docker && docker compose up -d
```

### Issue: Content parsing returns empty strings
**Check:** API metadata structure - some documents only have titles
**Solution:** The parser uses `title || name || complexName` fallback

## Maintenance

### Daily Sync (Recommended)

Set up a cron job to sync new documents daily:

```bash
# Add to crontab (crontab -e)
0 2 * * * cd /path/to/law7 && uv run python scripts/sync/initial_sync.py --daily
```

### Regenerate Embeddings

If you update the embedding model:

```bash
uv run python scripts/sync/content_sync.py --recreate-collection
```

### Backup Database

The project includes comprehensive backup/restore scripts for PostgreSQL and Qdrant:

```bash
cd docker
./backup.sh                 # Create full backup (PostgreSQL + Qdrant)
./restore.sh law7_backup_YYYYMMDD_HHMMSS    # Restore from backup
./check-backup.sh backups/law7_backup_*.tar.gz   # Verify backup integrity
```

**See [BACKUP_RESTORE.md](BACKUP_RESTORE.md) for complete backup/restore documentation.**

Quick manual backup (PostgreSQL only):
```bash
# Backup PostgreSQL
docker exec law7-postgres pg_dump -U law7 law7 > backup.sql

# Restore
docker exec -i law7-postgres psql -U law7 law7 < backup.sql
```

---

## Ministry Letters Import

The data pipeline includes scrapers for official ministry letters and interpretations from Russian government agencies.

### Supported Agencies

| Agency | Short Name | Source | Status |
|--------|-----------|--------|--------|
| Ministry of Finance | Минфин | minfin.gov.ru | ✅ Complete |
| Federal Tax Service | ФНС | nalog.gov.ru | ✅ Complete |
| Federal Labor Service | Роструд | rostrud.gov.ru | ✅ Complete |

### Import Ministry Letters

```bash
# Import from specific agency (last 5 years)
uv run python scripts/country_modules/russia/import/import_ministry_letters.py --agency minfin

# Import from Rostrud
uv run python scripts/country_modules/russia/import/import_ministry_letters.py --agency rostrud --since 2020-01-01

# Import without date filter
uv run python scripts/country_modules/russia/import/import_ministry_letters.py --agency rostrud --all

# Import from all agencies
uv run python scripts/country_modules/russia/import/import_ministry_letters.py

# Test with limit
uv run python scripts/country_modules/russia/import/import_ministry_letters.py --agency rostrud --limit 10
```

**Options:**
- `--agency {minfin,fns,rostrud}` - Specific agency to import
- `--since YYYY-MM-DD` - Only import letters after this date
- `--all` - Import all letters without date filter
- `--limit N` - Limit to N letters (testing)
- `--source {answers,general_documents}` - Minfin source (answers or general documents)

**Features:**
- Batch inserts (500 records per batch)
- Upsert with unique constraint to avoid duplicates
- Rate limiting (10s pause every 100 documents)
- Resume capability for failed documents

**Current Status:**
- Minfin: general documents + Q&A topics scraper
- FNS: Search API integration with Actual-only filter
- Rostrud: Documents listing with pagination (`PAGEN_1`)
- Database table: `official_interpretations` (see [SCOPE.md](SCOPE.md) for measured loaded counts)

---

## Court Decisions

### Constitutional Court (pravo.gov.ru)

```bash
# Sync Constitutional Court decisions
uv run python scripts/sync/court_sync.py --start-date 2022-01-01 --end-date 2024-12-31
```

### General Jurisdiction Courts (SUDRF)

**Status:** Selenium WebDriver implementation with Russian IP requirement

The SUDRF scraper (`sudrf_scraper.py`) fetches court decisions from the Russian
State Automated System "Justice" (ГАС РФ "Правосудие").

**Implementation:**
- Selenium WebDriver with Chrome (via webdriver-manager)
- Official search portal: https://sudrf.ru/index.php?id=300&searchtype=sp
- Anti-detection Chrome options (headless, no-sandbox, disable-blink-features)
- Form submission pattern for search queries
- Result parsing with BeautifulSoup

**Current Limitations:**

1. **Russian IP Required** 🇷🇺
   - SUDRF blocks access from outside Russia
   - Error: "недоступна" (unavailable)
   - Solution: Use Russian VPS (Yandex Cloud, Selectel)

2. **Strong Anti-Bot Protection**
   - Browser fingerprinting detects automation
   - Even Selenium with anti-detection measures may be blocked
   - May require CAPTCHA solving

3. **Geographic Restrictions**
   - Blocks non-Russian IP addresses at infrastructure level
   - Cannot bypass with headers alone

**Production Recommendations:**

| Approach | Description | Complexity |
|----------|-------------|------------|
| **Russian Server** | Run scraper from Russian VPS/proxy | Medium |
| **Regional Portals** | Use individual court websites (less restricted) | Medium |
| **Official Access** | Institutional API access from SUDRF | High |

**Testing (from Russian IP only):**

```bash
# Test SUDRF scraper (requires Russian IP)
uv run python scripts/scrapers_manual/test_sudrf_scraper.py

# Expected output: Found N decisions
# If blocked: "недоступна - ошибка 403"
```

**Code Reference:**
- [scripts/country_modules/russia/scrapers/sudrf_scraper.py](../scripts/country_modules/russia/scrapers/sudrf_scraper.py)
- Reference: [tochno-st/sudrfscraper](https://github.com/tochno-st/sudrfscraper)

**Database Table:** `court_decisions`

---

## Batch Writes to PostgreSQL

Scripts that write many rows (`scripts/sync/court_sync.py`, `scripts/country_modules/russia/import/import_ministry_letters.py`) write them in batches, not one statement and one commit per row:

- **500 rows per batch, one commit per batch.** A failure then costs at most one batch; `import_ministry_letters.py` logs a failed batch and goes on with the next one.
- **Upsert instead of checking first.** Handle duplicates with `INSERT ... ON CONFLICT` on the table's unique constraint (look it up with `\d table_name` first), not with a `SELECT` per row.
- **Rate limiting is separate.** Pauses between requests to an official source protect the source (`court_sync.py` waits 2 s after each Selenium fetch and 10 s per 100 documents between batches); batching the database writes does not replace them.

```python
from sqlalchemy import text
from scripts.core.db import get_db_connection

BATCH_SIZE = 500
with get_db_connection() as conn:
    for start in range(0, len(rows), BATCH_SIZE):
        batch = rows[start:start + BATCH_SIZE]  # a list of dicts, one per row
        conn.execute(
            text("""
                INSERT INTO table_name (col1, col2)
                VALUES (:col1, :col2)
                ON CONFLICT (col1) DO UPDATE SET col2 = EXCLUDED.col2
            """),
            batch,
        )
        conn.commit()
```

Passing a list of parameter dicts to `conn.execute(text(...), batch)` runs the driver's `executemany`. With `psycopg2`, the driver this project uses, that still sends one `INSERT` per row of the batch: SQLAlchemy 2.0 rewrites a batch into one multi-row `VALUES` statement only for Core `insert()` constructs, not for textual SQL. The gain of this pattern is one transaction per batch instead of one per row. If a batch is still too slow, measure before changing it, and record the measurement with its frame of reference ([SCOPE.md](SCOPE.md#21-one-rule-every-record-obeys)).

## Performance Tips

1. **Use GPU for embeddings** - 10x faster than CPU
2. **Batch size**: 30 is API max, don't increase
3. **Embedding batch size**: 32 works well for RTX 3060 12GB
4. **Skip documents >100KB** - Automatically skipped to prevent timeouts
5. **Memory monitoring** - Script logs usage every 50 docs

## File Reference

| Script | Purpose |
|--------|---------|
| `scripts/sync/initial_sync.py` | Fetch document metadata |
| `scripts/sync/content_sync.py` | Parse API annotations + optional Qdrant embeddings |
| `scripts/sync/fetch_amendment_content.py` | Fetch detailed amendment text |
| `scripts/sync/court_sync.py` | Fetch court decisions from pravo.gov.ru |
| `scripts/import/import_base_code.py` | Import base legal codes |
| `scripts/country_modules/russia/import/import_ministry_letters.py` | Import ministry letters (Minfin, FNS, Rostrud) |
| `scripts/crawler/pravo_api_client.py` | API client for pravo.gov.ru |
| `scripts/country_modules/russia/scrapers/ministry_scraper.py` | Scraper for ministry letters |
| `scripts/country_modules/russia/scrapers/sudrf_scraper.py` | Scraper for SUDRF general jurisdiction courts |
| `scripts/parser/html_parser.py` | Parse content from API metadata |
| `scripts/parser/court_decision_parser.py` | Parse court decisions and extract legal citations |
| `scripts/indexer/embeddings.py` | Generate embeddings with deepvk/USER2-base |
| `scripts/indexer/qdrant_indexer.py` | Store embeddings in Qdrant |
| `docker/backup.sh` | Create database backup (PostgreSQL + Qdrant) |
| `docker/restore.sh` | Restore database from backup |
| `docker/check-backup.sh` | Verify backup integrity |
