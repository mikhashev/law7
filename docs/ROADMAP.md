# Law7 Roadmap

> **Single source of planned work.** This roadmap is the public plan for what comes next and what is deliberately out of scope.
>
> - **Why the project exists:** [docs/VISION.md](VISION.md)
> - **What is true today (measured against the live snapshot):** [docs/SCOPE.md](SCOPE.md) — all coverage counts live there and nowhere else.
> - **Project vocabulary:** [docs/GLOSSARY.md](GLOSSARY.md) — `Phase 1` and `Phase 2` are the two product phases; the execution steps inside `Phase 1` are **Stages**.
> - **Open tasks ready to pick up:** [GitHub Issues](https://github.com/mikhashev/law7/issues) (`good first issue` and `help wanted`). See [CONTRIBUTING.md](../CONTRIBUTING.md) before opening a large PR.

---

## Core Goal

Build a verifiable, transport-neutral provenance and history layer for legislation: a cryptographic chain from official government publications through consolidation to point-in-time article text, published with a signed manifest that anyone can independently verify without trusting us.

Russia is the first jurisdiction (`Phase 1` proof of concept), not the whole product. Identifiers, provenance metadata, manifest format, and verification tooling are designed to stay country- and transport-neutral so additional jurisdictions attach as country adapters (`Phase 2`).

**Operating principles:**
1. **Honesty before features.** A tool that refuses explicitly is better than one that returns plausible-looking text for the wrong date or an unimported code.
2. **Measurable experiments, not hand-waved milestones.** Every stage ends with a reproducible check or a published map of where automation breaks.
3. **Standards over private vocabularies.** Target ELI-style URIs and Akoma Ntoso (`textualMod`) rather than inventing bespoke amendment formats.
4. **Store rather than adjudicate.** Transitional provisions and official interpretations are stored as data; deciding which rule applies to a dispute is out of scope.
5. **Publish the unapplied backlog.** Silent partial consolidation is worse than an explicit backlog of amendments not yet applied.

---

## Phase 1: Verifiable Proof of Concept (Russia, Centralized)

### Completed Foundation (Stages −1 to 2, plus 3.0a / 3.0c)

| Stage | Summary | Status |
|---|---|---|
| **Stage −1 — Anchor reconnaissance** | Probed `publication.pravo.gov.ru` liveness across eras, verified detached GOST CAdES-BES signatures (`/file/sig`) on sampled regional publications (not served on sampled federal ones), and tested third-party corpus verification against `legalize-uk`. | Done |
| **Stage 0 — Public-repo hygiene** | Removed credential leak from debug logs, fixed AGPL-3.0-or-later + Section 7 linking exception layout, enabled Dependabot (ignoring semver-major), added `v0.1.0` / `v0.1.1` tags, added GitHub Actions CI with version-pinned gates (`tsc`, `vitest`, `ruff`, `pytest`). | Done |
| **Stage 1 — MCP tool honesty** | Wired Zod input validation into `src/server.ts`, added explicit refusals (`history_available: false`, `code_available: false`, `article_found: false`, frozen-corpus notice), removed dead Redis and `use_hybrid` code, fixed regional KoAP SQL schema mismatch and Qdrant count. | Done |
| **Stage 2 — Scope & Glossary** | Published measured [SCOPE.md](SCOPE.md) and owner-attributed [GLOSSARY.md](GLOSSARY.md) with an automated citation/format checker (`scripts/tools/check_glossary.py`). | Done |
| **Stages 3.0a / 3.0c — Code referents & horizon** | Linked all consolidated code rows to their verified founding official acts and explicit referents (migrations `003` and `004`), added seed-drift tests, and documented the Russian anchor horizon (~2011/2012) and the `available` vs. `signed` split in [SCOPE.md](SCOPE.md). | Done |

---

### Stage 3 — Provenance to the Official Source *(Current Focus)*

Prove the first hop of the provenance chain — `official artifact -> stored bytes -> signature / hash -> signed manifest -> independent verification` — before attempting full consolidation.

**Open work:** issues labelled [`stage-3-provenance`](https://github.com/mikhashev/law7/issues?q=is%3Aopen+label%3Astage-3-provenance).

1. **Canonical bytes rule & determinism:** Add `.gitattributes` (LF, UTF-8 without BOM), pin extractor output normalization, and add a determinism test ("run twice -> identical bytes") before recording the first hashes. *(Maintainer-led.)*
2. **Provenance schema migration:** Take the next free migration number in `docker/postgres/migrations/` (checking open PRs as well) to add per-document provenance fields: `source_sha256`, `retrieved_at`, `source_bytes_len`, raw `.sig` bytes (their hash is the `source_sha256` of the `detached_signature` artifact), per-document signature status (`content_bound`, `chain_validation: not_performed`, `signer_authority: observed`), `verifier_id@version`, and retention of both versions on replacement publications (*"Взамен разосланного"*, where the portal replaces a file while keeping the original publication metadata). Never infer signature status from `eo_number` prefix. *(Design / maintainer-led.)*
3. **Detached GOST signature verifier (`verify_sig.py`) & sample backfill:** Define signature-verification statuses in [GLOSSARY.md](GLOSSARY.md), implement a pure-Python CAdES-BES verifier normalizing all three portal encodings (DER, base64, non-standard PEM) with offline fixtures, and capture a stratified 10,000-document backfill starting from the oldest regional publications first.
4. **Manifest v0 + ADR (TAF/TUF vs. transparency log):** Decided in [ADR 0003](adr/0003-manifest-v0-and-signing.md): a maintainer signature plus a Sigstore signature recorded in its transparency log, TAF/TUF deferred. Implement manifest v0 as it defines it (`(country, source_id, source_doc_id) -> source_sha256 -> derived_sha256 -> extractor_id@version`), and publish the signed manifest alongside a tagged release. *(Design / maintainer-led.)*
5. **Independent verifier (`verify.py`):** Standalone script that downloads `N` random official URLs from a published manifest without access to our database, checks hashes/signatures, and reports match rate plus a classified list of discrepancies.
6. **Expose provenance in MCP:** Return source URL, `source_sha256`, `retrieved_at`, and signature status from `get-law` (or a dedicated verification view) so calling agents know how to verify an answer.

---

### Stage 4 — Consolidation Experiment (GK RF Part 1, then NK RF Part 1 + KAS_RF)

Measure where automated consolidation succeeds and where it breaks, rather than pretending full automation exists. Order: **verify stored data first (`4-A1`), close base-code and schema gaps, then test the engine on today (`4-A2`) and measure point-in-time `2015-01-01` (`4-B`)**.

**Open work:** issues labelled [`stage-4-consolidation`](https://github.com/mikhashev/law7/issues?q=is%3Aopen+label%3Astage-4-consolidation).

1. **Stage 4-A1 (stored-data check):** Compare stored Civil Code Part 1 (`GK_RF`) current text against the official current wording (`actual.pravo.gov.ru`, noting its 01.07.2022 consolidated-channel window) so text errors and date-stamp errors are separated before testing consolidation.
2. **Complete & clean base code coverage:**
   - Import `KAS_RF` (Administrative Procedure Code, Federal Law of 08.03.2015 No. 21-FZ — see [issue #81](https://github.com/mikhashev/law7/issues/81)).
   - Systematically repair collapsed superscript and misnumbered article keys and generalize the HTML `<sup>` parser across all codes (see [PR #83](https://github.com/mikhashev/law7/pull/83)).
3. **`textualMod` amendment schema:** Redesign `amendment_applications` around Akoma Ntoso `textualMod` concepts (change type, source act, target article, old/new text, three time axes: signed / published / entry into force). *(Design / maintainer-led.)*
4. **Stage 4-A2 (engine check on today):** Reconstruct `GK_RF` to today from primary publications and measure discrepancies against the same official check.
5. **Stage 4-B (point-in-time gate for `2015-01-01`):** Document what pre-2019 primary inputs can actually be fetched programmatically (blocked in part by the `initial_sync.py` date-filtering bug noted in Stage 5); record parsed / applied / rejected / conflicted counts per amendment and publish the **unapplied-amendment backlog** in `get-code-structure` and the manifest.
6. **Second target code (`NK_RF`):** Repeat for Tax Code Part 1.

---

### Stage 5 — Freshness as a Contract

1. **Fix historical date-range filtering in `initial_sync.py`:** `--start-date` / `--end-date` currently do not filter API pagination (which walks newest-to-oldest across all pages), affecting both Stage 4-B backfills and incremental sync.
2. Run scheduled incremental sync (`initial_sync` / `content_sync`) targeting `< 24 hours` lag after official publication for federal acts, with a recorded sync log exposed by `get-statistics` (replacing `sync_log: none`).
3. Catch up the corpus gap since the frozen snapshot documented in [SCOPE.md](SCOPE.md) and publish a refreshed public database backup with SHA-256 and signed manifest, updating [SCOPE.md](SCOPE.md) and [BACKUP_RESTORE.md](BACKUP_RESTORE.md) from measured output.

---

### Stage 6 — Standards & Adapter Contract

**Open work (country adapter contract):** epic [issue #120](https://github.com/mikhashev/law7/issues/120) and issues labelled [`country-adapters`](https://github.com/mikhashev/law7/issues?q=is%3Aopen+label%3Acountry-adapters).

1. **Canonical identifiers & Akoma Ntoso export:** Add ELI/AKN-style URIs alongside private `code_id` keys and export consolidated code versions as XSD-valid Akoma Ntoso XML (laying the foundation for structured cross-references between articles, laws, and court practice).
2. **Country adapter contract:** Finalize the jurisdiction adapter interface (including `anchor_horizon`, declared per official source and per artifact type as [ADR 0002](adr/0002-source-adapter-contract-v0.md) decided) in an [ADR](adr/README.md) based on Russia and the `legalize-uk` verification experience.

---

### Stage 7 — Point-in-Time Benchmark & `v0.2` Release

1. **Russian point-in-time benchmark:** Publish a verified dated-question dataset (200–300 questions comparing raw LLM vs. plain RAG vs. version-selected Law7).
2. **`v0.2` release & distribution:** Publish the tagged `v0.2` release and MCP server package, and register it in MCP directories.

---

## Phase 2: Global Multi-Country Layer *(Planned)*

See [docs/VISION.md](VISION.md) for the long-term global architecture.

**Open work (country adapters):** epic [issue #120](https://github.com/mikhashev/law7/issues/120) and issues labelled [`country-adapters`](https://github.com/mikhashev/law7/issues?q=is%3Aopen+label%3Acountry-adapters).

1. **Second full country adapter:** Select and implement a second jurisdiction that offers an official point-in-time oracle, an open API, and an open text license (candidates: Austria RIS, UK `legislation.gov.uk`, Canada).
2. **Distributed verification & mirrors:** Independent third-party mirrors verifying signed manifests and official hashes across jurisdictions.

---

## What We Are NOT Doing Right Now

To keep Phase 1 focused on provenance and verifiable history, pull requests in the following areas are deferred during Stages 3–4 unless agreed in an issue first:

- **New embeddings or semantic search ([issue #24](https://github.com/mikhashev/law7/issues/24)):** `query-laws` stays keyword-only while version selection is built symbolically; generating new embeddings (full-corpus or partial) is deferred.
- **Regional legislation & broad court scrapers ([issue #22](https://github.com/mikhashev/law7/issues/22), [issue #25](https://github.com/mikhashev/law7/issues/25)):** Regional KoAP ingestion and multi-court scrapers (`kad.arbitr.ru`, `sudrf.ru`) wait until federal provenance and consolidation work end-to-end.
- **OCR model benchmarking ([issue #26](https://github.com/mikhashev/law7/issues/26)):** Evaluated once Stage 3 provenance anchoring is in place and body extraction is needed for consolidation.
- **P2P transport, blockchain, or messenger coupling ([issue #11](https://github.com/mikhashev/law7/issues/11)):** Verification works through hashes and signed manifests; distribution transport stays pluggable and out of scope in Phase 1.
- **New MCP tools beyond the existing tool set (see [SCOPE.md](SCOPE.md)):** Making the current tools truthful, well-validated, and provenance-aware takes priority over expanding the tool surface.
- **Code for a new country before the opening condition is met:** Country proposals are welcome now as issues (use the [Country proposal](../.github/ISSUE_TEMPLATE/country_proposal.md) issue template). Pull requests adding a country's source adapter code are accepted once all three gates in [issue #120](https://github.com/mikhashev/law7/issues/120) are met: (a) Stage 3 items 1–5 are done, including an independent `verify.py` run by someone without access to our database; (b) the adapter kit exists (contract [ADR](adr/README.md), template, conformance suite, schema generalisation); (c) a UK pilot run by the maintainers has passed as a contract test.

## Standing Commitments

- **No monetization or paid tiers — ever.** Official legislation is public; Law7 stays free and open under AGPL-3.0-or-later (with the Section 7 linking exception).
