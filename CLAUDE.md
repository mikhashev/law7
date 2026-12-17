# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

> **Authoritative project docs:** Read [docs/SCOPE.md](docs/SCOPE.md) (measured current state — single source of truth for all coverage counts), [docs/ROADMAP.md](docs/ROADMAP.md) (active stages and out-of-scope list), [docs/GLOSSARY.md](docs/GLOSSARY.md) (project vocabulary), [CONTRIBUTING.md](CONTRIBUTING.md) (workflow and conventions), and [scripts/tools/ci/README.md](scripts/tools/ci/README.md) (CI gates and allowlists).

## Project Overview

Law7 is a legal document system built from two components sharing a local PostgreSQL database:
- **Data Pipeline (Python)** in `/scripts` - Fetches official Russian legal metadata and consolidated codes (`publication.pravo.gov.ru`, `kremlin.ru`, `government.ru`), parses HTML/PDF metadata, and optionally generates Qdrant embeddings
- **MCP Server (TypeScript)** in `/src` - Queries PostgreSQL and serves legal document lookups to AI assistants via MCP protocol

```
Python Pipeline → PostgreSQL (+ optional Qdrant) → TypeScript MCP Server → AI Assistants
```

## Development Commands

### TypeScript (MCP Server)
```bash
npm ci                 # Install dependencies from package-lock.json
npm run build          # Compile TypeScript
npm test               # Run Vitest suite directly
npm run dev            # Build and start server
npm start              # Start compiled server
npx @modelcontextprotocol/inspector node dist/index.js  # Test MCP tools

# CI gates (run these before opening a PR; see scripts/tools/ci/README.md)
python scripts/tools/ci/check_tsc.py
python scripts/tools/ci/check_vitest.py
```

### Python (Data Pipeline)
```bash
uv sync                    # Install dependencies from uv.lock
uv run python scripts/sync/initial_sync.py        # Initial metadata import (note --start-date caveat in DATA_PIPELINE.md)
uv run python scripts/sync/content_sync.py        # Extract API metadata/annotations + optional embeddings
uv run python scripts/import/import_base_code.py  # Import base legal codes
uv run black scripts/         # Format Python code (line-length: 100)
uv run pytest scripts/        # Run pytest directly

# CI gates (bare `uv run ruff check scripts/` fails against the tracked baseline; use the gate scripts)
uv run --no-sync python scripts/tools/ci/check_ruff.py
uv run --no-sync python scripts/tools/ci/check_pytest.py

# Local documentation check (not run by .github/workflows/ci.yml)
python scripts/tools/check_glossary.py
```

**See [docs/DATA_PIPELINE.md](docs/DATA_PIPELINE.md) for complete data pipeline instructions and [scripts/tools/ci/README.md](scripts/tools/ci/README.md) for CI gate details.**

### Docker Services
```bash
cd docker && docker compose up -d    # Start PostgreSQL (5433), Qdrant (6333)
docker compose logs -f postgres      # View logs
docker compose down                  # Stop services
```

**Note**: Non-default ports are used to avoid conflicts with standard local services: PostgreSQL **5433**, Qdrant **6333**.

### Database Backup and Restore
```bash
cd docker
./backup.sh                 # Create database backup (PostgreSQL + Qdrant)
./restore.sh law7_backup_YYYYMMDD_HHMMSS    # Restore from backup
./check-backup.sh backups/law7_backup_*.tar.gz   # Verify backup integrity
```

After restoring the public 2026-02-11 backup, apply post-restore SQL migrations in `docker/postgres/migrations/` (`003_consolidated_codes_official_acts.sql`, `004_consolidated_codes_referents.sql`, and audited article fixes `005`–`012` as needed). **See [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) for exact commands and unmigrated vs. migrated notes.**

## Installation

### Prerequisites
- Python 3.11.5+ with [uv](https://docs.astral.sh/uv/)
- Node.js 22.12+ with npm (required by Vitest 5; CI runs Node 24)
- Docker & Docker Compose v2 (`docker compose`)

### Windows Setup

```bash
# Install uv (if not already installed)
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"

# Configure credentials (keep root .env and docker/.env passwords in sync)
cp .env.example .env
cp docker/.env.example docker/.env

# Start Docker services
cd docker
docker compose up -d
cd ..

# Install Python and Node dependencies
uv sync
npm ci

# Build and run
npm run build
npm start
```

### macOS/Linux Setup

```bash
# Install uv (if not already installed)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Configure credentials (keep root .env and docker/.env passwords in sync)
cp .env.example .env
cp docker/.env.example docker/.env

# Start Docker services
cd docker
docker compose up -d
cd ..

# Install dependencies
uv sync
npm ci

# Build and run
npm run build
npm start
```

### Verify Installation

```bash
# Test Docker services
cd docker && docker compose ps && cd ..

# Test Python environment
uv run python -c "import scripts.core.db; print('Python OK')"

# Test TypeScript build and CI gates
npm run build
python scripts/tools/ci/check_tsc.py
python scripts/tools/ci/check_vitest.py
uv run --no-sync python scripts/tools/ci/check_ruff.py
uv run --no-sync python scripts/tools/ci/check_pytest.py
```

## Architecture

### TypeScript MCP Server (`/src`)

See [docs/SCOPE.md](docs/SCOPE.md) for the measured tool count and per-tool data availability.

| Tool | Purpose |
|------|---------|
| `query-laws` | Keyword search over individual legal documents (`document_content.full_text` via PostgreSQL Russian full-text search: `to_tsvector` / `plainto_tsquery`; semantic/hybrid search is not implemented in Phase 1) |
| `get-law` | Retrieve specific document by `eo_number` |
| `list-countries` | List supported countries (currently Russia) |
| `get-statistics` | Get live database statistics, snapshot date, and content coverage |
| `get-code-structure` | Get structure of consolidated legal codes |
| `get-article-version` | Retrieve stored imported article text (refuses explicitly with `history_available: false` when `as_of_date` is requested without history) |
| `trace-amendment-history` | Report amendment history status of a consolidated code or specific article (`history_available: false` until consolidation runs) |
| `search-regional-law` | Search regional Russian legislation (tables currently empty — returns honest empty result) |
| `get-regional-koap-article` | Retrieve a specific article from a regional Administrative Code (tables currently empty — returns honest empty result) |
| `search-court-decisions` | Search Supreme Court and Constitutional Court decisions |
| `get-supreme-court-resolution` | Get a specific Supreme Court plenary resolution |
| `search-interpretations` | Search official ministry interpretations (letters, guidance) |
| `fetch-and-ingest` | Fetch legal documents from external sources (`kremlin.ru`) and ingest into the database |

Key files:
- `src/index.ts` - MCP server entry point
- `src/server.ts` - MCP server setup with tool registration
- `src/config.ts` - Configuration (reads from `.env`)
- `src/db/` - Database clients (PostgreSQL, Qdrant)
- `src/tools/` - Individual MCP tool implementations
- `src/models/` - TypeScript interfaces for data models

### Python Data Pipeline (`/scripts`)

Core modules:
- `scripts/core/` - Config, database client, batch saver
- `scripts/crawler/` - `pravo.gov.ru` API client
- `scripts/parser/` - PDF/HTML parsing (`html_parser.py`, `html_scraper.py`)
- `scripts/indexer/` - Embeddings generation, Qdrant/PostgreSQL indexing
- `scripts/consolidation/` - Code consolidation engine for tracking article versions
- `scripts/sync/` - Sync scripts (initial sync, content sync, amendment fetching)
- `scripts/import/` - Base legal code import from official sources
- `scripts/country_modules/` - Per-jurisdiction source adapters (`base/` ABCs, `registry.py`, and `russia/`)
- `scripts/utils/` - Retry logic, progress tracking

### Country Modules & Source Adapters (`scripts/country_modules/`)

Jurisdiction-specific ingestion lives under `scripts/country_modules/<country>/` (currently `russia/`). Shared Python base abstractions live in `scripts/country_modules/base/`:
- `scraper.py` — `RawDocument` dataclass (`doc_id`, `url`, `content`, `content_type`, `metadata`) and `BaseScraper(ABC)` (`country_id`, `country_name`, `country_code`, `fetch_manifest`, `fetch_document`, `fetch_updates`, `verify_document`)
- `parser.py` — `BaseParser(ABC)` (`country_id`, `parse_document`, `extract_content`, `parse_legal_references`)
- `sync.py` — `DocumentManifest` dataclass (`country_id`, `documents`, `last_updated`, `metadata`) and `DocumentSync(ABC)` (`publish_manifest`, `get_manifest`, `publish_document`, `get_document`, `subscribe_to_updates`, `get_country_list`, `get_country_config`)
- `scripts/country_modules/registry.py` — `CountryModule` dataclass, `COUNTRIES` map, and `get_country_module()` / `get_country_module_by_code()` lookup helpers

Each country module implements its own legal model while sharing the verification boundary (see [docs/GLOSSARY.md](docs/GLOSSARY.md) and [docs/VISION.md](docs/VISION.md)).

### Consolidation Engine

The consolidation system (`scripts/consolidation/`) is designed to track historical versions of legal articles:
- Fetches amendments from `pravo.gov.ru`
- Parses amendment documents (additions, repeals, modifications)
- Applies amendments to create dated article versions
- Maintains audit trail in `amendment_applications` table
- Supports querying article versions at specific dates

**Status**: `amendment_applications` is currently empty — the consolidation engine has not yet been run on real data, so article version history has not been generated. `code_article_versions` was populated by the base code import, not by the consolidation engine (see [docs/SCOPE.md](docs/SCOPE.md) for exact row counts and [docs/ROADMAP.md](docs/ROADMAP.md) Stage 4).

### Database Schema

**PostgreSQL** (`docker/postgres/init.sql` + `docker/postgres/migrations/`):
- `countries` - Multi-country support (currently Russia)
- `documents` - Main legal documents metadata
- `document_content` - Extracted API annotation/heading text (not full PDF bodies; see [docs/SCOPE.md](docs/SCOPE.md))
- `code_article_versions` - Consolidated code article texts (currently one imported version per article)
- `amendment_applications` - Consolidation audit log (currently empty, see above)
- `consolidated_codes` - Metadata and founding-act references for registered consolidated legal codes (see migrations `003_consolidated_codes_official_acts.sql` and `004_consolidated_codes_referents.sql`)
- `official_interpretations` - Ministry/agency letters and guidance
- `court_decisions`, `courts`, `court_decision_article_references` - Supreme/Constitutional Court decisions
- `regional_codes`, `regional_code_articles`, `regional_documents` - Regional legislation (currently empty)
- `document_types`, `signatory_authorities`, `publication_blocks`, `categories` - Reference tables

Note: there is no `document_chunks` table — text chunks for embeddings live only in Qdrant.

**Qdrant**: Optional vector store for 768-dimensional embeddings (`deepvk/USER2-base`); not queried by `query-laws` in Phase 1.

**Redis**: Removed 2026-09-14; add back when a cache is actually implemented.

## Key Dependencies

### TypeScript
- `@modelcontextprotocol/sdk` - MCP protocol implementation
- `pg` - PostgreSQL client
- `@qdrant/js-client-rest` - Vector DB client
- `zod` - Schema validation

### Python
- `pandas` - Data processing
- `sqlalchemy` - Database ORM
- `beautifulsoup4` - HTML parsing
- `pdfplumber` - PDF text extraction
- `sentence-transformers` - Embeddings (`deepvk/USER2-base` model)
- `torch` - PyTorch with CUDA support for GPU acceleration
- `qdrant-client` - Vector DB client

## Configuration

Environment variables (see `.env.example` and `docker/.env.example`):
- Database connection settings (PostgreSQL port `5433`, Qdrant port `6333`)
- Embeddings model path
- Batch sizes and retry policies
- GPU/CUDA settings for embeddings

## Code Style

- **TypeScript**: Strict mode enabled; tested with Vitest (`src/test/`)
- **Python**: Black formatter (line-length 100), Ruff linter; tested with pytest (`scripts/test/`)
- **CI Gates** (`.github/workflows/ci.yml`): `scripts/tools/ci/` (`check_tsc.py`, `check_vitest.py`, `check_ruff.py`, `check_pytest.py`)
- **Local Doc Check** (manual): `scripts/tools/check_glossary.py`
- **Commits**: Conventional Commits format (see [CONTRIBUTING.md](CONTRIBUTING.md))

## AI-Assisted Development

This project is designed for **AI-First Development** - we maximize use of AI assistants while maintaining cognitive enhancement principles.

> **Core Philosophy**: Law7 is built around AI-human cognitive partnership - using AI to enhance, not replace, our thinking and development capabilities.

### Critical Workflow Rules

**Before making any changes:**
```bash
git status                    # What's changed?
git log --oneline -20         # What's the context?
```

**Before database changes:**
```bash
docker exec law7-postgres psql -U law7 -d law7 -c "\d table_name"
```

**For Python dependencies:**
```bash
# Always use uv, never pip directly
uv add package-name
```

### Five Core Principles

1. **Conscious Delegation** - Delegate to AI only after understanding the codebase context
2. **Cognitive Partnership** - Use AI as thinking enhancer, not replacement
3. **Active Thinking** - First self, then AI - form your own understanding first
4. **Metacognitive Monitoring** - After AI assistance, reflect on what you learned
5. **Transparent Collaboration** - Request AI to explain reasoning, not just provide code

**See [docs/AI_WORKFLOW.md](docs/AI_WORKFLOW.md) for complete AI-assisted development guidelines.**

## Development Notes

1. **GPU Acceleration**: The optional embeddings pipeline uses CUDA (tested on RTX 3060) and falls back to CPU if unavailable.
2. **Port Conflicts**: Services use non-default ports (PostgreSQL `5433`, Qdrant `6333`) to avoid conflicts with standard local services.
3. **Search**: `query-laws` performs keyword search over `document_content.full_text` using PostgreSQL Russian full-text search (`to_tsvector` / `plainto_tsquery`); semantic/hybrid search over Qdrant is not implemented in Phase 1 (see [docs/SCOPE.md](docs/SCOPE.md)).
4. **Official Sources**: Russian legal data comes from official government portals (`publication.pravo.gov.ru`, `kremlin.ru`, `government.ru`); base code imports use the `CODE_METADATA` fallback order `kremlin → pravo → government`.
5. **Historical Tracking**: The consolidation engine is designed to maintain per-article version history, but it has not yet been run on real data — `amendment_applications` is empty and every article has a single version (see [docs/SCOPE.md](docs/SCOPE.md)).

## Two-Phase Development

**Phase 1 (Current)**: Russia-only implementation with centralized architecture.
- See [docs/SCOPE.md](docs/SCOPE.md) for measured corpus counts, snapshot date, and verification status
- MCP server for chat-based AI assistants (Claude, ChatGPT, Grok)

**Phase 2 (Planned)**: Global multi-country support with decentralized architecture.
- See [docs/VISION.md](docs/VISION.md) and [docs/ROADMAP.md](docs/ROADMAP.md) for detailed future plans
- Country adapter pattern for adding new jurisdictions
- Transport-neutral distributed verification and mirrors

## Registered Consolidated Codes (Phase 1 - Russia)

Identifiers in `consolidated_codes` (4 parts of the Civil Code and 2 parts of the Tax Code are separate founding acts; see `scripts/import/import_base_code.py` and [docs/DATA_PIPELINE.md](docs/DATA_PIPELINE.md) for per-code source fallback support across `kremlin.ru`, `pravo.gov.ru`, and `government.ru`, and [docs/SCOPE.md](docs/SCOPE.md) for measured import counts and `KAS_RF` status):

| Code ID | Name (Russian) | Name (English) |
|---------|----------------|----------------|
| `KONST_RF` | Конституция Российской Федерации | Constitution |
| `GK_RF` | Гражданский кодекс (часть первая) | Civil Code Part 1 |
| `GK_RF_2` | Гражданский кодекс (часть вторая) | Civil Code Part 2 |
| `GK_RF_3` | Гражданский кодекс (часть третья) | Civil Code Part 3 |
| `GK_RF_4` | Гражданский кодекс (часть четвертая) | Civil Code Part 4 |
| `UK_RF` | Уголовный кодекс | Criminal Code |
| `TK_RF` | Трудовой кодекс | Labor Code |
| `NK_RF` | Налоговый кодекс (часть первая) | Tax Code Part 1 |
| `NK_RF_2` | Налоговый кодекс (часть вторая) | Tax Code Part 2 |
| `KoAP_RF` | Кодекс об административных правонарушениях | Administrative Code |
| `SK_RF` | Семейный кодекс | Family Code |
| `ZhK_RF` | Жилищный кодекс | Housing Code |
| `ZK_RF` | Земельный кодекс | Land Code |
| `APK_RF` | Арбитражный процессуальный кодекс | Arbitration Procedure Code |
| `GPK_RF` | Гражданский процессуальный кодекс | Civil Procedure Code |
| `UPK_RF` | Уголовно-процессуальный кодекс | Criminal Procedure Code |
| `BK_RF` | Бюджетный кодекс | Budget Code |
| `GRK_RF` | Градостроительный кодекс | Urban Planning Code |
| `UIK_RF` | Уголовно-исполнительный кодекс | Criminal Executive Code |
| `VZK_RF` | Воздушный кодекс | Air Code |
| `VDK_RF` | Водный кодекс | Water Code |
| `LK_RF` | Лесной кодекс | Forest Code |
| `KAS_RF` | Кодекс административного судопроизводства | Administrative Procedure Code |

Note: `short_name` is a display label, not a unique key (`ВК РФ` is shared by `VZK_RF` and `VDK_RF`); always look up codes by `code` / `code_id`.

## When to Update CLAUDE.md

Update this file when:
- Adding new MCP tools or changing existing tool interfaces
- Significant architecture changes (new services, data flow changes)
- New code sources or countries added to the pipeline
- Breaking changes to APIs or data pipeline
- New consolidated legal codes imported
- Installation or setup procedures change
