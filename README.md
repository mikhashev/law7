![Law7 Logo](logo/law7_minimal_3.png)

# Law7 MCP - Verifiable Legal Documents For AI Assistants

[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.1.0-orange)](package.json)

> **Current state, roadmap, and vocabulary.** What this repository actually contains today, measured against the live database, is in [docs/SCOPE.md](docs/SCOPE.md); what comes next (and what is out of scope) is in [docs/ROADMAP.md](docs/ROADMAP.md); the words the project uses in a specific sense are in [docs/GLOSSARY.md](docs/GLOSSARY.md). Want to contribute? Start with [CONTRIBUTING.md](CONTRIBUTING.md) and open [Issues](https://github.com/mikhashev/law7/issues) (`good first issue` / `help wanted`). All coverage counts live in [docs/SCOPE.md](docs/SCOPE.md).

## Without Law7

AI assistants rely on outdated training data for laws:

- LLMs use training data from years ago
- Hallucinated legal articles that don't exist
- Generic answers without specific legal citations
- Unable to inspect official source records or verify what is missing

## With Law7

Law7 MCP serves legal documents and consolidated code articles sourced from official Russian government portals directly into your AI conversation, and refuses explicitly when historical versions or codes are not present in the local database.

Ask questions like:

```
What are the notice periods for terminating an employment contract in Russia (Labor Code Article 80)?
```

```
Search official Russian legal acts mentioning "трудовой договор".
```

> **Snapshot notice:** The public database backup is frozen at **2026-02-06** and `amendment_applications` is currently empty (point-in-time historical reconstruction is planned for Stage 4 — see [docs/SCOPE.md](docs/SCOPE.md) and [docs/ROADMAP.md](docs/ROADMAP.md)). Queries with `as_of_date` refuse honestly (`history_available: false`) rather than misrepresenting imported text as a past wording.

## Legal Disclaimer

**IMPORTANT**: This project provides text information from open sources only. See [DISCLAIMER.md](docs/DISCLAIMER.md) for full details.

- NOT for official use in court or government bodies
- NO guarantee of accuracy, completeness, or timeliness
- Always consult qualified lawyers for legal matters
- AGPL-3.0 licensed - modifications must be shared

## Installation

> **Prerequisites:** Node.js **22.12+** (CI runs Node 24), Python **3.11.5+** with [uv](https://docs.astral.sh/uv/), and Docker with Compose v2 (`docker compose`). First set up PostgreSQL and restore the public backup (see [Quick Start (Development)](#quick-start-development) and [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md)).

### Claude Desktop / Claude Code

<details>
<summary><b>Quick Start (Recommended)</b></summary>

```bash
# 1. Configure database credentials (must match docker/.env)
cp .env.example .env

# 2. Install dependencies and build the MCP server
npm ci && npm run build

# 3. Register with Claude Code CLI
claude mcp add law7 -- node /path/to/law7/dist/index.js
```

</details>

<details>
<summary><b>Detailed Instructions</b></summary>

**Step 1: Configure `.env`, Install, and Build**

```bash
cp .env.example .env   # set DB_PASSWORD to match docker/.env
npm ci
npm run build
npm start
```

**Step 2: Add to Claude Desktop**

Option A - Via config file (`C:\Users\<user>\AppData\Roaming\Claude\claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "law7": {
      "command": "node",
      "args": ["/path/to/folder/law7/dist/index.js"],
      "env": {}
    }
  }
}
```

**Important**: `mcpServers` is an **object**, not an array. Each server is a key with `command` and `args` properties.

**Step 3: Test with Claude Desktop**

Once added, the law7 MCP server appears in your chat with tools including:
- `list-countries` - List supported jurisdictions
- `get-statistics` - Get live database statistics and snapshot date
- `query-laws` - Keyword search over legal documents
- `get-law` - Retrieve a specific document by `eo_number`
- `get-article-version` - Inspect stored consolidated code articles

**Example query**:
```
Can you search for documents about "трудовой договор" in Russia and show me the results?
```

</details>

## Important Tips

### Add a Rule

To automatically invoke Law7 for legal questions, add a rule to your CLAUDE.md file:

```txt
Always use Law7 MCP when I need legal information, document lookup, or legal analysis without me having to explicitly ask.
```

### Specify Country

Currently only Russia is supported, but you can specify for clarity:

```
What are the labor laws in Russia regarding overtime?
```

### Historical Versions (`as_of_date`)

Point-in-time historical reconstruction is not yet populated in the public backup (`amendment_applications` is empty; see [docs/SCOPE.md](docs/SCOPE.md)). Passing `as_of_date` to `get-article-version` returns an explicit refusal (`history_available: false`) instead of presenting imported text as a past wording; omit `as_of_date` to inspect the stored imported text.

## Available Tools

See [docs/SCOPE.md](docs/SCOPE.md) for the measured tool count and per-tool data availability.

| Tool | Description |
|------|-------------|
| `query-laws` | Keyword search over legal documents (`document_content.full_text` via PostgreSQL Russian full-text search: `to_tsvector` / `plainto_tsquery`; semantic/hybrid search is not implemented in Phase 1) |
| `get-law` | Retrieve specific document by `eo_number` |
| `list-countries` | List supported countries (currently Russia) |
| `get-statistics` | Get live database statistics, snapshot date, and content coverage |
| `get-code-structure` | Get structure and article list of consolidated legal codes |
| `get-article-version` | Retrieve stored imported article text (or refuse explicitly for `as_of_date` when history is unavailable) |
| `trace-amendment-history` | Report amendment history status (`history_available: false` until consolidation runs) |
| `search-regional-law` | Search regional Russian legislation (tables currently empty — returns honest empty result) |
| `get-regional-koap-article` | Retrieve a regional KoAP article (tables currently empty — returns honest empty result) |
| `search-court-decisions` | Search Supreme Court and Constitutional Court decisions |
| `get-supreme-court-resolution` | Retrieve a specific Supreme Court plenary resolution |
| `search-interpretations` | Search official ministry interpretations (letters, guidance) |
| `fetch-and-ingest` | Fetch legal documents from external sources (`kremlin.ru`) and ingest into the database |

## Architecture

This project uses two separate components sharing a local database:

- **Data Pipeline (Python)**: Crawls, parses, and loads legal documents into PostgreSQL (and optional Qdrant vectors)
- **MCP Server (TypeScript)**: Queries PostgreSQL and serves results to AI assistants over MCP

```
Python Pipeline → PostgreSQL (+ Qdrant) → TypeScript MCP Server → AI
```

### Components

| Component | Language | Location |
|-----------|----------|----------|
| Data Pipeline | Python | `/scripts` |
| MCP Server | TypeScript | `/src` |
| Docker | Compose | `/docker` |

## Phase 1: Proof of Concept (Russia, Centralized)

**Status**: Operational (see [docs/SCOPE.md](docs/SCOPE.md) for exact measured counts of documents, extracted annotations, code articles, court decisions, interpretations, and tests)

- **Database Backup**: [Download (218 MB)](https://drive.google.com/file/d/1DPLpFpuwUZbLZEGo2TxnCAcLRdb2V1aD/view?usp=sharing) — `law7_backup_20260211_014519.tar.gz`, `SHA256: 70a1d8fc6b27b67ad7f12f03f017d02b5f68a0c895447159039800965895f8b2`
- **Official Sources**:
  - [publication.pravo.gov.ru](http://publication.pravo.gov.ru/) — Official Russian legal publication portal (primary metadata & PDFs)
  - [kremlin.ru](http://kremlin.ru/) — Constitution and federal codes
  - [government.ru](http://government.ru/) — Government resolutions and federal codes
- **Registered Consolidated Codes** (all imported except `KAS_RF`, which is tracked in [issue #81](https://github.com/mikhashev/law7/issues/81)):
  - Constitution (`KONST_RF`), Civil Code (`GK_RF`, `GK_RF_2`–`4`), Criminal Code (`UK_RF`), Labor Code (`TK_RF`), Tax Code (`NK_RF`, `NK_RF_2`), Family/Housing/Land codes (`SK_RF`, `ZhK_RF`, `ZK_RF`), Administrative Code (`KoAP_RF`), Procedure Codes (`GPK_RF`, `APK_RF`, `UPK_RF`), Budget/Urban Planning/Criminal Executive (`BK_RF`, `GRK_RF`, `UIK_RF`), Air/Water/Forest (`VZK_RF`, `VDK_RF`, `LK_RF`), and Administrative Procedure Code (`KAS_RF`, pending).

See [docs/DATA_PIPELINE.md](docs/DATA_PIPELINE.md) for pipeline commands and [docs/ROADMAP.md](docs/ROADMAP.md) for active Phase 1 stages (Stage 3 provenance → Stage 4 consolidation).

## Phase 2: Future Vision (Global)

**Status**: Planned — see [docs/VISION.md](docs/VISION.md) and [docs/ROADMAP.md](docs/ROADMAP.md)

- Multi-country support via per-jurisdiction source adapters
- Transport-neutral distributed verification and third-party mirrors (signed manifests + official source hashes)
- Delta updates and change tracking

## Quick Start (Development)

> **Note**: Default ports are PostgreSQL **5433** and Qdrant **6333** (non-default ports avoid local conflicts).

### Option A: Restore from Backup (Recommended - ~5 minutes)

Skip the data sync and restore the pre-built database:

```bash
# 1. Download backup (218 MB) and place .tar.gz in docker/backups/
#    https://drive.google.com/file/d/1DPLpFpuwUZbLZEGo2TxnCAcLRdb2V1aD/view?usp=sharing

# 2. Configure credentials (keep root .env and docker/.env passwords in sync)
cp .env.example .env
cp docker/.env.example docker/.env

# 3. Start Docker services and restore backup
cd docker
docker compose up -d
./restore.sh law7_backup_20260211_014519
cd ..

# 4. Apply post-restore SQL migrations (003-004 schema alignment, 005-012 audited article fixes)
#    See docs/BACKUP_RESTORE.md for exact psql commands and unmigrated vs. migrated notes

# 5. Build and start MCP server
npm ci && npm run build && npm start
```

### Option B: Fresh Installation (from official sources)

#### 1. Configure Environment & Start Docker Services

```bash
cp .env.example .env
cp docker/.env.example docker/.env
cd docker && docker compose up -d && cd ..
```

#### 2. Run Base Code Import or Data Sync (Python)

```bash
uv sync
uv run python scripts/import/import_base_code.py --all
# See docs/DATA_PIPELINE.md for metadata sync and known --start-date limitations
```

#### 3. Build and Start MCP Server (TypeScript)

```bash
npm ci
npm run build
npm start
```

#### 4. Test with MCP Inspector

```bash
npx @modelcontextprotocol/inspector node dist/index.js
```

## Dependencies

### TypeScript (MCP Server)
- `@modelcontextprotocol/sdk` - MCP protocol
- `pg` - PostgreSQL client
- `@qdrant/js-client-rest` - Qdrant vector DB client

### Python (Data Pipeline)
- `pandas` - Data processing
- `sqlalchemy` - Database ORM
- `beautifulsoup4` - HTML parsing
- `pdfplumber` - PDF text extraction
- `sentence-transformers` - Embeddings (multilingual models)
- `qdrant-client` - Vector DB client
- `torch` - PyTorch with CUDA support (for GPU acceleration)

**Hardware Requirements for GPU Acceleration**:
- NVIDIA GPU with CUDA support (tested on RTX 3060 12GB)
- CUDA 12.x compatible drivers

## More Documentation

- [SCOPE.md](docs/SCOPE.md) - Measured current state vs. design goals
- [ROADMAP.md](docs/ROADMAP.md) - Planned stages and what is currently out of scope
- [GLOSSARY.md](docs/GLOSSARY.md) - Project vocabulary and authoritative definitions
- [VISION.md](docs/VISION.md) - Future global architecture (`Phase 2`)
- [DATA_PIPELINE.md](docs/DATA_PIPELINE.md) - Current data pipeline guide
- [BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) - Database backup and restore guide
- [DISCLAIMER.md](docs/DISCLAIMER.md) - Legal disclaimer
- [CONTRIBUTING.md](CONTRIBUTING.md) - Development and contribution guidelines

## License

AGPL-3.0 with an additional permission under section 7 - see [LICENSE](LICENSE) for the full license text and [LICENSE-EXCEPTION.md](LICENSE-EXCEPTION.md) for the additional permission (linking exception).

This means:
- Source code is freely available
- Any modifications must be shared under the same license
- If you run a modified version on a server and provide services to users, you must make the source code available to those users
