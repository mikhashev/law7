# Law7 — Scope: what we claim today vs. where we are going

**Snapshot date:** database backup `law7_backup_20260211_014519.tar.gz` (SHA256 `70a1d8fc6b27b67ad7f12f03f017d02b5f68a0c895447159039800965895f8b2`), data up to 2026-02-06.
**Measured:** 2026-09-14 (database corpus counts and live MCP tool run against the restored backup); cells re-measured offline carry their own date.
**Rule:** the numbers in the left column are updated by re-running the measurements, never by editing this text. If a number here disagrees with `get-statistics` on a live instance, the tool is right and this file is stale.

This file exists because the project's other documents were written at the scale of the goal (a global, decentralized, verifiable statute base) while the code exists at the scale of a proof of concept. Readers — including anyone who restores the public backup — need to know which is which.

---

## 1. Two columns

| Area | **What we claim today** (measured 2026-09-14) | **Where we are going** (design goal, not yet true) |
|---|---|---|
| Jurisdictions | Russia only. One source adapter (`scripts/country_modules/russia/`). | International: one verification protocol, one adapter per country. Russia is the first adapter, not the product. |
| Documents | 1,136,605 metadata records from publication.pravo.gov.ru, publish dates 2019-06-13 → 2026-02-06. 47,871 (4.2%) have a `document_content` row — but that text is short: median 447 characters, 94% under 1,000, maximum 5,565. It is the annotation/heading layer, **not** the body of the act. This was never otherwise: the parser was written knowing the official PDFs are raster scans (`use_ocr=False` by default) — the body was never extracted, while the documentation claimed full text. Only ~8–9% of the PDFs carry a text layer. The only real legal text in the database is the 6,232 code articles (median 914 characters, up to 128 k). | Body text for every act that consolidation needs, extracted or OCR'd from the official artifact and hash-linked to it; daily sync that actually runs. |
| Data freshness | Frozen at 2026-02-06. No sync has run since. `get-statistics` reports the snapshot date (max `documents.publish_date`) and `corpus_last_write_at` (max `documents.updated_at`) — the latter named for what it is, the newest row write, not a sync: a restore rewrites it and a sync that changed nothing leaves it untouched. There is no sync log, so the tool says `sync_log: none` rather than let the field stand in for one. | `get-statistics` reports snapshot date, newest publish date and a real sync log — run, outcome and counts per run; a client can always tell how old the data is and whether the pipeline is alive. |
| Consolidated codes | 22 codes, 6,232 article texts (`code_article_versions`), one version per article. KAS_RF not imported. Founding acts of all 23 code ids verified on 2026-09-14 (number, act date, title, official ИПС URL — migration 003): the four parts of the Civil Code and the two of the Tax Code are separate acts; `original_eo_number` holds the act number, not a portal `eoNumber`; only KAS_RF (2015) and the 2020 Constitution text exist on publication.pravo.gov.ru, the other 21 pre-date the portal, so their top-of-chain anchor is an ИПС URL whose HTML shows the *current* consolidated text, not a signed artifact. | All federal codes, every article with its full version history. |
| Article history | **None.** `amendment_applications` has 0 rows. The consolidation engine (`amendment_parser`, `diff_engine`, `version_manager`) has never been run on real data. Since 2026-09-14 the tools say so: `get-article-version` with a date refuses with `history_available: false` and names the oldest version held instead of returning the current text; `trace-amendment-history` reports "1 version, 0 amendments applied — history not generated". | Point-in-time: the text of an article as in force on any date, with the chain of amending acts (who, when, what changed), transitional provisions stored as data, and a published backlog of amendments not yet applied. |
| Provenance | `text_hash` is the MD5 of the stored text (`document_content.full_text`, `code_article_versions`) for change detection. No hash of the official source artifact, no captured signature, no manifest. Measured 2026-09-14 on 200 documents from both epochs: the publication URL scheme (`file/pdf?eoNumber=…`) has not changed since 2019 and every reconstructed URL answers (400/400) — for 2019–2022 the database stores no URL at all, they were rebuilt from `eo_number`. `pdf_file_size` from the crawl matches the download in 199/200 (the one mismatch is a 360 MB file cut off by the probe's 60-second timeout, not a changed file) — an indirect anchor only (a size survives byte-for-byte substitution). No embedded signature exists in the PDFs (they are ABBYY FineReader raster scans, 0 text operators, not PDF/A). A **detached signature does exist**: `GET /file/sig?eoNumber=…` returns a CAdES-BES (CMS SignedData, GOST R 34.10-2012 / Streebog-256) whose `messageDigest` equals the Streebog-256 of the PDF bytes (5 of 5 checked; one 2019 file uses GOST R 34.11-94, unmeasured) and whose signature verifies mathematically in pure Python; the signer is the publishing body's official, chained through the Treasury CA to the Ministry of Digital Development. **Sampled: 30 of 31 regional publication blocks (one document each) serve a `.sig`; 0 of 12 federal documents (`0001…`) do (HTTP 404).** Regional blocks hold 1,067,888 of 1,136,605 records, but the corpus-wide share is an extrapolation from 31 documents, not a measurement — one regional block (Kalmykia, 2023) returned 404, so the signature status must be recorded per document and never inferred from the `eo_number` prefix. What the signature proves is bounded: it binds the PDF bytes to the sending body's official (`content_bound`); certificate chain and revocation were not validated (`chain_validation: not_performed`); who is entitled to publish is observed from the certificate, not judged; and the legal act of *placement* on the portal (Federal Law No. 5-FZ, art. 4) is not covered by any signature — for that we rely on the portal's word. The portal also reserves the right to replace a file ("Взамен разосланного") while keeping the publication details, so a (PDF, `.sig`) pair is a dated snapshot, not an immutable object: `retrieved_at` is part of the claim. | Every document carries the SHA256 of the official signed artifact it was derived from, retrieval date, extractor and consolidator versions; a signed manifest of the whole snapshot that anyone can mirror and re-verify against the official publication. |
| Verification by others | Not possible. The only public artifact is a backup with a SHA256 in the README; git tags `v0.1.0` and `v0.1.1` exist, but there are no GitHub releases or signed manifests yet. | Anyone can download N random documents from the official source and check them against the manifest without trusting us. Releases are tagged; consumers pin a tag or a manifest hash. |
| Court practice and interpretations | 32,263 official interpretations and 619 court decisions loaded; `search-interpretations`, `search-court-decisions`, `get-supreme-court-resolution` work. Reference tables (`courts`, `legal_positions`, `practice_reviews`) are empty. | Interpretations linked to the articles they read differently; "text unchanged, reading changed" treated as its own kind of change. |
| Regional law | Schema exists; all `regional_*` tables are empty. `search-regional-law` returns an empty result; `get-regional-koap-article` returns an explicit empty-data refusal (`data_available: false`; the earlier schema mismatch was fixed in Stage 1). | Regional adapters after the federal history layer works. |
| Search | Keyword search works via PostgreSQL Russian full-text search (`to_tsvector` / `plainto_tsquery` over `document_content.full_text`, with an OR fallback via `to_tsquery` when AND returns 0 rows). Semantic/hybrid search is **not** implemented: 265 test vectors exist in Qdrant and no tool reads them; the dead `use_hybrid` parameter was removed on 2026-09-14 and `query-laws` declares itself keyword-only. | Hybrid search where version selection is symbolic (by date and identifier) and embeddings only rank within the selected version. |
| MCP tools | 13 registered. As of 2026-09-14: 10 return correct results, 1 returns an empty result on empty tables (`search-regional-law`), 2 return an explicit "no data" or "no history" refusal (`get-regional-koap-article`, `get-article-version` with a date), none crash. Input is validated against each tool's zod schema before execution, so defaults apply and bad arguments are rejected. An empty article lookup is not reported as "article not found" when the code itself is missing: a code with 0 imported articles (KAS_RF) returns `## Code not imported` (`code_available: false`), an imported code returns `## Article not found` (`article_found: false`) with the number of article rows held. A refusal for a date after the corpus snapshot also names the frozen corpus as a reason. `get-statistics` reports snapshot date, `corpus_last_write_at` and `sync_log: none`, the `document_content` length distribution (p50 / p90 / max) plus the count over 5,000 characters, and — scoped to registered consolidated codes — article versions, amendments applied and `codes_with_applied_amendments: 0 of 23`, with `history_available` derived from it. | Every tool validates input, refuses honestly when data is missing, and returns provenance with every answer. |
| Caching | Redis removed 2026-09-14; add back when a cache is actually implemented (service deleted from `docker-compose.yml`, `ioredis` uninstalled, `REDIS_*` dropped from config and `.env.example`). | A cache added back only when there is a measured need for one. |
| Identifiers | Private vocabulary: `code_id` (`GK_RF`, `UK_RF`, …) + article number. Not resolvable outside law7. | ELI/Akoma Ntoso-style canonical URIs with a point-in-time slot; Akoma Ntoso export. |
| Tests and CI | Measured 2026-12-17 offline: 433 Python tests pass, 25 skipped (`pytest 9.2.0`: 22 OCR-pending, 2 live-DB seed tests skipped without PostgreSQL, 1 known production bug in `VersionInfo`); 174 TypeScript tests pass, 132 public-backup tests skipped offline (`vitest 5.1.2`); `tsc 5.9.3` reports 0 errors. CI runs tsc, vitest, ruff and pytest behind version-pinned gate scripts with known-failure allowlists (currently empty except a `ruff 0.16.10` baseline of 200 findings); any new failure fails the build. | Green CI on every commit; a schema test that fails when a documented number drifts from the database. |
| Distribution | Source on GitHub (AGPL-3.0 with a section-7 linking exception, see `LICENSE-EXCEPTION.md`), tagged `v0.1.0` / `v0.1.1`. Data as a Google Drive backup. No GitHub release, package, or registry listing yet. | Tagged releases; data as backup + signed manifest; MCP server listed in registries. Free. No paid tier, ever. |

### 1.1 The anchor horizon

Two probes on 2026-09-14 draw the same border. The founding acts of 21 of the 23 consolidated codes (1993–2006) are not on publication.pravo.gov.ru at all (the earliest records found by search date from 2012; the portal describes itself as the official publication channel from 2011), and the detached signature is served for sampled regional documents but not for sampled federal ones. So an official artifact for Russian law has two independent properties, and the project must state them separately:

| | artifact **available** (bytes at the source, hash can be shown — integrity) | artifact **signed** (signature can be shown — authorship) |
|---|---|---|
| before ~2012 | only as a scan, where one exists (ИПС shows the *current* text, not the original) | no — the portal did not exist |
| after ~2012, regional | yes | yes (sampled) |
| after ~2012, federal | yes | not served (sampled) |

Consequences: for 22 of the 23 codes "signed" is unreachable in principle; a reconstruction of a code as of a date before the horizon rests on an unverifiable foundation (the base text and the early amendments), and because amendments address the text textually, an error in that foundation propagates silently through every later step. The horizon is a property of each country adapter, not a general assumption.

### 1.2 Official bytes and derived text

Two kinds of bytes get hashed, and only one of them may ever be normalised.

- **Official artefact** — the bytes the source served: a PDF, a detached `.sig`, an XML or JSON response. It is hashed exactly as received and never normalised: no re-encoding, no line-ending conversion, no re-serialisation. A committed raw response goes under a `fixtures/official/` directory, which `.gitattributes` stores byte for byte on every platform.
- **Derived text** — our extraction from an official artefact. It follows the **canonical bytes rule** `lf-utf8-nobom-v1`: UTF-8 without a byte-order mark, CRLF and lone CR turned into LF, nothing else changed. From Stage 3.2 ([issue #103](https://github.com/mikhashev/law7/issues/103)) its hash will be computed after the rule is applied, with the rule's identifier stored next to every derived hash, so a later version of the rule cannot silently invalidate old hashes. Today the rule is defined and tested, and no stored hash uses it yet. Implementation: `scripts/core/canonical_bytes.py`; test: `scripts/test/test_canonical_bytes.py` (the kremlin extractor run twice gives identical bytes; CRLF and BOM variants of the input give the same bytes).

Measured 2026-12-17: no committed file is a verified official artefact. `scripts/samples/*.json` (publication.pravo.gov.ru, committed 2026-01-19) were not written by the committed `api_explorer.py`, which saves indented JSON while the samples are compact, and no request URI, retrieval time or hash was recorded for them. `document_detail_sample.json` is an HTML page whose original line endings are unknown: without `.gitattributes`, a commit from a `core.autocrlf=true` checkout turns CRLF into LF on the way into the index. `scripts/test/fixtures/` holds an excerpt cut from a web.archive.org capture and project-made JSON. All of them are derived text.

## 2. What this project is not

- Not a legal advice system. It stores what the official publication said and what text results from applying published amendments. It does not decide which rule applies to a situation; transitional provisions are stored, not resolved.
- Not a replacement for the official source. The official publication is the only authority; law7 is a verifiable, machine-readable derivative of it.
- Not tied to any transport or network. Federation means "a node near the source extracts, anyone verifies by hash"; how bytes move is out of scope.

## 2.1 One rule every record obeys

Every recorded measurement carries the instrument and its version; every recorded claim carries the frame in which it is true.

This is the manifest schema of Stage 3 (`extractor_id@version`, `retrieved_at`, `content_bound`) applied to the repository itself. The rule was not designed; it was extracted from six fixes on 2026-09-14 that had one shape - a record that did not carry the identity of what produced it: a glossary checker that compared numbers by magnitude rather than by reference frame; "signature does not exist" written where "not observed by three probes" was measured; a column named `eo_number` holding a law number; a tag whose statements were refuted by the next commits; a CI baseline without the tool version that measured it; one column holding an act publication for one row and a code record for the others. Two instruments now go red on this shape: the `version=` line in each CI baseline and the citation checker over the glossary.

## 3. How to re-measure

```bash
docker compose -f docker/docker-compose.yml up -d
docker/restore.sh law7_backup_20260211_014519           # or a newer backup

# Align consolidated_codes schema/seed with docker/postgres/init.sql (Bash / Git Bash / WSL;
# do not glob 003_*.sql because 003_add_download_urls_column.sql is already in the dump):
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/003_consolidated_codes_official_acts.sql
docker exec -i law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 < docker/postgres/migrations/004_consolidated_codes_referents.sql

npm ci && npm run build
npx @modelcontextprotocol/inspector --cli node dist/index.js --method tools/call --tool-name get-statistics
docker exec law7-postgres psql -U law7 -d law7 -c "SELECT count(*) FROM amendment_applications;"
```

Update the left column from the output. Do not update it from memory.

The SHA256 above identifies the raw distributed `.tar.gz` backup archive **before** local migrations are applied. Restoring it via `docker/restore.sh` does not apply SQL files under `docker/postgres/migrations/`. Migrations `003_consolidated_codes_official_acts.sql` and `004_consolidated_codes_referents.sql` (above) align `consolidated_codes` metadata with `docker/postgres/init.sql` (required for `scripts/test/db/test_consolidated_codes_seed.py`) without altering `code_article_versions`. Keep an unmodified `code_article_versions` restore to reproduce the original scope figures. For the audited article corrections (`005`–`012`), run the following on a separate restored database. Set `LAW7_AUDIT_DATABASE_URL` to its connection URL. These scripts preserve the recorded dates of imports. The resulting database contains corrections beyond the archived snapshot.

```sh
for migration in docker/postgres/migrations/00[5-9]_*.sql docker/postgres/migrations/01[0-2]_*.sql; do
  psql "${LAW7_AUDIT_DATABASE_URL:?set the local audit database URL}" -v ON_ERROR_STOP=1 -f "$migration" || exit 1
done
```

See the [article and edition audit](../scripts/tools/article-audit.md) for the questions, dated legal sources and expected outcomes.
