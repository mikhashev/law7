# Law7 Roadmap

> **Single source of planned work.** This roadmap is the public plan for what comes next and what is deliberately out of scope.
>
> - **Why the project exists:** [docs/VISION.md](VISION.md)
> - **What is true today (measured against the live snapshot):** [docs/SCOPE.md](SCOPE.md) — all coverage counts live there and nowhere else.
> - **Project vocabulary:** [docs/GLOSSARY.md](GLOSSARY.md) — `Phase 1` and `Phase 2` are the two product phases; the execution steps inside `Phase 1` are **Stages**.
> - **Open tasks ready to pick up:** [GitHub Issues](https://github.com/mikhashev/law7/issues) (`good first issue` and `help wanted`). See [CONTRIBUTING.md](../CONTRIBUTING.md) before opening a large PR.

---

## Core Goal

Build a verifiable, transport-neutral carrying layer for legislation: a cryptographic provenance chain from official government publications through consolidation to point-in-time article text, published with a signed manifest that anyone can independently verify without trusting us.

Russia is the first jurisdiction (`Phase 1` proof of concept), not the whole product. Everything in the carrying layer — identifiers, provenance schema, manifest format, and verification CLI — is designed to stay country- and transport-neutral so additional jurisdictions attach as country adapters (`Phase 2`).

**Operating principles:**
1. **Honesty before features.** A tool that refuses explicitly is better than one that returns plausible-looking text for the wrong date or an unimported code.
2. **Measurable experiments, not hand-waved milestones.** Every stage ends with a reproducible check or a published map of where automation breaks.
3. **Standards over private vocabularies.** Target ELI-style URIs and Akoma Ntoso (`textualMod`) rather than inventing bespoke amendment formats.
4. **Store rather than adjudicate.** Transitional provisions and official interpretations are stored as data; deciding which rule applies to a dispute is out of scope.
5. **Publish the unapplied backlog.** Silent partial consolidation is worse than an explicit backlog of amendments not yet applied.

---

## Phase 1: Verifiable Carrying Layer (Russia PoC)

### Completed Foundation (Stages −1 to 2, plus 3.0a / 3.0c)

| Stage | Summary | Status |
|---|---|---|
| **Stage −1 — Anchor reconnaissance** | Probed `publication.pravo.gov.ru` liveness across eras, verified detached GOST CAdES-BES signatures (`/file/sig`) on sampled regional publications (vs. absent on sampled federal ones), and tested third-party corpus verification against `legalize-uk`. | Done |
| **Stage 0 — Public-repo hygiene** | Removed credential leak from debug logs, fixed AGPL-3.0 + Section 7 linking exception layout, enabled Dependabot (ignoring semver-major), added `v0.1.0` / `v0.1.1` tags, added GitHub Actions CI with version-pinned gates (`tsc`, `vitest`, `ruff`, `pytest`). | Done |
| **Stage 1 — MCP tool honesty** | Wired Zod input validation into `src/server.ts`, added explicit refusals (`history_available: false`, `code_available: false`, `article_found: false`, frozen-corpus notice), removed dead Redis and `use_hybrid` code, fixed regional KoAP SQL schema mismatch and Qdrant count. | Done |
| **Stage 2 — Scope & Glossary** | Published measured [SCOPE.md](SCOPE.md) and owner-attributed [GLOSSARY.md](GLOSSARY.md) with an automated citation/format checker (`scripts/tools/check_glossary.py`). | Done |
| **Stages 3.0a / 3.0c — Code anchors & horizon** | Anchored all consolidated code rows to their verified founding official acts and explicit referents (migrations `003` and `004`), added seed-drift tests, and documented the Russian anchor horizon (~2011/2012) and the `available` vs. `signed` split in [SCOPE.md](SCOPE.md). | Done |

---

### Stage 3 — Provenance to the Official Source *(Current Focus)*

Prove the first hop of the provenance chain — `official artifact → stored bytes → signature / hash → signed manifest → independent verification` — before attempting full consolidation.

1. **Canonical bytes rule & determinism:** Add `.gitattributes` (LF, UTF-8 without BOM), pin extractor output normalization, and add a determinism test ("run twice -> identical bytes") before recording the first hashes. *(Maintainer-led.)*
2. **Provenance schema migration:** Take the next free migration number in `docker/postgres/migrations/` to add per-document provenance fields: `source_sha256`, `source_retrieved_at`, `source_bytes_len`, raw `.sig` bytes + `sig_sha256`, per-document signature status (`content_bound`, `chain_validation: not_performed`, `signer_authority: observed`), `verifier_id@version`, and retention of replaced files ("Взамен разосланного"). Never infer signature status from `eo_number` prefix. *(Design / maintainer-led.)*
3. **Detached GOST signature verifier (`verify_sig.py`) & sample backfill:** Pure-Python CAdES-BES verifier normalizing all three portal encodings (DER, base64, non-standard PEM), verified offline on fixtures; capture a stratified 10,000-document backfill starting from the oldest regional publications first.
4. **Manifest v0 + ADR (TAF/TUF vs. transparency log):** Decide between TAF/TUF and a transparency log (e.g., Sigstore Rekor) in an ADR, define manifest v0 (`doc_id → source_sha256 → text_hash → extractor/consolidator@version`), and publish the signed manifest alongside a tagged release. *(Design / maintainer-led.)*
5. **Independent verifier (`verify.py`):** Standalone script that downloads `N` random official URLs from a published manifest without access to our database, checks hashes/signatures, and reports match rate plus a classified list of discrepancies.
6. **Expose provenance in MCP:** Return source URL, `source_sha256`, `retrieved_at`, and signature status from `get-law` (or a dedicated verification view) so calling agents know how to verify an answer.

---

### Stage 4 — Consolidation Experiment (GK RF Part 1, then NK RF Part 1 + KAS_RF)

Measure where automated consolidation succeeds and where it breaks, rather than pretending full automation exists. Order: **verify stored data first (`4-A1`), then test the engine on today (`4-A2`), then measure point-in-time `2015-01-01` (`4-B`)**.

1. **Complete & clean base code coverage:**
   - Import `KAS_RF` (Administrative Procedure Code, Federal Law of 08.03.2015 No. 21-FZ — the only registered code still at zero imported articles).
   - Systemically repair collapsed superscript article numbers and generalize the HTML `<sup>` parser across all affected codes (KoAP, Tax Code Part 2, Civil Code Part 4, Labor Code).
2. **`textualMod` amendment schema:** Redesign `amendment_applications` around Akoma Ntoso `textualMod` concepts (change type, source act, target article, old/new text, three time axes: signed / published / entry into force). *(Design / maintainer-led.)*
3. **Stage 4-A1 (data check) & Stage 4-A2 (engine check on today):** Compare stored Civil Code Part 1 (`GK_RF`) articles against the official current wording (`actual.pravo.gov.ru`, noting its 01.07.2022 consolidated-channel window), then reconstruct `GK_RF` from primary publications and measure discrepancies.
4. **Stage 4-B (point-in-time gate for `2015-01-01`):** Document what pre-2019 primary inputs can actually be fetched programmatically before running consolidation; record parsed / applied / rejected / conflicted counts per amendment and publish the **unapplied-amendment backlog** in `get-code-structure` and the manifest.
5. **Second target code:** Repeat for Tax Code Part 1 (`NK_RF`).

---

### Stage 5 — Freshness as a Contract

1. Run scheduled incremental sync (`initial_sync` / `content_sync`) with a recorded sync log exposed by `get-statistics` (replacing `sync_log: none`).
2. Catch up the corpus gap since the frozen snapshot documented in [SCOPE.md](SCOPE.md).
3. Publish a refreshed public database backup with SHA-256 and signed manifest, updating [SCOPE.md](SCOPE.md) and [BACKUP_RESTORE.md](BACKUP_RESTORE.md) from measured output.

---

## Phase 2: International Layer & Public Release *(Planned)*

See [docs/VISION.md](VISION.md) for the long-term global architecture.

1. **Canonical identifiers & Akoma Ntoso export:** Add ELI/AKN-style URIs alongside private `code_id` keys and export consolidated code versions as XSD-valid Akoma Ntoso XML.
2. **Country adapter contract:** Finalize the jurisdiction adapter interface (including per-adapter `anchor_horizon`) in an ADR based on two real adapters (Russia + the UK `legalize-uk` verification).
3. **Second full country adapter:** Select a second jurisdiction that offers an official point-in-time oracle, an open API, and an open text license (candidates: Austria RIS, UK `legislation.gov.uk`, Canada).
4. **Point-in-time benchmark & `v0.2` release:** Publish a verified dated-question benchmark (200–300 questions comparing raw LLM vs. plain RAG vs. version-selected Law7), publish the MCP server package, and register it in MCP directories.

---

## What We Are NOT Doing Right Now

To keep the proof of concept focused on provenance and verifiable history, pull requests in the following areas are out of scope during Phase 1 Stages 3–4 unless agreed in an issue first:

- **Full-corpus embeddings / semantic search:** `query-laws` is explicitly keyword-only until version selection works symbolically; generating embeddings across the full document corpus is deferred.
- **Regional legislation & broad court scrapers:** Regional KoAP ingestion and multi-court scrapers (`kad.arbitr.ru`, `sudrf.ru`) wait until federal provenance and consolidation work end-to-end.
- **P2P transport, blockchain, or messenger coupling:** Verification works through hashes and signed manifests; distribution transport stays pluggable and out of scope for now.
- **New MCP tools beyond the existing 13:** Making the current tools truthful, well-validated, and provenance-aware takes priority over expanding the tool surface.
- **Second country adapter before Stages 3–4:** Adding another jurisdiction before provenance and consolidation are proven would only copy unverified third-party consolidations.
- **Monetization or paid tiers:** Never. Legislation is public; Law7 stays free and open under AGPL-3.0 (with the Section 7 linking exception).
