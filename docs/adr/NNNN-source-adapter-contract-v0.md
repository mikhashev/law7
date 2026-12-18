---
status: proposed  # proposed | accepted | superseded
date: YYYY-MM-DD  # the date the decision was accepted (kept when it is later superseded)
deciders:  # the maintainer who accepts it; left empty while proposed
superseded_by:  # NNNN-short-title.md of the replacing ADR, when superseded
---

# NNNN. Source adapter contract v0

> **Draft with open decisions.** This proposal states what is already settled by earlier decisions, and lays out options for what is not. Each open point is marked **Open decision D*n*** and ends with a separate *Recommendation*. The maintainer decides; nothing here is decided by this text. Points that depend on the manifest record fields of [issue #105](https://github.com/mikhashev/law7/issues/105) stay open until that work names them.

## Context

[Issue #108](https://github.com/mikhashev/law7/issues/108) asks for the contract every country adapter must obey: identity, licence, anchor horizon, record fields, artifact states, profiles, refusals, coverage, what stays national, and how today's Russian code maps onto it. Stage 6 item 2 of the roadmap asks for the same interface "including per-adapter `anchor_horizon`", based on Russia and the UK verification experience (`docs/ROADMAP.md:86`). The maintainers decided on 2026-12-17 that this contract is one of the gates before contributor-built country adapters are accepted (epic [issue #120](https://github.com/mikhashev/law7/issues/120), gate (b); `docs/ROADMAP.md:117`). It is tested by two adapters: Russia, and a UK pilot run by the maintainers ([issue #113](https://github.com/mikhashev/law7/issues/113)).

**What exists today** (read on `main` at commit `833b53f`, 2026-12-18, with `git grep`):

- `scripts/country_modules/base/` defines `BaseScraper` (`scripts/country_modules/base/scraper.py:24`), `BaseParser` (`scripts/country_modules/base/parser.py:12`) and `DocumentSync` (`scripts/country_modules/base/sync.py:37`). None of them mentions provenance, licence, anchor horizon, version keys or refusals.
- The two classes that feed `documents` and `document_content` implement none of them: `PravoApiClient` (`scripts/country_modules/russia/scrapers/pravo_api_client.py:24`) and `PravoContentParser` (`scripts/country_modules/russia/parsers/html_parser.py:41`) are plain classes.
- One correction to the issue text: `BaseScraper` does have Russian subclasses. `git grep -n "(BaseScraper)" -- scripts/country_modules` finds four: `CourtScraper`, `MinistryScraper`, `RegionalScraper` and `SudrfScraper`. They feed court decisions, interpretations and the (empty) regional tables, not the publication corpus.
- `BaseParser` has no subclass (`git grep -n "(BaseParser)"` finds none). `DocumentSync` has one implementation, `PostgreSQLSync` (`scripts/sync/postgres_sync.py:29`), and `git grep -n "PostgreSQLSync"` finds no caller outside its own file and a docstring.
- `scripts/country_modules/registry.py` is imported by nothing; its class paths omit the `scripts.` prefix (`scripts/country_modules/registry.py:49-50`). This is the subject of [issue #109](https://github.com/mikhashev/law7/issues/109).
- The provenance storage exists and is empty: `source_artifacts`, `source_retrievals` and `signature_checks`, plus the provenance columns of `document_content` (ADR [0001](0001-provenance-storage.md); `docs/SCOPE.md:20`).

**What the UK test showed.** A 2026-09 verification test of a third-party UK corpus (legalize-uk) against legislation.gov.uk, cited by its numbers as recorded in the public texts of issues #105 and #113: point-in-time text matched the official text byte for byte in 0 of 50 sampled acts; two acts lost about 88% of their official text elements while their front-matter counts looked right; 5 of 50 dated requests returned a different version date than requested; 25 of 189 files carried two conflicting date fields; 8 of 50 records were already superseded but looked current; only the as-enacted XML and the as-published PDF were practically immutable at the source.

**Numbering.** This file keeps the placeholder `NNNN`, as `docs/adr/README.md` and `CONTRIBUTING.md:41` require: the maintainer assigns the number at merge. On 2026-12-18 the only ADR on `main` is 0001; no pull request or branch carries the manifest ADR of issue #105 yet. If that ADR is merged first it takes the next number and this one the number after it.

**One file or several.** `docs/adr/README.md` asks for one decision per file. Issue #108 asks for one document because the ten points are only useful together and are tested together by issue #113. This proposal keeps one file and lists the sub-decisions explicitly; see D1.

## Decision drivers

1. **A stranger can re-check every claim an adapter makes**, using only what the adapter recorded and the official source (`docs/SCOPE.md:58`, `docs/SCOPE.md:121`).
2. **Silent failure is impossible by construction.** Lost text, a wrong version date and a superseded record each fail a check (the UK findings above).
3. **No country-specific shortcut leaks into the shared protocol.** The shared part is the verification protocol, the national part is the model (`docs/GLOSSARY.md:77`).
4. **Refuse rather than guess** (`docs/ROADMAP.md:19`).
5. **A contributor can tell, offline and before review, whether an adapter conforms** (issue #109).
6. **Little new machinery.** Reuse the tables of ADR 0001 and the existing Russian capture code instead of a second provenance path.

## Prior art

- **legislation.gov.uk URIs** (read 2026-12-18, <https://www.legislation.gov.uk/developer/uris>): a version is requested by appending a date; dates before the base date of 1 February 1991 redirect to the version on the base date; the enacted version is generally unavailable before 1988; the site states its content is under the Open Government Licence v3.0 except where otherwise stated. We take three things: a point-in-time request may be answered with another version than the one asked for, so the version actually served must be recorded; the horizon differs per artifact type (enacted text and revised text have different first dates); and a licence is stated by the source, with exceptions.
- **Memento, RFC 7089** (<https://www.rfc-editor.org/rfc/rfc7089>): a client sends `Accept-Datetime`, the server answers with `Memento-Datetime`, and the two may differ. We take the separation of the requested date from the date of the state actually returned; it is the model for `version_key` versus the requested date.
- **SPDX License List** (<https://spdx.org/licenses/OGL-UK-3.0.html>): a stable identifier per licence, for example `OGL-UK-3.0`, and the `LicenseRef-` prefix for a licence that is not on the list (<https://spdx.github.io/spdx-spec/v2.3.1/other-licensing-information-detected/>, clause 10.1). We take the identifier form for `data_license`.
- **Frictionless Data Package `licenses`** (<https://specs.frictionlessdata.io/data-package/>): each licence is a `name` (an Open Definition identifier) and/or a `path` to its text, and the property is "not legally binding". We take the pair (identifier, link) and the caution: a recorded licence is a claim about what the source states, not legal advice.
- **Airbyte protocol** (<https://docs.airbyte.com/understanding-airbyte/airbyte-protocol>): a source connector implements `spec`, `check`, `discover` and `read`, and emits record and state messages. We take the split between a static declaration (what the connector is) and the records it emits. Airbyte records carry no provenance or licence, which is the part this contract adds.
- **W3C PROV-O** (<https://www.w3.org/TR/prov-o/>), already used by ADR 0001: an entity derived from another by an activity of a software agent. The artifact states below are a statement about such a chain.

## What is already decided

These parts of the contract are forced by earlier decisions. They are not open.

| Contract rule | Forced by |
|---|---|
| Legal data, and anything that decides how it is stored (numbers, boundaries, dates), comes only from the jurisdiction's official sources, never from a commercial or aggregator copy; what official data cannot settle is kept as published and reported. The contract carries this rule. | `AGENTS.md` (Rules, official sources); `CONTRIBUTING.md:45-48`; `docs/GLOSSARY.md:93` |
| Every stored object is in one of three states: anchored (available or signed), reproducible, heuristic. The weakest link decides; an object is never relabelled in place. | `docs/SCOPE.md:52-62`; `docs/GLOSSARY.md:82-85`; issue #102 |
| Official bytes are hashed exactly as received and never normalised. Derived text is hashed after the canonical bytes rule `lf-utf8-nobom-v1`, with the rule's identifier stored next to the hash. | `docs/SCOPE.md:43-48`; `docs/GLOSSARY.md:86`; issue #101 |
| An anchored claim is the hash together with `retrieved_at` and the exact request URI. | `docs/SCOPE.md:58`; ADR 0001, decision driver 1 |
| Derived text is reproducible only with a recorded input artifact and a pinned `extractor_id@version`; otherwise it is heuristic, reason *unverified derived text*. | `docs/SCOPE.md:59-62` |
| Retrievals, artifacts and signature checks are recorded in `source_retrievals`, `source_artifacts` and `signature_checks`. "Not measured", "not served (404)" and "failed" are three different answers. | ADR 0001, *Decision*; `docs/SCOPE.md:82-83` |
| Signature status is recorded per document and never inferred from an identifier pattern. | `docs/SCOPE.md:20`; `docs/SCOPE.md:68` |
| The anchor horizon is a property of each adapter; *available* and *signed* are stated separately. | `docs/SCOPE.md:31-41`; `docs/GLOSSARY.md:81` |
| Personal identifiers the law does not require to be published stay out of git, fixtures, manifests, public backups and logs; certificate fields are kept by allowlist; signature bytes are not stored in the database. | `AGENTS.md` (Rules, personal data); `docs/SCOPE.md:94-105`; `CONTRIBUTING.md:134` |
| A tool that cannot answer a dated question refuses, with a shape that cannot be mistaken for an answer. | `docs/ROADMAP.md:19`; `src/tools/get-article-version.ts:198-205` |
| `data_license` is mandatory; an adapter without a stated licence is not accepted. | issue #108; the 2026-12-17 decision in issue #120; `.github/ISSUE_TEMPLATE/country_proposal.md:80-83` |
| The document model, act types and amendment shapes stay national; only the verification protocol is shared. | `docs/GLOSSARY.md:77` |
| An adapter version is written `id@version`, as the existing tools are (`law7.capture_sample@0.1.0`, `law7.verify_sig@0.1.0`). | `docs/SCOPE.md:121`; `docs/SCOPE.md:171` |

## Options

Each point of issue #108 is taken in turn. Where it has more than one workable answer, the options are laid out with pros and cons and a recommendation follows separately.

### D1. One ADR or several (open decision)

- **A. One ADR, contract v0, with the sub-decisions listed.** Pro: the pieces are tested together by issue #113 and are useless apart. Con: bends the one-decision rule; a later change to one point supersedes the whole file.
- **B. Split into a small set** (identity and licence; horizon, states and profiles; refusals and coverage; code mapping). Pro: follows the rule. Con: four reviews for one contract, and cross-references between files that are each incomplete alone.

*Recommendation:* A for v0. The UK pilot will change several points at once (issue #113, *What to do* step 4), so a single v1 superseding v0 is simpler than four partial supersessions.

### Point 1. Identity

Every record names its country, its adapter, its official source and the source's own document identifier.

#### D2. Country identifier format (open decision, shared with issue #110)

- **A. ISO 3166-1 alpha-2, uppercase** (`RU`, `GB`). Pro: `query-laws` already rejects anything that is not two ASCII letters (`docs/SCOPE.md:25`); `countries.code` is `VARCHAR(2)` (issue #110); issue #113 already writes `country_code: "GB"`. Con: the Python registry and both Russian classes use alpha-3 today and must change (`scripts/country_modules/registry.py:44-47`, `scripts/country_modules/russia/scrapers/pravo_api_client.py:40-42`).
- **B. ISO 3166-1 alpha-3** (`RUS`, `GBR`). Pro: matches the Python code as written. Con: contradicts the schema and the MCP input; every tool call would need a mapping.
- **C. Both, alpha-2 canonical and alpha-3 as a display alias.** Pro: no code reads wrong. Con: two identifiers for one thing is the drift issue #110 exists to remove.

*Recommendation:* A, with sub-national jurisdictions out of v0. A regional source of a country is a *source* of that country's adapter (D3), not a country.

#### D3. Unit of declaration: the adapter or each official source (open decision)

The Russian adapter already reads several official sources: publication.pravo.gov.ru for publications, kremlin.ru for the code texts (`scripts/import/import_base_code.py:5-6`), and court and ministry sites. They differ in licence terms, horizon and signatures.

- **A. One declaration per adapter** (as the roadmap words it: "per-adapter `anchor_horizon`"). Pro: simplest. Con: one horizon and one licence for sources that have different ones; the codes predate the publication portal (`docs/SCOPE.md:18`, `docs/SCOPE.md:33`), so a single horizon would be wrong for one source or the other.
- **B. The adapter declares one or more official sources, each with its own `source_id`, `data_license`, horizon and profiles.** Pro: each claim is true of the thing it describes. Con: one more identifier; the document key becomes (country, `source_id`, `source_doc_id`) rather than the (country, `source_doc_id`) proposed in issue #110.

*Recommendation:* B. Two sources of one country may reuse the same identifier string, which is the collision issue #110 sets out to prevent between countries.

#### D4. A source without its own document identifier (open decision)

`source_doc_id` is the source's own identifier, for example `eo_number` on publication.pravo.gov.ru. Some sources have none.

- **A. Refuse the document.** Pro: no invented identity. Con: excludes sources whose pages are official but unnumbered.
- **B. Use the exact request URI as the identifier, marked as a URI.** Pro: it is something the source itself served, and a stranger can resolve it. Con: a source that changes its URL scheme changes the identifier; the change is visible, not silent.
- **C. Synthesise an identifier** (a hash of the URL or of the text). Pro: always available. Con: not the source's identifier; a stranger cannot resolve it; a truncated hash can collide. Russian scrapers do this today (`scripts/country_modules/russia/scrapers/court_scraper.py:582`, `scripts/country_modules/russia/scrapers/ministry_scraper.py:1066`, `scripts/country_modules/russia/scrapers/sudrf_scraper.py:529`).

*Recommendation:* B, and C forbidden.

### Point 2. Licence

Forced: `data_license` is mandatory, with a link to where the source states it (table above). Also recorded: the terms on the compilation itself (database or sui generis rights, terms of service, rate limits, bulk-download restrictions), or "none found" with the date of the check.

#### D5. Form of `data_license`, and a statutory exemption (open decision)

- **A. An SPDX identifier (or a `LicenseRef-` identifier), the URL of the source's statement, and that statement page captured as an anchored artifact** (hash, `retrieved_at`, URI). Pro: machine-checkable; the claim "the source said so on that date" can be re-proved. Con: one more capture per source.
- **B. Free text and a URL.** Pro: easy for a contributor. Con: not checkable; a URL alone does not say what the page said when we read it.

A second question inside D5: some jurisdictions publish no licence because their law excludes official texts from copyright.

- **(i) Only a licence stated by the source counts.** Con: rejects such jurisdictions although their texts are free to reuse.
- **(ii) A statutory exemption counts, cited as an act** in the citation form `docs/GLOSSARY.md` §1 requires (type, date, number, title, article), with the source's own terms recorded separately. Con: the adapter author must cite law correctly; review must check it.

*Recommendation:* A with (ii). The value is a claim about what the source or the law states, never legal advice. For Russia, neither the portal's terms nor the act are checked in this draft; they are follow-up task F9.

### Point 3. Anchor horizon

Forced: the horizon is per adapter (refined by D3 to per source), *available* and *signed* are stated separately, and below the horizon the adapter never claims *anchored* (`docs/SCOPE.md:31-41`). The horizon is a measurement, so it carries its frame (`docs/SCOPE.md:121`): the date of the probe, the method or tool with its version, and what was sampled.

#### D6. Granularity of `anchor_horizon` (open decision)

- **A. One date per adapter.** Pro: simplest. Con: wrong for Russia (signed is served for sampled regional documents and not for sampled federal ones, `docs/SCOPE.md:35-39`) and for the UK (enacted and revised text start at different dates, see *Prior art*).
- **B. Per source and per artifact type, with `available_from` and `signed_from` separately.** `signed_from` may be `none_observed`. An approximate horizon is declared at the later, conservative date. Pro: matches both measured cases. Con: a small table per source instead of one date.
- **C. As B, plus rows per class of act** (for example federal and regional). Pro: records the Russian split exactly. Con: invites inferring a document's status from its class, which `docs/SCOPE.md:20` forbids for signatures.

*Recommendation:* B. A class split may be reported as a measurement next to the horizon, never used to label a document.

### Point 4. Record fields (depends on issue #105)

Issue #105 lists eight record field groups. Their names are its proposal; their final definitions belong to the manifest ADR and are **open** here. Some already exist as columns since ADR 0001.

| # | Field group (issue #105) | Exists today | Owner of the final definition |
|---|---|---|---|
| 1 | `source_uri` in exact request form, `artifact_type` | `source_artifacts` (ADR 0001) | ADR 0001; manifest ADR for the record form |
| 2 | `retrieved_at`, HTTP status, `content_type`, `content_length` | `source_artifacts`, `source_retrievals` | ADR 0001; manifest ADR |
| 3 | sha256 of the official bytes, separate from the derived hash | `source_sha256`, `derived_sha256` | ADR 0001; manifest ADR |
| 4 | `extractor_id@version`, `normalization_profile` | `document_content` columns | ADR 0001; manifest ADR |
| 5 | `version_key`, `version_key_source` | no | manifest ADR (open) |
| 6 | `canonical_bytes_rule` | `document_content.canonical_bytes_rule` | `docs/SCOPE.md:48`; manifest ADR |
| 7 | `supersession` | no | manifest ADR (open) |
| 8 | `coverage` | no | manifest ADR (open); *verification coverage* is still in `docs/GLOSSARY.md` §4 (`docs/GLOSSARY.md:123`) |

One distinction the manifest ADR must keep: `source_artifacts.superseded_by` (ADR 0001) means *the source replaced the bytes* behind a URI. Field 7 means *a newer legal version of the text exists*. They are different events and must not share a field.

#### D7. Who fills which field (open decision)

- **A. The adapter fills every field.** Pro: one place to read. Con: each adapter re-implements hashing, retries and the attempts log, and each can get "not served" versus "failed" wrong.
- **B. A shared fetch layer fills groups 1-3** (it makes the request, records every attempt, hashes the bytes as received); **the shared pipeline fills 4 and 6** (it runs the pinned extractor and applies the canonical bytes rule); **the adapter fills 5, 7 and 8 and the semantic part of 1** (which URI form to request, which `artifact_type` it is), because only the adapter knows the source. Pro: the error-prone parts are written once; `scripts/tools/provenance/capture_sample.py` (`Fetcher`, line 445) already does groups 1-3 for Russia. Con: the fetch layer must be generalised out of a sampling tool.

*Recommendation:* B. The exact split is confirmed or changed once issue #105 names the fields.

### Point 5. Artifact states

Forced (table above): every output object has a state; official bytes are hashed as received and, where kept, kept unaltered (ADR 0001 lets bytes be hash-only, `bytes_uri` NULL); derived text follows the canonical bytes rule; each extractor has a pinned version.

#### D8. Who assigns the state (open decision)

- **A. The adapter declares the state of each output.** Pro: explicit. Con: an adapter can declare *reproducible* for text whose input was never captured; the check would then have to re-derive the chain anyway.
- **B. The pipeline derives the state from the recorded chain** (input artifact present and anchored, extractor version recorded, no heuristic step); **the adapter declares only the kind of each step** it runs: deterministic, or heuristic (OCR, rendering in a browser, manual correction). Pro: "the weakest link decides" becomes a computation, not a promise; an adapter can lower a state, never raise it. Con: every step must be declared.

*Recommendation:* B.

### Point 6. Adapter profiles

An adapter (per D3: each of its sources) may declare zero, one or both profiles.

- **`official_pit`**: the state publishes versions of the text at a date. The adapter maps each point-in-time request to the version the source actually served, recorded as `version_key` with its `version_key_source` (field group 5), never as the requested date (legislation.gov.uk redirects early dates to its base version; *Prior art*). It reports supersession (field group 7).
- **The signature profile**: the source serves signatures over its artifacts. The adapter fetches them per document and records the outcome per document in `signature_checks`, never inferred from identifiers (table above). Declaring the profile says the source *can* serve signatures; it says nothing about any one document.

#### D9. Name of the signature profile (open decision)

Issue #108 and the country proposal template call it `signature_served` (`.github/ISSUE_TEMPLATE/country_proposal.md:139`; the template says the names "may change", lines 22-24). But `signature_served` is already a column with another meaning: a per-document boolean, true when the source answered the signature request with HTTP 200 and a complete body (`docker/postgres/init.sql:563`; `docs/SCOPE.md:82-83`).

- **A. Keep `signature_served`.** Pro: matches the issue and the template. Con: one word for a source property and a per-document measurement; "the source is `signature_served`" would read as "this document's signature was served".
- **B. `official_signature`, with `signature_form`** (`detached` or `embedded`). Pro: no collision; covers embedded signatures, which the template already asks about (line 100); pairs with `official_pit`. Con: the template and issue texts change.

*Recommendation:* B.

### Point 7. Refusal behaviour

Forced: if a source has neither `official_pit` nor a consolidation of our own, `get-article-version` for a date refuses, as it does today for Russia (`history_available: false`, `src/tools/get-article-version.ts:239`). Today the refusal is triggered when no stored version on or before the date is linked to an applied amendment (`src/tools/get-article-version.ts:465-480`); no code knows a horizon yet. An answer for a date is allowed only from an official point-in-time version (`official_pit`) or from a reproducible consolidated version.

#### D10. A date before the anchor horizon (open decision)

Issue #108 says "refused or flagged, never answered from the current text".

- **A. Refuse**, with its own reason (for example `before_anchor_horizon`) next to `history_available: false`. Pro: the shape cannot be mistaken for an answer; consistent with Stage 1. Con: refuses even where a reconstruction exists, for example a consolidation built on a pre-horizon base text.
- **B. Answer, flagged** heuristic with the reason. Pro: gives the user something. Con: a calling agent may drop the flag; this is the confident wrong answer the project exists to remove (`docs/GLOSSARY.md`, *temporal misgrounding*).
- **C. Refuse by default; answer flagged only when the client asks for it explicitly.** Pro: honest default with an escape for researchers. Con: a new input parameter, which is an MCP output contract change (`CONTRIBUTING.md:8`).

*Recommendation:* A for v0; revisit C after Stage 4 shows whether pre-horizon reconstructions are useful. Either way the change to tool output goes through issues #107 and #111.

### Point 8. Coverage

Forced: each extracted act reports the units extracted against the units the source declares, so a silent loss is caught. The re-measurable definition of *verification coverage* belongs to issue #105, which moves it out of `docs/GLOSSARY.md` §4.

#### D11. A source that declares no count (open decision)

Raster PDFs declare nothing; an HTML page may carry no table of contents.

- **A. `coverage: not_measured`.** Pro: honest. Con: the loss the UK test found would go unnoticed for such sources.
- **B. A count derived from the official artifact by a second, independent method** (a table of contents, the sequence of article headings), labelled with that method. Pro: catches most losses. Con: two methods can share a blind spot; it must never be presented as the source's own count.
- **C. Refuse to extract.** Con: blocks most of today's Russian sources.

*Recommendation:* A by default, B allowed when the method is declared. A constant maintained by the project is never a declared count: `KNOWN_ARTICLE_COUNTS` (`scripts/import/import_base_code.py:296-301`, "approximate minimum counts") is a sanity threshold, not coverage.

### Point 9. What stays national

Forced (`docs/GLOSSARY.md:77`): the document model, act types, amendment shapes, labels, locale, editorial-note patterns (issue #111) and the full-text configuration (issue #110) are national. Shared: the declaration (identity, sources, licence, horizon, profiles), the record fields of issue #105, the artifact states, the refusal rules, coverage reporting, and the conformance checks below. A shared MCP tool reads national data only through the country's configuration.

### Point 10. Mapping to the current code

#### D12. What happens to the base classes (open decision)

- **A. Keep `BaseScraper`, `BaseParser` and `DocumentSync` and extend them.** Pro: no rename. Con: their shape is not the contract: `RawDocument` holds bytes with no URI form, time or status (`scripts/country_modules/base/scraper.py:14`); `verify_document` compares a fresh download with a hash (`scripts/country_modules/base/scraper.py:106`), which proves nothing about the stored claim; `DocumentManifest` maps an identifier to one hash (`scripts/country_modules/base/sync.py:24`), the single arrow issue #105 says is not enough; both ABCs fix alpha-3 (`scripts/country_modules/base/scraper.py:36`, `scripts/country_modules/base/parser.py:24`).
- **B. Replace all three at once** with a new contract module (declaration, fetch through the shared layer, extract, records). Pro: one clean interface. Con: the four `BaseScraper` subclasses must be rewritten before anything else moves.
- **C. New contract module; delete `BaseParser` (no subclass) and `DocumentSync` with `PostgreSQLSync` (no caller); keep `BaseScraper` only for the four legacy scrapers, each listed as a tracked exception in the conformance suite until migrated.** Pro: the Russian publication path moves first, where the data is; nothing unused survives. Con: two interfaces live side by side for a while.

*Recommendation:* C. `DocumentSync` is a storage interface, not a source adapter; if a storage abstraction is needed later it belongs to the data pack loader of [issue #112](https://github.com/mikhashev/law7/issues/112).

**How `PravoApiClient` and `PravoContentParser` would satisfy the contract.** `PravoApiClient` becomes the fetch half of the Russian publication source: it builds request URIs and parses listings, but its requests go through the shared fetch layer (D7), so every response is recorded as bytes before it is parsed. `PravoContentParser` becomes the extract half: it reads a captured artifact, not a database row, carries a pinned `extractor_id@version`, and declares its heuristic steps (D8). The gaps are listed as follow-up tasks below.

## Decision

Not taken. The maintainer decides D1-D12. The recommended set, for convenience:

| Decision | Recommended option |
|---|---|
| D1 One file or several | A, one ADR for v0 |
| D2 Country identifier | A, ISO 3166-1 alpha-2 uppercase |
| D3 Unit of declaration | B, per official source (`source_id`) |
| D4 Source without identifiers | B, exact request URI; synthesised identifiers forbidden |
| D5 Licence form | A with (ii): SPDX or `LicenseRef-`, statement captured; statutory exemption cited as an act |
| D6 Horizon granularity | B, per source and artifact type, available and signed separately |
| D7 Who fills fields | B, shared fetch layer and pipeline; adapter fills the source-specific fields |
| D8 Who assigns the state | B, derived by the pipeline; adapter declares step kinds |
| D9 Signature profile name | B, `official_signature` with `signature_form` |
| D10 Before the horizon | A, refuse with its own reason |
| D11 No declared count | A, `not_measured`; B allowed with a declared method |
| D12 Base classes | C, new contract module; delete the unused classes; legacy scrapers as tracked exceptions |

**Still open after these decisions:** the final names and definitions of field groups 5, 7 and 8 (issue #105); whether Russia declares `official_pit` for any period (follow-up task F11).

### Conformance checks issue #109 must implement

All run offline on committed fixtures, parametrised over every registered adapter. Raw official responses live under `fixtures/official/` (`docs/SCOPE.md:47`); signatures in fixtures are synthetic.

| # | Check | Fails when |
|---|---|---|
| C1 | Declaration | Country identifier not in the agreed format; adapter `id@version` missing; a source without `source_id`, `data_license` with its link, compilation terms (or "none found" with a date), horizon with its measurement frame, or profiles. |
| C2 | Official sources | A declared or requested host is not one of the source's declared official hosts, or is on the refused list of `scripts/tools/git-hooks/config.toml` (`[sources] refuse_hosts`). |
| C3 | Identity | A `source_doc_id` is not found in the fixture's source bytes or request URI (it was synthesised). |
| C4 | Official bytes untouched | The recorded `source_sha256` differs from the sha256 of the fixture file as stored. |
| C5 | Determinism | Extracting the same fixture twice gives different bytes or a different derived hash under `lf-utf8-nobom-v1`; CRLF and BOM variants of a derived input give different bytes. |
| C6 | Pinned extractor and states | A derived record lacks `extractor_id@version` or its input artifact and is not heuristic; a record with a heuristic step is not heuristic. |
| C7 | Record completeness | A field required by the issue #105 schema is missing (activated when that schema exists). |
| C8 | Horizon | A request for a date before the horizon is answered; an artifact dated before `available_from` is labelled anchored. |
| C9 | `official_pit` | A fixture whose served version date differs from the requested date records the requested date; a superseded fixture does not report supersession. |
| C10 | Signature profile | A 404 fixture is not "not served"; a 5xx or timeout fixture produces a signature check; two fixtures with the same identifier prefix and different outcomes get the same status. |
| C11 | Coverage | A fixture with deliberately dropped units passes; a source with no declared count reports anything but `not_measured` without a declared method. |
| C12 | Refusal | For a source with neither `official_pit` nor a consolidation, a dated request returns text. |
| C13 | Personal data | A record or fixture carries a certificate field outside the allowlist of `docs/SCOPE.md:94-103`, or signature bytes. |

### Follow-up tasks for the Russian adapter

Gaps against the contract as recommended, read at commit `833b53f`. Each becomes a tracked exception in the conformance suite until fixed.

| # | Gap | Where |
|---|---|---|
| F1 | API responses are parsed and the bytes discarded; no URI form, time, status or hash is recorded. | `scripts/country_modules/russia/scrapers/pravo_api_client.py:80-83` |
| F2 | A failed request and a missing document both become `None`, so "failed" and "not served" cannot be told apart. | `scripts/country_modules/russia/scrapers/pravo_api_client.py:276-279`; `scripts/country_modules/russia/parsers/html_parser.py:240-255` |
| F3 | The content path renders the page in a browser and repairs its encoding by trial; the rendered DOM is not the bytes served, so its text can only be heuristic. It is on by default. | `scripts/country_modules/russia/parsers/html_parser.py:362-387`, `:421`; `scripts/country_modules/russia/sync/content_sync.py:104`, `:121` |
| F4 | Content is extracted from our own database rows, not from a captured source response, so the input can never be anchored. | `scripts/country_modules/russia/sync/content_sync.py:327-345` |
| F5 | The text hash is MD5 of the text with no canonical bytes rule and no extractor version. | `scripts/country_modules/russia/parsers/html_parser.py:412-416` |
| F6 | The content upsert writes no provenance columns; the migration 013 trigger then clears them, so a writer must follow the two-statement pattern of ADR 0001. | `scripts/country_modules/russia/sync/content_sync.py:207-235`; ADR 0001, *Consequences* |
| F7 | Country identifiers are hardcoded as alpha-3. | `scripts/country_modules/russia/scrapers/pravo_api_client.py:40-42`; `scripts/country_modules/russia/parsers/html_parser.py:57-59`; `scripts/country_modules/registry.py:44-47` |
| F8 | The registry is dead code with class paths that may not import (issue #109). | `scripts/country_modules/registry.py:49-50` |
| F9 | No `data_license` is recorded for publication.pravo.gov.ru or kremlin.ru, and the act on the copyright status of official texts is not cited. Not checked for this draft. | none yet |
| F10 | The horizon of `docs/SCOPE.md:31-41` exists only as prose ("~2012"); it must become a declaration per source and artifact type, with `signed_from: none_observed` for sampled federal documents. | `docs/SCOPE.md:31-41` |
| F11 | Whether the official consolidated channel (changes from 01.07.2022, read from the portal's wording on 2026-09-14) qualifies as `official_pit` is unmeasured. Until measured, Russia declares no `official_pit`. | `docs/GLOSSARY.md:51-58`; `docs/ROADMAP.md:62` |
| F12 | The code importer captures no input page, writes an empty `text_hash`, records no extractor version, and checks its result against project-made constants rather than a source-declared count. | `scripts/import/import_base_code.py:296-301`, `:1284` |
| F13 | Legacy scrapers synthesise identifiers from URL hashes, and `verify_document` re-downloads and compares rather than checking a stored claim; in `CourtScraper` the download is not implemented, so the check cannot succeed. | `scripts/country_modules/russia/scrapers/court_scraper.py:268`, `:294-307`, `:582`; `scripts/country_modules/russia/scrapers/ministry_scraper.py:1066`; `scripts/country_modules/russia/scrapers/sudrf_scraper.py:529`, `:552` |
| F14 | `get-article-version` has no horizon reason; MCP answers carry no artifact state (issue #107). | `src/tools/get-article-version.ts:465-480` |

## Consequences

- Easier: a country proposal can be judged against a fixed list (C1-C13) before any review; the UK pilot has a concrete target.
- Easier: the error-prone parts (retries, hashing, the attempts log, state derivation) are written once and shared.
- Easier: every claim a tool makes about a non-Russian text can be traced to a source, a licence statement and a horizon.
- Harder: today's Russian publication path conforms to almost nothing (F1-F14); it becomes a list of tracked exceptions before it becomes a conforming adapter.
- Harder: per-source declarations (D3) make the identity key three parts wide, which issue #110 must reflect.
- Given up (with D10 A): dated answers before the horizon, even where a reconstruction exists.
- Not covered: the manifest's signing and its record schema (issue #105), the pack format (issue #112), the rendering of tool output (issue #111).

## Confirmation

The contract's second test is issue #113. Reopen (supersede) this ADR if the UK pilot shows any of the following:

- **A field the contract lacks.** The UK adapter needs a field or a profile not named here to pass `verify.py`. One case is enough.
- **A check that does not catch the known failures.** C9 or C11, pointed at the third-party corpus's files as a negative control, does not flag `ukpga-2021-6` and `ukpga-2018-17` or the files whose two date fields disagree (issue #113, *Done when*).
- **A horizon that does not fit.** The UK horizon cannot be expressed as D6 recommends.
- **A shared part that turned out national.** Any change to the shared fetch layer or state derivation that only the UK needs.

## References

- [Issue #108](https://github.com/mikhashev/law7/issues/108): this contract. [Issue #120](https://github.com/mikhashev/law7/issues/120): the epic and the 2026-12-17 decision.
- [Issue #101](https://github.com/mikhashev/law7/issues/101) (canonical bytes rule), [issue #102](https://github.com/mikhashev/law7/issues/102) (artifact states), [issue #105](https://github.com/mikhashev/law7/issues/105) (manifest), [issue #107](https://github.com/mikhashev/law7/issues/107) (provenance in `get-law`), [issue #109](https://github.com/mikhashev/law7/issues/109) (kit and conformance suite), [issue #110](https://github.com/mikhashev/law7/issues/110) (schema), [issue #111](https://github.com/mikhashev/law7/issues/111) (rendering), [issue #112](https://github.com/mikhashev/law7/issues/112) (data pack), [issue #113](https://github.com/mikhashev/law7/issues/113) (UK pilot).
- ADR [0001](0001-provenance-storage.md): provenance storage.
- `docs/SCOPE.md` sections 1.1-1.4 and 2.1; `docs/GLOSSARY.md`; `docs/ROADMAP.md` Stage 6; `CONTRIBUTING.md`, *Official Sources*.
- legislation.gov.uk URI scheme, read 2026-12-18: <https://www.legislation.gov.uk/developer/uris>
- RFC 7089, Memento: <https://www.rfc-editor.org/rfc/rfc7089>
- SPDX License List, OGL-UK-3.0: <https://spdx.org/licenses/OGL-UK-3.0.html>; SPDX 2.3.1, clause 10.1: <https://spdx.github.io/spdx-spec/v2.3.1/other-licensing-information-detected/>
- Frictionless Data Package: <https://specs.frictionlessdata.io/data-package/>
- Airbyte protocol: <https://docs.airbyte.com/understanding-airbyte/airbyte-protocol>
- W3C PROV-O: <https://www.w3.org/TR/prov-o/>
