# Setup

How to install Law7 locally, load the data, and connect the MCP server to an AI assistant.

What the data contains, and how old it is, is in [SCOPE.md](SCOPE.md). The words used here
(*snapshot*, *source adapter*, `Phase 1`) are defined in [GLOSSARY.md](GLOSSARY.md).

- [Prerequisites](#prerequisites)
- [1. Get the data](#1-get-the-data)
- [2. Install](#2-install)
- [3. Connect an AI assistant](#3-connect-an-ai-assistant)
- [4. Usage tips](#4-usage-tips)
- [5. Dependencies](#5-dependencies)

## Prerequisites

- Node.js **22.12+** (CI runs Node 24)
- Python **3.11.5+** with [uv](https://docs.astral.sh/uv/)
- Docker with Compose v2 (`docker compose`)

> **Ports:** PostgreSQL is published on **5433** instead of its default 5432, to avoid conflicts
> with a local PostgreSQL. Qdrant uses its default port **6333**.

The MCP server reads from a local PostgreSQL database, so set up PostgreSQL and load data
(step 1 and step 2) before you connect an assistant (step 3).

## 1. Get the data

The public database backup is a frozen [snapshot](GLOSSARY.md) of the Russian corpus (`Phase 1`).
Its documents have publish dates up to 2026-02-06: no sync has run since. See [SCOPE.md](SCOPE.md)
for its contents.

| Property | Value |
|----------|-------|
| **File** | `law7_backup_20261220_145012.tar.gz` |
| **Size** | 238,992,896 bytes |
| **SHA256** | `d9e8b9f4771c58702baac2c91d5327161bbe98bc667e6db4d17d0457c3417cfa` |
| **Taken** | 2026-12-20 07:50 UTC by `docker/backup.sh` from the working database (the time in the file name is UTC+7) |
| **Download** | [Google Drive](https://drive.google.com/file/d/13EvWy8XcA1Ao183rxLaNY-Vx-1LMIFoS/view?usp=sharing) |

Or download it from the command line into `docker/backups/`, where `docker/restore.sh` looks for it:

```bash
mkdir -p docker/backups
curl -fL -o docker/backups/law7_backup_20261220_145012.tar.gz \
  "https://drive.usercontent.google.com/download?id=13EvWy8XcA1Ao183rxLaNY-Vx-1LMIFoS&export=download&confirm=t"
```

The SHA256 identifies the raw `.tar.gz` archive as distributed, **before** any local migration
is applied. Check it before restoring; each command prints `law7_backup_20261220_145012.tar.gz: OK`:

```bash
cd docker/backups
echo "d9e8b9f4771c58702baac2c91d5327161bbe98bc667e6db4d17d0457c3417cfa  law7_backup_20261220_145012.tar.gz" | sha256sum -c -        # Linux / Git Bash / WSL
echo "d9e8b9f4771c58702baac2c91d5327161bbe98bc667e6db4d17d0457c3417cfa  law7_backup_20261220_145012.tar.gz" | shasum -a 256 -c -   # macOS
cd ../..
```

`docker/check-backup.sh` checks a whole archive (see [BACKUP_RESTORE.md](BACKUP_RESTORE.md#verifying-backups)).
This archive passed it before publication, personal data guard included: it holds the hashes and
keys of the signature sample (issue [#104](https://github.com/mikhashev/law7/issues/104)), no
signature or PDF bytes, and signer fields only from the allowlist of [SCOPE.md](SCOPE.md) §1.4.
It already holds every post-restore migration its predecessors need, `016` included, so nothing is
applied after restoring it.

The archive `law7_backup_20261220_124603.tar.gz` (SHA256
`8624cca3cb4c64038894b78a7c32951561201d1585c0498499eea85080bbe5bd`), taken on 2026-12-20 at
05:46 UTC, is superseded by this one: it was taken before migration 016. If you have it, restore
it the same way and apply only `016`, then `VACUUM`
([BACKUP_RESTORE.md](BACKUP_RESTORE.md#the-superseded-2026-12-20-archive-124603)).

The earlier archive `law7_backup_20260211_014519.tar.gz` (SHA256
`70a1d8fc6b27b67ad7f12f03f017d02b5f68a0c895447159039800965895f8b2`) was withdrawn on 2026-12-18
and can no longer be downloaded: it also held a table of article numbers taken from a commercial
copy of the codes, which migration 015 removes (pull request
[#191](https://github.com/mikhashev/law7/pull/191)). If you have it, restore it the same way and
apply the migrations [BACKUP_RESTORE.md](BACKUP_RESTORE.md#post-restore-migrations) lists for it,
015 included.

Without the archive, build the database yourself from the official sources (Option B below).
The base-code import is still being repaired (issues
[#182](https://github.com/mikhashev/law7/issues/182) and
[#188](https://github.com/mikhashev/law7/issues/188)), so some codes may come out incomplete.

## 2. Install

### Option A: Restore from backup (recommended, about 5 minutes)

Skip the data sync and restore the pre-built database:

```bash
# 1. Download the backup .tar.gz into docker/backups/ and check its SHA256
#    (see "1. Get the data" above)

# 2. Configure credentials (keep root .env and docker/.env passwords in sync)
cp .env.example .env
cp docker/.env.example docker/.env

# 3. Start Docker services and restore the backup
cd docker
docker compose up -d --wait
./restore.sh law7_backup_20261220_145012
cd ..

# 4. No post-restore SQL migration and no VACUUM: the archive already holds 003-004 (schema
#    alignment), 005-012 (audited article fixes), 013-014 (provenance), 015 (numbers from a
#    commercial copy dropped) and 016 (schema generalisation).
#    The superseded 2026-12-20 archive law7_backup_20261220_124603 needs 016, then VACUUM.
#    The withdrawn 2026-02-11 archive needs 003_consolidated_codes_official_acts.sql,
#    004_consolidated_codes_referents.sql, 013_source_provenance.sql, 014_signature_check_reason.sql,
#    015_drop_commercial_article_numbers.sql and 016_schema_generalisation.sql, then VACUUM:
#    see docs/BACKUP_RESTORE.md, "Post-Restore Migrations".

# 5. Build and start the MCP server
npm ci && npm run build && npm start
```

Details on each migration: [BACKUP_RESTORE.md, *Post-Restore Migrations*](BACKUP_RESTORE.md#post-restore-migrations).

### Option B: Fresh installation (from official sources)

#### 1. Configure environment and start Docker services

```bash
cp .env.example .env
cp docker/.env.example docker/.env
cd docker && docker compose up -d && cd ..
```

#### 2. Run the base code import or the data sync (Python)

```bash
uv sync
uv run python scripts/import/import_base_code.py --all
# See docs/DATA_PIPELINE.md for metadata sync and known --start-date limitations
```

See [DATA_PIPELINE.md](DATA_PIPELINE.md) for every pipeline command.

#### 3. Build and start the MCP server (TypeScript)

```bash
npm ci
npm run build
npm start
```

#### 4. Test with MCP Inspector

```bash
npx @modelcontextprotocol/inspector node dist/index.js
```

## 3. Connect an AI assistant

### Claude Code

```bash
# 1. Configure database credentials (must match docker/.env)
cp .env.example .env

# 2. Install dependencies and build the MCP server
npm ci && npm run build

# 3. Register with Claude Code CLI
claude mcp add law7 -- node /path/to/law7/dist/index.js
```

### Claude Desktop

**Step 1: Configure `.env`, install, and build**

```bash
cp .env.example .env   # set DB_PASSWORD to match docker/.env
npm ci
npm run build
npm start              # optional: checks that the server starts (stop it with Ctrl+C)
```

**Step 2: Add the server to Claude Desktop**

Edit the config file:

- Windows: `C:\Users\<user>\AppData\Roaming\Claude\claude_desktop_config.json`
- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`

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

**Important:** `mcpServers` is an **object**, not an array. Each server is a key with `command`
and `args` properties.

**Step 3: Test with Claude Desktop**

Once added, the law7 MCP server appears in your chat with tools including:

- `list-countries`: list supported jurisdictions
- `get-statistics`: get live database statistics and the snapshot date
- `query-laws`: keyword search over legal documents
- `get-law`: retrieve a specific document by `eo_number`
- `get-article-version`: inspect stored consolidated code articles

The full tool list is in the [README](../README.md).

**Example query:**

```
Can you search for documents about "трудовой договор" in Russia and show me the results?
```

### HTTP transport (optional)

Use stdio, as above, whenever you can: the assistant starts the server itself and nothing listens
on the network. The HTTP transport is for a client that cannot start a local process. It serves the
same server over HTTP with Server-Sent Events: `GET /sse` opens a session, the client posts to
`/messages`, and `GET /health` reports status.

```bash
npm run build
npm run start:http     # listens on 127.0.0.1:3000
```

**Safe default.** With none of the variables below set, the server listens on `127.0.0.1` only,
answers 403 to any request whose `Host` header is not `localhost`, `127.0.0.1` or `[::1]`, and does
not offer `fetch-and-ingest`. The `Host` check stops DNS rebinding: a web page open in your browser
could otherwise make your browser send requests to the local server and call its tools.

The variables are read from the environment or from the root `.env`:

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `3000` | TCP port. |
| `HOST` | `127.0.0.1` | Bind address. `127.0.0.1`, `localhost` and `::1` stay on this machine. Any other value, such as `0.0.0.0`, also needs `ALLOWED_HOSTS` and `HTTP_AUTH_TOKEN`; without both the server refuses to start and exits with code 1. |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | Comma-separated host names a request's `Host` header may carry, without a port; IPv6 addresses in brackets. When set, it replaces the default list. Any name other than `localhost`, `127.0.0.1` or `[::1]` also needs `HTTP_AUTH_TOKEN`, whatever `HOST` is; without it the server refuses to start. |
| `HTTP_AUTH_TOKEN` | not set | When set, every request except `GET /health` needs `Authorization: Bearer <token>` and gets a bare 401 otherwise. It also works on a loopback address. Spaces around it are trimmed; a token with whitespace inside is refused at startup. Use a long random value, for example `openssl rand -hex 32`. |
| `HTTP_ENABLE_INGEST` | not set | `1` registers `fetch-and-ingest`, which runs the Python pipeline: it fetches kremlin.ru and writes nothing to the database, because it stores a document only under its publication.pravo.gov.ru eoNumber and obtains none from kremlin.ru. Any other value leaves the tool out. |

**Risk of exposing it.** A server reachable from other machines gives anyone who holds the token
every tool it offers. The server speaks plain HTTP, so the token and the answers cross the network
unencrypted: put a TLS-terminating reverse proxy in front of it, list the proxy's public host name
in `ALLOWED_HOSTS`, and keep `HOST` on a loopback address when the proxy runs on the same machine.
`HTTP_AUTH_TOKEN` is required in that setup too: the server refuses to start when `ALLOWED_HOSTS`
lists a public name and no token is set, even with `HOST=127.0.0.1`. Do not set
`HTTP_ENABLE_INGEST=1` on a server others can reach.

## 4. Usage tips

### Example questions

```
What are the notice periods for terminating an employment contract in Russia (Labor Code Article 80)?
```

```
Search official Russian legal acts mentioning "трудовой договор".
```

### Add a rule

To make your assistant use Law7 for legal questions automatically, add a rule to your `CLAUDE.md`
file:

```txt
Always use Law7 MCP when I need legal information, document lookup, or legal analysis without me having to explicitly ask.
```

### Specify the country

Only Russia is supported today, but you can name it for clarity:

```
What are the labor laws in Russia regarding overtime?
```

### Historical versions (`as_of_date`)

Point-in-time historical reconstruction is not yet populated in the public backup
(`amendment_applications` is empty; see [SCOPE.md](SCOPE.md)). Passing `as_of_date` to
`get-article-version` returns an explicit refusal (`history_available: false`) instead of
presenting imported text as a past wording; omit `as_of_date` to inspect the stored imported text.

## 5. Dependencies

The main dependencies are listed below; the complete lists are in `package.json` and `pyproject.toml`.

### TypeScript (MCP server)

- `@modelcontextprotocol/sdk`: MCP protocol
- `pg`: PostgreSQL client
- `@qdrant/js-client-rest`: Qdrant vector DB client
- `zod`: input schema validation
- `dotenv`: loads `.env`

### Python (data pipeline)

- `pandas`: data processing
- `sqlalchemy`: database ORM
- `psycopg2-binary`: PostgreSQL driver
- `requests`: HTTP client for the official portals
- `beautifulsoup4`: HTML parsing
- `pdfplumber`: PDF text extraction
- `sentence-transformers`: embeddings (multilingual models)
- `qdrant-client`: vector DB client
- `torch`: PyTorch with CUDA support (for GPU acceleration)

Embeddings are optional in `Phase 1`: no MCP tool reads Qdrant, and `query-laws` is keyword-only
(see [SCOPE.md](SCOPE.md)). You need a GPU only to generate embeddings with the pipeline.

**Hardware for GPU acceleration:**

- NVIDIA GPU with CUDA support (tested on RTX 3060 12GB)
- CUDA 12.x compatible drivers
