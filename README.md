![Law7 Logo](logo/law7_minimal_3.png)

# Law7: verifiable legal texts for AI assistants

[![CI](https://github.com/mikhashev/law7/actions/workflows/ci.yml/badge.svg)](https://github.com/mikhashev/law7/actions/workflows/ci.yml)
[![License: AGPL-3.0-or-later](https://img.shields.io/badge/License-AGPL--3.0--or--later-blue.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.1.0-orange)](package.json)

Law7 serves legal texts to AI assistants over the [Model Context Protocol](https://modelcontextprotocol.io/)
(MCP). The goal is that every answer can be checked against the official publication it came
from. It is built country by country: each jurisdiction plugs in a *source adapter* for its own
official outlets, and the verification protocol is shared.

**Status:** Russia is the first jurisdiction, a `Phase 1` proof of concept. The public data is a
frozen snapshot (data up to 2026-02-06), and the chain of trust below is only partly built. What
is true today, measured, is in [docs/SCOPE.md](docs/SCOPE.md).

## Why

AI assistants answer legal questions from whatever wording of the law was in their training
data. That wording may be years out of date, may never have existed, or may be the wrong version
for the date that matters. The answer looks just as confident either way, and the user has no way
to check it against the official text.

Law7 takes a different approach:

- Texts come from official publications, not from third-party copies.
- Each answer should carry the evidence needed to verify it: which official artifact, retrieved
  when, extracted by which tool and version.
- When data is missing (a code not imported, a date with no history), the tools say so
  explicitly instead of returning plausible-looking text.

## Chain of trust

The core of the project is a provenance chain from the official artifact to the article text an
assistant receives, which anyone can re-check without trusting us. Most of it is not built yet:
Stage 3 of the [roadmap](docs/ROADMAP.md) is the current focus.

```mermaid
flowchart LR
    A["Official artifact<br/>(e.g. a PDF on the official portal)"]
    B["sha256 + retrieval date<br/>of the artifact bytes"]
    C["Extracted text<br/>+ extractor_id@version"]
    D["Article version<br/>(text in force on a date)"]
    E["Independent verify.py<br/>against a signed manifest"]
    A --> B --> C --> D --> E

    classDef today fill:#d4edda,stroke:#2e7d32,color:#000
    classDef partial fill:#fff3cd,stroke:#b8860b,color:#000
    classDef planned fill:#f2f2f2,stroke:#888,stroke-dasharray:5 5,color:#555
    class A today
    class C,D partial
    class B,E planned
```

Green: exists today. Yellow: partly exists. Grey, dashed: planned.

| Step | Today | Planned |
|---|---|---|
| Official artifact | **Exists at the source.** Each document record carries its official identifier (`eo_number`), from which the publication URL can be rebuilt; each consolidated code is linked to its founding act. Nothing from the artifact itself is stored. | — |
| `sha256` + retrieval date | **Not built.** No hash of the source artifact and no retrieval date are stored. The empty schema for them exists (migration `013_source_provenance.sql`). | Stage 3.3: a sample backfill fills `source_sha256`, `retrieved_at` and the signature status per document. |
| Extracted text + `extractor_id@version` | **Partial.** Text is stored with an MD5 `text_hash` of our own copy, which detects changes but proves nothing about the source. The extractor and its version are not recorded. | Stage 3.1 makes extraction deterministic; the manifest (Stage 3.4) records the extractor and its version for each text. |
| Article version | **Partial.** Each consolidated code article holds a single imported version. There is no dated history. | Stage 4: dated versions built from the amending acts. |
| Independent `verify.py` | **Not built.** There is no manifest and no verifier. | Stage 3.4–3.5: a signed manifest and a standalone `verify.py` that anyone can run against the official source. |

The difference between a *source hash* and a *text hash*, and the *anchor horizon* that limits
how far back each country can be verified, are defined in [docs/GLOSSARY.md](docs/GLOSSARY.md).

## Jurisdictions

| Jurisdiction | Status | Official sources |
|---|---|---|
| Russia | `Phase 1` proof of concept (frozen snapshot, see [SCOPE](docs/SCOPE.md)) | [publication.pravo.gov.ru](http://publication.pravo.gov.ru/), [kremlin.ru](http://kremlin.ru/), [government.ru](http://government.ru/) |
| Other countries | Open for proposals | [Propose a country](https://github.com/mikhashev/law7/issues/new?template=country_proposal.md) |

A country proposal is research about a jurisdiction's official sources: license, API, signatures
and anchor horizon. It is an issue, not code. Pull requests that add a country's code open once
Stage 3 provenance, the adapter kit and a maintainer-run pilot adapter are in place; progress is
tracked in the [country adapters epic](https://github.com/mikhashev/law7/issues/120). The
long-term design is in [docs/VISION.md](docs/VISION.md).

## What works today

Measured status, per tool and per dataset, is in [docs/SCOPE.md](docs/SCOPE.md). In short:

- **Works:** keyword search; the stored current text of the consolidated Russian codes (see the
  [code list](docs/DATA_PIPELINE.md); `KAS_RF` is not imported yet, [issue #81](https://github.com/mikhashev/law7/issues/81));
  court decisions and ministry interpretations.
- **Refuses explicitly:** an article as of a date (`history_available: false`) and a code that is
  not imported (`code_available: false`).
- **Not available yet:** semantic search, article history, source hashes and a manifest, regional
  law data. No sync has run since the snapshot.

| Tool | Description |
|------|-------------|
| `query-laws` | Keyword search over the stored text of legal documents: Russian full-text search over `document_content.full_text` with `plainto_tsquery` (all words), falling back to an OR of the words through `to_tsquery` when that returns no rows. For most documents that text is the annotation and heading layer, not the body of the act. Semantic and hybrid search are not implemented. |
| `get-law` | Retrieve a specific document by `eo_number` |
| `list-countries` | List supported countries (currently Russia) |
| `get-statistics` | Get live database statistics, snapshot date, and content coverage |
| `get-code-structure` | Get the structure and article list of a consolidated code |
| `get-article-version` | Retrieve the stored imported article text (or refuse explicitly for `as_of_date` when history is unavailable) |
| `trace-amendment-history` | Report amendment history status (`history_available: false` until consolidation runs) |
| `search-regional-law` | Search regional Russian legislation (tables currently empty, returns an honest empty result) |
| `get-regional-koap-article` | Retrieve a regional KoAP article (tables currently empty, returns an explicit empty-data refusal) |
| `search-court-decisions` | Search Supreme Court and Constitutional Court decisions |
| `get-supreme-court-resolution` | Retrieve a specific Supreme Court plenary resolution |
| `search-interpretations` | Search official ministry interpretations (letters, guidance) |
| `fetch-and-ingest` | Search `kremlin.ru` for legal documents and show what it finds. It stores none of them: it stores a document only under its publication.pravo.gov.ru eoNumber and obtains none from `kremlin.ru`, so each is shown as `[SKIPPED] no eoNumber` with the reason |

## Quick start

You need Node.js 22.12+, Docker with Compose v2, and an MCP client (the last line uses the
Claude Code CLI). Python is needed only to build the data yourself (see
[docs/SETUP.md](docs/SETUP.md)). The public snapshot is the archive
`law7_backup_20261220_124603.tar.gz`, 233,747,042 bytes, SHA256
`8624cca3cb4c64038894b78a7c32951561201d1585c0498499eea85080bbe5bd`, also on
[Google Drive](https://drive.google.com/file/d/1ZeV_6_L2f4NbQwovVmmSO247kka6OB_v/view?usp=sharing)
([docs/SETUP.md](docs/SETUP.md#1-get-the-data)).

```bash
git clone https://github.com/mikhashev/law7 && cd law7
mkdir -p docker/backups && curl -fL -o docker/backups/law7_backup_20261220_124603.tar.gz \
  "https://drive.usercontent.google.com/download?id=1ZeV_6_L2f4NbQwovVmmSO247kka6OB_v&export=download&confirm=t"
(cd docker/backups && echo "8624cca3cb4c64038894b78a7c32951561201d1585c0498499eea85080bbe5bd  law7_backup_20261220_124603.tar.gz" | sha256sum -c -)
cp .env.example .env && cp docker/.env.example docker/.env
# set the same DB_PASSWORD in .env and docker/.env before starting the database
cd docker && docker compose up -d --wait && ./restore.sh law7_backup_20261220_124603 && cd ..
# the one post-restore migration this archive needs (several minutes; no client connected)
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/016_schema_generalisation.sql
docker exec law7-postgres psql -U law7 -d law7 -c "VACUUM (PARALLEL 0, ANALYZE) documents;"
npm ci && npm run build
# Linux/macOS; on Windows pass the full path, e.g. C:/path/to/law7/dist/index.js
claude mcp add law7 -- node "$(pwd)/dist/index.js"
```

The checksum command for macOS, the migrations the withdrawn 2026-02-11 archive needs, Claude
Desktop configuration, building the data from official sources, and usage tips are in
[docs/SETUP.md](docs/SETUP.md).

## Architecture

Two components share a local database:

- **Data pipeline (Python, `scripts/`):** crawls, parses and loads legal documents into
  PostgreSQL (and optional Qdrant vectors, which no tool reads yet).
- **MCP server (TypeScript, `src/`):** queries PostgreSQL and serves results to AI assistants.

```
Python pipeline → PostgreSQL (+ Qdrant) → TypeScript MCP server → AI assistant
```

The Docker Compose setup is in `docker/`.

## Documentation

| Document | What it covers |
|---|---|
| [VISION](docs/VISION.md) | Why the project exists, and the global `Phase 2` design |
| [SCOPE](docs/SCOPE.md) | What is true today, measured; the only place for coverage counts |
| [ROADMAP](docs/ROADMAP.md) | Planned stages, and what is deliberately out of scope |
| [GLOSSARY](docs/GLOSSARY.md) | Project vocabulary, and who owns each definition |
| [SETUP](docs/SETUP.md) | Installation, data restore, connecting an assistant |
| [DATA_PIPELINE](docs/DATA_PIPELINE.md) | Pipeline commands: code import, sync, content parsing |
| [BACKUP_RESTORE](docs/BACKUP_RESTORE.md) | Creating, verifying and restoring database backups |
| [CONTRIBUTING](CONTRIBUTING.md) | How to propose, verify and submit a change |
| [CHANGELOG](CHANGELOG.md) | What changed between versions, and what you need to do after updating |

## Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md), then look at issues labelled
[`good first issue`](https://github.com/mikhashev/law7/labels/good%20first%20issue) or
[`help wanted`](https://github.com/mikhashev/law7/labels/help%20wanted). To propose a new
jurisdiction, use the [country proposal template](https://github.com/mikhashev/law7/issues/new?template=country_proposal.md).

## Legal disclaimer

Law7 provides text from open official sources for information only. It is **not legal advice**,
it is **not for official use** in courts or government bodies, and there is **no guarantee** of
accuracy, completeness or timeliness. Always check the official publication and consult a
qualified lawyer. See [docs/DISCLAIMER.md](docs/DISCLAIMER.md).

## License

AGPL-3.0-or-later with an additional permission under section 7. See [LICENSE](LICENSE) for the full
license text and [LICENSE-EXCEPTION.md](LICENSE-EXCEPTION.md) for the additional permission
(linking exception).

This means:

- Source code is freely available
- Any modifications must be shared under the same license
- If you run a modified version on a server and provide services to users, you must make the source code available to those users
