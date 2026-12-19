---
status: accepted  # proposed | accepted | superseded
date: 2026-12-18  # the date the decision was accepted (kept when it is later superseded)
deciders: mikhashev  # the maintainer who accepts it; left empty while proposed
superseded_by:  # NNNN-short-title.md of the replacing ADR, when superseded
---

# 0002. Source adapter contract v0

## Context

[Issue #108](https://github.com/mikhashev/law7/issues/108) asks for the contract every country adapter must obey: identity, licence, anchor horizon, record fields, artifact states, profiles, refusals, coverage, what stays national, and how today's Russian code maps onto it. Stage 6 item 2 of the roadmap asks for the same interface "including per-adapter `anchor_horizon`", based on Russia and the UK verification experience (`docs/ROADMAP.md:86`). The maintainers decided on 2026-12-17 that this contract is one of the gates before contributor-built country adapters are accepted (epic [issue #120](https://github.com/mikhashev/law7/issues/120), gate (b); `docs/ROADMAP.md:117`). It is tested by two adapters: Russia, and a UK pilot run by the maintainers ([issue #113](https://github.com/mikhashev/law7/issues/113)).

The proposal laid out twelve open points (D1-D12), each with options and a recommendation. On 2026-12-18 the maintainer accepted the recommended option of every point, with the refinements of review that are written into the *Decision* section. Points that depend on the manifest record fields of [issue #105](https://github.com/mikhashev/law7/issues/105) were never decided here and stay open (*Decision*, *Still open*).

**Frame of the line references.** Code, schema and documentation lines are cited at `c07e744` (`main`, 2026-12-18), except `docs/GLOSSARY.md`, which this ADR changes and which is cited as changed here. Between `833b53f`, where the proposal was first read, and `c07e744`, only `README.md` and `docs/DATA_PIPELINE.md` changed, and neither is cited by line.

**What exists today** (read with `git grep`):

- `scripts/country_modules/base/` defines `BaseScraper` (`scripts/country_modules/base/scraper.py:24`), `BaseParser` (`scripts/country_modules/base/parser.py:12`) and `DocumentSync` (`scripts/country_modules/base/sync.py:37`). None of them mentions provenance, licence, anchor horizon, version keys or refusals.
- The two classes that feed `documents` and `document_content` implement none of them: `PravoApiClient` (`scripts/country_modules/russia/scrapers/pravo_api_client.py:24`) and `PravoContentParser` (`scripts/country_modules/russia/parsers/html_parser.py:41`) are plain classes.
- One correction to the issue text: `BaseScraper` does have Russian subclasses. `git grep -n "(BaseScraper)" -- scripts/country_modules` finds four: `CourtScraper`, `MinistryScraper`, `RegionalScraper` and `SudrfScraper`. They feed court decisions, interpretations and the (empty) regional tables, not the publication corpus.
- `BaseParser` has no subclass (`git grep -n "(BaseParser)"` finds none). `DocumentSync` has one implementation, `PostgreSQLSync` (`scripts/sync/postgres_sync.py:29`), and `git grep -n "PostgreSQLSync"` finds no caller outside its own file and a docstring.
- `scripts/country_modules/registry.py` is imported by nothing; its class paths omit the `scripts.` prefix (`scripts/country_modules/registry.py:49-50`). This is the subject of [issue #109](https://github.com/mikhashev/law7/issues/109).
- The provenance storage exists and is empty: `source_artifacts`, `source_retrievals` and `signature_checks`, plus the provenance columns of `document_content` (ADR [0001](0001-provenance-storage.md); `docs/SCOPE.md:20`).

**What the UK test showed.** A 2026-09 verification test of a third-party UK corpus (legalize-uk) against legislation.gov.uk, cited by its numbers as recorded in the public texts of issues #105 and #113: point-in-time text matched the official text byte for byte in 0 of 50 sampled acts; two acts lost about 88% of their official text elements while their front-matter counts looked right; 5 of 50 dated requests returned a different version date than requested; 25 of 189 files carried two conflicting date fields; 8 of 50 records were already superseded but looked current; only the as-enacted XML and the as-published PDF were practically immutable at the source.

**Numbering.** On 2026-12-18 the only ADR on `main` was 0001, so this one is 0002. The manifest ADR of issue #105 takes the next free number when it is accepted.

**One file or several.** `docs/adr/README.md` asks for one decision per file. Issue #108 asks for one document because the ten points are only useful together and are tested together by issue #113. This ADR keeps one file and lists the sub-decisions explicitly; see D1.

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
- **Airbyte protocol** (read 2026-12-18, <https://docs.airbyte.com/understanding-airbyte/airbyte-protocol>): a source connector implements `spec`, `check`, `discover` and `read`, and emits record and state messages. We take the split between a static declaration (what the connector is) and the records it emits. A record carries its stream, its data, `emitted_at` and, since protocol v0.6.0, a `meta` object for per-record lineage and changes; it carries no hash of the bytes received, no record of the request that produced it, and no licence. Those are the parts this contract adds.
- **W3C PROV-O** (<https://www.w3.org/TR/prov-o/>), already used by ADR 0001: an entity derived from another by an activity of a software agent. The artifact states below are a statement about such a chain.

## What was already decided

These parts of the contract are forced by earlier decisions. They were not open.

| Contract rule | Forced by |
|---|---|
| Legal data, and anything that decides how it is stored (numbers, boundaries, dates), comes only from the jurisdiction's official sources, never from a commercial or aggregator copy; what official data cannot settle is kept as published and reported. The contract carries this rule. | `AGENTS.md` (Rules, official sources); `CONTRIBUTING.md:45-48`; `docs/GLOSSARY.md:93` |
| Every stored object is in one of three states: anchored (available or signed), reproducible, heuristic. The weakest link decides; an object is never relabelled in place. | `docs/SCOPE.md:52-62`; `docs/GLOSSARY.md:82-85`; issue #102 |
| Official bytes are hashed exactly as received and never normalised. Derived text is hashed after the canonical bytes rule `lf-utf8-nobom-v1`, with the rule's identifier stored next to the hash. | `docs/SCOPE.md:43-48`; `docs/GLOSSARY.md:86`; issue #101 |
| An anchored claim is the hash together with `retrieved_at` and the exact request URI. | `docs/SCOPE.md:58`; ADR 0001, decision driver 1 |
| Derived text is reproducible only with a recorded input artifact and a pinned `extractor_id@version`; otherwise it is heuristic, reason *unverified derived text*. | `docs/SCOPE.md:59-62` |
| Retrievals, artifacts and signature checks are recorded in `source_retrievals`, `source_artifacts` and `signature_checks`. "Not measured", "not served (404)" and "failed" are three different answers. | ADR 0001, *Decision* (the three tables); ADR 0001, decision driver 3 (`docs/adr/0001-provenance-storage.md:32`) and *Consequences* (`docs/adr/0001-provenance-storage.md:94`); `docs/SCOPE.md:82-83` |
| Signature status is recorded per document and never inferred from an identifier pattern. | `docs/SCOPE.md:20`; `docs/SCOPE.md:68` |
| The anchor horizon is a property of each adapter; *available* and *signed* are stated separately. | `docs/SCOPE.md:31-41`; `docs/GLOSSARY.md:81` (property of the adapter); `docs/GLOSSARY.md:82` and `docs/GLOSSARY.md:85` (the available / signed split) |
| Personal identifiers the law does not require to be published stay out of git, fixtures, manifests, public backups and logs; certificate fields are kept by allowlist; signature bytes are not stored in the database. | `AGENTS.md` (Rules, personal data); `docs/SCOPE.md:94-105`; `CONTRIBUTING.md:134` |
| A tool that cannot answer a dated question refuses, with a shape that cannot be mistaken for an answer. | `docs/ROADMAP.md:19`; `src/tools/get-article-version.ts:198-205` |
| `data_license` is mandatory, with a link to where the source states it; an adapter without a stated licence is not accepted. | Issue #108, *What to do*, point 2; `.github/ISSUE_TEMPLATE/country_proposal.md:80-83` |
| The document model, act types and amendment shapes stay national; only the verification protocol is shared. | `docs/GLOSSARY.md:77` |
| An adapter version is written `id@version`, as the existing tools are (`law7.capture_sample@0.1.0`, `law7.verify_sig@0.1.0`). | `docs/SCOPE.md:121`; `docs/SCOPE.md:171` |

## Options

Each point of issue #108 is taken in turn. Where it had more than one workable answer, the options are kept here with their pros and cons as the record of what was considered. The chosen option of each point is marked **(chosen)**; the others are marked *(not chosen)*. The *Decision* section states each choice and its refinements.

### D1. One ADR or several

- **A (chosen). One ADR, contract v0, with the sub-decisions listed.** Pro: the pieces are tested together by issue #113 and are useless apart. Con: bends the one-decision rule; a later change to one point supersedes the whole file.
- *B (not chosen).* **Split into a small set** (identity and licence; horizon, states and profiles; refusals and coverage; code mapping). Pro: follows the rule. Con: four reviews for one contract, and cross-references between files that are each incomplete alone.

### Point 1. Identity

Every record names its country, its adapter, its official source and the source's own document identifier.

#### D2. Country identifier format (shared with issue #110)

- **A (chosen). ISO 3166-1 alpha-2, uppercase** (`RU`, `GB`). Pro: `query-laws` already rejects anything that is not two ASCII letters (`docs/SCOPE.md:25`); `countries.code` is `VARCHAR(2)` (`docker/postgres/init.sql:14`); issue #113 already writes `country_code: "GB"`. Con: the Python registry and both Russian classes use alpha-3 today and must change (`scripts/country_modules/registry.py:44-47`, `scripts/country_modules/russia/scrapers/pravo_api_client.py:40-42`); the stored value is lowercase today (*Decision*, D2).
- *B (not chosen).* **ISO 3166-1 alpha-3** (`RUS`, `GBR`). Pro: matches the Python code as written. Con: contradicts the schema and the MCP input; every tool call would need a mapping.
- *C (not chosen).* **Both, alpha-2 canonical and alpha-3 as a display alias.** Pro: no code reads wrong. Con: two identifiers for one thing is the drift issue #110 exists to remove.

#### D3. Unit of declaration: the adapter or each official source

The Russian adapter already reads several official sources: publication.pravo.gov.ru for publications, kremlin.ru for the code texts (`scripts/import/import_base_code.py:5-6`), and court and ministry sites. They differ in licence terms, horizon and signatures.

- *A (not chosen).* **One declaration per adapter** (as the roadmap words it: "per-adapter `anchor_horizon`"). Pro: simplest. Con: one horizon and one licence for sources that have different ones; the codes predate the publication portal (`docs/SCOPE.md:18`, `docs/SCOPE.md:33`), so a single horizon would be wrong for one source or the other.
- **B (chosen). The adapter declares one or more official sources, each with its own `source_id`, `data_license`, horizon and profiles.** Pro: each claim is true of the thing it describes; two sources of one country may reuse the same identifier string, which is the collision issue #110 sets out to prevent between countries. Con: one more identifier; the record key becomes (country, `source_id`, `source_doc_id`) rather than the (country, `source_doc_id`) proposed in issue #110.

#### D4. A source without its own document identifier

`source_doc_id` is the source's own identifier, for example `eo_number` on publication.pravo.gov.ru. Some sources have none.

- *A (not chosen).* **Refuse the document.** Pro: no invented identity. Con: excludes sources whose pages are official but unnumbered.
- **B (chosen). Use the exact request URI as the identifier, marked as a URI.** Pro: it is something the source itself served, and a stranger can resolve it. Con: a source that changes its URL scheme changes the identifier; the change is visible, not silent.
- *C (not chosen, and forbidden).* **Synthesise an identifier** (a hash of the URL or of the text). Pro: always available. Con: not the source's identifier; a stranger cannot resolve it; a truncated hash can collide. Russian scrapers do this today (`scripts/country_modules/russia/scrapers/court_scraper.py:582`, `scripts/country_modules/russia/scrapers/ministry_scraper.py:1066`, `scripts/country_modules/russia/scrapers/sudrf_scraper.py:529`).

### Point 2. Licence

Forced: `data_license` is mandatory, with a link to where the source states it (table above). Also recorded: the terms on the compilation itself (database or sui generis rights, terms of service, rate limits, bulk-download restrictions), or "none found" with the date of the check.

#### D5. Form of `data_license`, and a statutory exclusion from copyright

- **A (chosen). An SPDX identifier (or a `LicenseRef-` identifier), the URL of the source's statement, and that statement page captured as an anchored artifact** (hash, `retrieved_at`, URI). Pro: machine-checkable; the claim "the source said so on that date" can be re-proved. Con: one more capture per source.
- *B (not chosen).* **Free text and a URL.** Pro: easy for a contributor. Con: not checkable; a URL alone does not say what the page said when we read it.

A second question inside D5: some jurisdictions publish no licence because their law excludes official texts from copyright.

- *(i) (not chosen).* **Only a licence stated by the source counts.** Con: rejects such jurisdictions although their texts are free to reuse.
- **(ii) (chosen). A statutory exclusion counts, cited as an act**, with the source's own terms recorded separately. Con: the adapter author must cite law correctly; review must check it.

### Point 3. Anchor horizon

Forced: the horizon is per adapter (refined by D3 to per source), *available* and *signed* are stated separately, and below the horizon the adapter never claims *anchored* (`docs/SCOPE.md:31-41`). The horizon is a measurement, so it carries its frame (`docs/SCOPE.md:121`): the date of the probe, the method or tool with its version, and what was sampled.

#### D6. Granularity of `anchor_horizon`

- *A (not chosen).* **One date per adapter.** Pro: simplest. Con: wrong for Russia (signed is served for sampled regional documents and not for sampled federal ones: the prose at `docs/SCOPE.md:33`, the table at `docs/SCOPE.md:37-39`) and for the UK (enacted and revised text start at different dates, see *Prior art*).
- **B (chosen). Per source and per artifact type, with `available_from` and `signed_from` separately.** `signed_from` may be `none_observed`. An approximate horizon is declared at the later, conservative date. Pro: matches both measured cases. Con: a small table per source instead of one date.
- *C (not chosen).* **As B, plus rows per class of act** (for example federal and regional). Pro: records the Russian split exactly. Con: invites inferring a document's status from its class, which `docs/SCOPE.md:173` forbids (the class orders the capture and is never used to infer a signature status).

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
| 8 | `coverage` | no | manifest ADR (open); *verification coverage* is still in `docs/GLOSSARY.md` §4 (`docs/GLOSSARY.md:128`) |

One distinction the manifest ADR must keep: `source_artifacts.superseded_by` (ADR 0001) means *the source replaced the bytes* behind a URI. Field 7 means *a newer legal version of the text exists*. They are different events and must not share a field.

#### D7. Who fills which field

- *A (not chosen).* **The adapter fills every field.** Pro: one place to read. Con: each adapter re-implements hashing, retries and the attempts log, and each can get "not served" versus "failed" wrong.
- **B (chosen). A shared fetch layer fills groups 1-3** (it makes the request, records every attempt, hashes the bytes as received); **the shared pipeline fills 4 and 6** (it runs the pinned extractor and applies the canonical bytes rule); **the adapter fills 5, 7 and 8 and the semantic part of 1** (which URI form to request, which `artifact_type` it is), because only the adapter knows the source. Pro: the error-prone parts are written once; `scripts/tools/provenance/capture_sample.py` (`Fetcher`, line 445) already does groups 1-3 for Russia. Con: the fetch layer must be generalised out of a sampling tool.

### Point 5. Artifact states

Forced (table above): every output object has a state; official bytes are hashed as received and, where kept, kept unaltered (ADR 0001 lets bytes be hash-only, `bytes_uri` NULL); derived text follows the canonical bytes rule; each extractor has a pinned version.

#### D8. Who assigns the state

- *A (not chosen).* **The adapter declares the state of each output.** Pro: explicit. Con: an adapter can declare *reproducible* for text whose input was never captured; the check would then have to re-derive the chain anyway.
- **B (chosen). The pipeline derives the state from the recorded chain** (input artifact present and anchored, extractor version recorded, no heuristic step); **the adapter declares only the kind of each step** it runs: deterministic, or heuristic (OCR, rendering in a browser, manual correction). Pro: "the weakest link decides" becomes a computation, not a promise; an adapter can lower a state, never raise it. Con: every step must be declared.

### Point 6. Adapter profiles

Each official source of an adapter (D3) may declare zero, one or both profiles.

- **`official_pit`**: the state publishes versions of the text at a date. The adapter maps each point-in-time request to the version the source actually served, recorded as `version_key` with its `version_key_source` (field group 5), never as the requested date (legislation.gov.uk redirects early dates to its base version; *Prior art*). It reports supersession (field group 7).
- **`official_signature`** (name decided in D9): the source serves signatures over its artifacts. The adapter fetches them per document and records the outcome per document in `signature_checks`, never inferred from identifiers (table above). Declaring the profile says the source *can* serve signatures; it says nothing about any one document.

#### D9. Name of the signature profile

Issue #108 and the country proposal template call it `signature_served` (`.github/ISSUE_TEMPLATE/country_proposal.md:139`; the template says the names "may change", lines 22-24). But `signature_served` is already a column with another meaning: a per-document boolean, true when the source answered the signature request with HTTP 200 and a complete body (`docker/postgres/init.sql:563`; `docs/SCOPE.md:82-83`).

- *A (not chosen).* **Keep `signature_served`.** Pro: matches the issue and the template. Con: one word for a source property and a per-document measurement; "the source is `signature_served`" would read as "this document's signature was served".
- **B (chosen). `official_signature`, with `signature_form`** (`detached` or `embedded`). Pro: no collision; covers embedded signatures, which the template already asks about (line 100); pairs with `official_pit`. Con: the template and issue texts change.

### Point 7. Refusal behaviour

Forced: if a source has neither `official_pit` nor a consolidation of our own, `get-article-version` for a date refuses, as it does today for Russia (`history_available: false`, `src/tools/get-article-version.ts:239`). Today the refusal is triggered when no stored version on or before the date is linked to an applied amendment (`src/tools/get-article-version.ts:465-480`); no code knows a horizon yet. An answer for a date is allowed only from an official point-in-time version (`official_pit`) or from a reproducible consolidated version.

#### D10. A date before the anchor horizon

Issue #108 says "refused or flagged, never answered from the current text".

- **A (chosen). Refuse**, with its own reason next to `history_available: false`. Pro: the shape cannot be mistaken for an answer; consistent with Stage 1. Con: refuses even where a reconstruction exists, for example a consolidation built on a pre-horizon base text.
- *B (not chosen).* **Answer, flagged** heuristic with the reason. Pro: gives the user something. Con: a calling agent may drop the flag; this is the confident wrong answer the project exists to remove (`docs/GLOSSARY.md`, *temporal misgrounding*).
- *C (not chosen for v0).* **Refuse by default; answer flagged only when the client asks for it explicitly.** Pro: honest default with an escape for researchers. Con: a new input parameter, which is an MCP output contract change (`CONTRIBUTING.md:8`). It may be revisited after Stage 4 shows whether pre-horizon reconstructions are useful.

### Point 8. Coverage

Forced: each extracted act reports the units extracted against the units the source declares, so a silent loss is caught. The re-measurable definition of *verification coverage* belongs to issue #105, which moves it out of `docs/GLOSSARY.md` §4.

#### D11. A source that declares no count

Raster PDFs declare nothing; an HTML page may carry no table of contents.

- **A (chosen, the default). `coverage: not_measured`.** Pro: honest. Con: the loss the UK test found would go unnoticed for such sources.
- **B (chosen, allowed when the method is declared). A count derived from the official artifact by a second, independent method** (a table of contents, the sequence of article headings), labelled with that method. Pro: catches most losses. Con: two methods can share a blind spot; it must never be presented as the source's own count.
- *C (not chosen).* **Refuse to extract.** Con: blocks most of today's Russian sources.

### Point 9. What stays national

Forced (`docs/GLOSSARY.md:77`): the document model, act types, amendment shapes, labels, locale, editorial-note patterns (issue #111) and the full-text configuration (issue #110) are national. Shared: the declaration (identity, sources, licence, horizon, profiles), the record fields of issue #105, the artifact states, the refusal rules, coverage reporting, and the conformance checks below. A shared MCP tool reads national data only through the country's configuration.

### Point 10. Mapping to the current code

#### D12. What happens to the base classes

- *A (not chosen).* **Keep `BaseScraper`, `BaseParser` and `DocumentSync` and extend them.** Pro: no rename. Con: their shape is not the contract: `RawDocument` holds a `url` and the bytes, but no retrieval time, no HTTP status and nothing that says the `url` is the exact form requested (`scripts/country_modules/base/scraper.py:13-21`); `verify_document` compares a fresh download with a hash (`scripts/country_modules/base/scraper.py:106`), which proves nothing about the stored claim; `DocumentManifest` maps an identifier to one hash (`scripts/country_modules/base/sync.py:24`), the single arrow issue #105 says is not enough; both ABCs fix alpha-3 (`scripts/country_modules/base/scraper.py:36`, `scripts/country_modules/base/parser.py:24`).
- *B (not chosen).* **Replace all three at once** with a new contract module (declaration, fetch through the shared layer, extract, records). Pro: one clean interface. Con: the four `BaseScraper` subclasses must be rewritten before anything else moves.
- **C (chosen). New contract module; delete `BaseParser` (no subclass) and `DocumentSync` with `PostgreSQLSync` (no caller); keep `BaseScraper` only for the four legacy scrapers, each listed as a tracked exception in the conformance suite until migrated.** Pro: the Russian publication path moves first, where the data is; nothing unused survives. Con: two interfaces live side by side for a while.

## Decision

The maintainer accepted, on 2026-12-18, the option marked *chosen* for every point D1-D12, with the refinements below. Together they are the source adapter contract v0.

| Decision | Chosen option |
|---|---|
| D1 One file or several | A, one ADR for v0 |
| D2 Country identifier | A, ISO 3166-1 alpha-2 uppercase |
| D3 Unit of declaration | B, per official source (`source_id`) |
| D4 Source without identifiers | B, exact request URI; synthesised identifiers (C) forbidden |
| D5 Licence form | A with (ii): SPDX or `LicenseRef-`, statement captured; a statutory exclusion cited as an act |
| D6 Horizon granularity | B, per source and artifact type, available and signed separately |
| D7 Who fills fields | B, shared fetch layer and pipeline; adapter fills the source-specific fields |
| D8 Who assigns the state | B, derived by the pipeline; adapter declares step kinds |
| D9 Signature profile name | B, `official_signature` with `signature_form` |
| D10 Before the horizon | A, refuse with its own reason |
| D11 No declared count | A, `not_measured`, by default; B allowed with a declared method |
| D12 Base classes | C, new contract module; delete the unused classes; legacy scrapers as tracked exceptions |

**D1. One ADR.** The contract is one file, v0. The UK pilot is expected to change several points at once (issue #113, *What to do* step 4), so it is followed by one v1 that supersedes this file as a whole, not by partial supersessions.

**D2. ISO 3166-1 alpha-2, uppercase.** Every declaration and every record an adapter emits names its country as two uppercase ASCII letters (`RU`, `GB`). Sub-national jurisdictions are not countries in v0: a regional source of a country is a *source* of that country's adapter (D3). Today `countries.code` is stored lowercase (`docker/postgres/init.sql:314`, `'ru'`), the MCP input schema accepts either case (`src/tools/schema-utils.ts:43`), and `listCountryCodes` upper-cases what it reads (`src/db/postgres.ts:272-275`). Uppercase therefore means normalising the stored value; that change belongs to issue #110, together with the alpha-3 identifiers of the Python code (F7).

**D3. One declaration per official source.** An adapter declares one or more official sources, each with its own `source_id`, `data_license`, horizon (D6) and profiles (D9). (country, `source_id`, `source_doc_id`) is the key of a record of *one official source*. It is not a rule that one act appears in one source only: the same act may be served by two official sources of a country, for example as a publication and as a consolidated text, and each source then has its own record under its own key. Linking such records to one act is national (Point 9). Effect on issue #110: the schema keys source records by three parts, and the act a record belongs to is a separate, national link, not a uniqueness constraint on the source key.

**D4. The exact request URI where a source has no identifier.** A source that gives a document no identifier of its own is identified by the exact request URI, marked as a URI. An identifier synthesised by the adapter (a hash of the URL or of the text) is forbidden; the legacy scrapers that do it are tracked exceptions (F13).

**D5. An SPDX or `LicenseRef-` identifier, the statement captured; a statutory exclusion counts.** `data_license` is an SPDX identifier, or a `LicenseRef-` identifier for a licence not on the SPDX list, together with the link to where it is stated and that statement captured as an anchored artifact (hash, `retrieved_at`, exact request URI). The value is a claim about what the source or the law states, never legal advice.

When a source states no licence and the adapter relies on a statutory exclusion of official texts from copyright (option (ii)):

- `data_license` is the `LicenseRef-` identifier `LicenseRef-<country>-statutory-exclusion`, with `<country>` the code of D2. The identifier is the project's label for a legal fact, not a licence the source grants; which provision it rests on is said by the link below, not by the identifier.
- The link that satisfies C1 is the **official publication of the provision of the act** that sets the exclusion, cited in the citation form of the state (type, date, number, title; `docs/GLOSSARY.md:14`, spelled out in §5 at `docs/GLOSSARY.md:144-149`), with the article (and the part, where the article has parts) added. The article is an addition to that form: §5 requires an article only for the Constitution and the codes, and this contract requires it for every exclusion, because the exclusion is one provision, not the whole act. The page is captured as an anchored artifact like a licence statement. A commercial or aggregator copy of the act is never the link (*What was already decided*, first row).
- The terms on the compilation (database or sui generis rights, terms of service, rate limits, bulk-download restrictions) are recorded separately, or "none found" with the date of the check. A statutory exclusion of the texts says nothing about them.

For Russia, neither the portal's terms nor the act are checked here; that is follow-up task F9.

**D6. Per source and per artifact type, `available_from` and `signed_from` separately.** Each source declares, for each artifact type it serves, `available_from` and `signed_from` (a date, or `none_observed`), each with the frame of the measurement: the date of the probe, the method or tool with its version, and what was sampled. An approximate horizon is declared at the later, conservative date. There are no rows per class of act (option C is not chosen): a class split, such as federal against regional, may be reported as a measurement next to the horizon, never used to label a document.

- **A declared horizon is a necessary condition, not a promise.** Before it, no signature or anchor is claimed for that source and artifact type. After it, nothing is claimed by the horizon itself: only the per-document checks (a retrieval with its artifact, a signature check) decide whether a given document is available or signed.
- **Partial coverage.** When a property was observed for some of a source's documents and not for others, the source declares the earliest date at which it was observed, marks the declaration `scope: partial`, and gives the frame of the measurement. For example, publication.pravo.gov.ru served a detached signature for sampled regional documents and for none of the sampled federal ones (`docs/SCOPE.md:33`, `docs/SCOPE.md:37-39`): its `signed_from` for `detached_signature` is a date with `scope: partial`, not a date that reads as if every later document were signed.

**D7. A shared fetch layer and pipeline; the adapter fills what only it knows.** The shared fetch layer fills field groups 1-3: it makes the request, records every attempt, and hashes the bytes as received. The shared pipeline fills groups 4 and 6: it runs the pinned extractor and applies the canonical bytes rule. The adapter fills groups 5, 7 and 8 and the semantic part of group 1: which URI form to request and which `artifact_type` it is. The exact split is confirmed or changed once issue #105 names the fields.

The fetch layer returns to the adapter not only the bytes and the requested URI, but **whether a redirect happened, and the final URI with the redirect chain**. Without them `official_pit` cannot catch a substituted version: legislation.gov.uk answers a request for a date before 1 February 1991 by redirecting to the version on the base date (*Prior art*), and an adapter that sees only the requested URI would record the requested date. No column for the final URI or the redirect chain exists today, in `source_retrievals` (`docker/postgres/init.sql:510-526`) or in `source_artifacts` (`docker/postgres/init.sql:432-461`); adding one is a schema follow-up for issues #105 and #110.

**D8. The pipeline derives the state.** The state of each output is computed from the recorded chain (input artifact present and anchored, extractor version recorded, no heuristic step). The adapter declares only the kind of each step it runs, deterministic or heuristic (OCR, rendering in a browser, manual correction). An adapter can lower a state, never raise it.

**D9. `official_signature`, with `signature_form`.** The signature profile is `official_signature`, with `signature_form` `detached` or `embedded`. `signature_served` stays the name of the per-document column of `signature_checks` and is not a profile. The country proposal template, which still uses the proposed names (`.github/ISSUE_TEMPLATE/country_proposal.md:22-24`, `:139`), is updated in a follow-up.

**D10. Refuse before the horizon.** A dated request for a date before the horizon is refused, with its own reason next to `history_available: false` (a name such as `before_anchor_horizon`; the exact field and name are fixed with the tool output change). The reason is already decided: a reconstruction for a date before the horizon rests on an unverifiable foundation, and an error in it propagates silently through every later step (`docs/SCOPE.md:41`). "Before the horizon" is judged per source and artifact type (D6), not per country. Option C may be revisited after Stage 4. The change to tool output goes through issues #107 and #111.

**D11. `not_measured` by default; a second method only when declared.** A source that declares no count reports `coverage: not_measured`. A count derived from the official artifact by a second, independent method is allowed when the method is declared and labelled, and is never presented as the source's own count. A constant maintained by the project is never a declared count: `KNOWN_ARTICLE_COUNTS` (`scripts/import/import_base_code.py:296-301`, "approximate minimum counts") is a sanity threshold, not coverage.

**D12. A new contract module; the unused classes are deleted.** The contract gets a new module. `BaseParser` (no subclass) and `DocumentSync` with `PostgreSQLSync` (no caller) are deleted; `BaseScraper` stays only for the four legacy scrapers, each a tracked exception in the conformance suite until migrated. `DocumentSync` is a storage interface, not a source adapter; if a storage abstraction is needed later it belongs to the data pack loader of [issue #112](https://github.com/mikhashev/law7/issues/112). The deletion must also clean what imports them, or the test suite breaks:

- `scripts/country_modules/base/__init__.py:9-10` (the imports of `BaseParser`, `DocumentSync` and `DocumentManifest`) and the `__all__` entries at `scripts/country_modules/base/__init__.py:15-17`; `DocumentManifest` lives in the same file as `DocumentSync` (`scripts/country_modules/base/sync.py:16`) and has no user outside the files listed here;
- `scripts/sync/postgres_sync.py:23`, with the rest of that file: `create_postgres_sync` (`scripts/sync/postgres_sync.py:346-362`) has no caller either;
- `scripts/test/test_phase7a_structure.py:11-12`, which pytest collects (`testpaths = ["scripts/test"]`, `pyproject.toml:69`) and which would fail with an `ImportError`;
- the sentence of `docs/VISION.md:100` that names the three classes.

**How `PravoApiClient` and `PravoContentParser` satisfy the contract.** `PravoApiClient` becomes the fetch half of the Russian publication source: it builds request URIs and parses listings, but its requests go through the shared fetch layer (D7), so every response is recorded as bytes before it is parsed. `PravoContentParser` becomes the extract half: it reads a captured artifact, not a database row, carries a pinned `extractor_id@version`, and declares its heuristic steps (D8). The gaps are listed as follow-up tasks below.

**Still open after these decisions** (never decided here): the final names and definitions of field groups 5, 7 and 8, and the exact split of D7 (issue #105); the column for the final URI and redirect chain (D7; issues #105 and #110); the name of the refusal reason of D10 (issues #107 and #111); whether Russia declares `official_pit` for any period (F11).

### Conformance checks issue #109 must implement

All run offline on committed fixtures, parametrised over every registered adapter. Raw official responses live under `fixtures/official/` (`docs/SCOPE.md:47`); signatures in fixtures are synthetic.

| # | Check | Fails when |
|---|---|---|
| C1 | Declaration | Country identifier not ISO 3166-1 alpha-2 uppercase; adapter `id@version` missing; a source without `source_id`, `data_license` with its link, compilation terms (or "none found" with a date), horizon with its measurement frame, or profiles. A `data_license` that rests on a statutory exclusion is a `LicenseRef-` identifier whose link is the official publication of the provision, cited by type, date, number, title and article (D5); a link to a commercial or aggregator copy fails. |
| C2 | Official sources | A declared or requested host is not one of the source's declared official hosts, or is on the refused list of `scripts/tools/git-hooks/config.toml` (`[sources] refuse_hosts`). |
| C3 | Identity | A `source_doc_id` is not found in the fixture's source bytes or request URI (it was synthesised). |
| C4 | Official bytes untouched | The recorded `source_sha256` differs from the sha256 of the fixture file as stored. |
| C5 | Determinism | Extracting the same fixture twice gives different bytes or a different derived hash under `lf-utf8-nobom-v1`; CRLF and BOM variants of a derived input give different bytes. |
| C6 | Pinned extractor and states | A derived record lacks `extractor_id@version` or its input artifact and is not heuristic; a record with a heuristic step is not heuristic. |
| C7 | Record completeness | A field required by the issue #105 schema is missing (activated when that schema exists). |
| C8 | Horizon | A request for a date before the horizon is answered; an artifact is labelled anchored although its date is before `available_from` (or labelled signed although before `signed_from`). The date compared with the horizon is the date of the requested version or publication for that source and artifact type (D6), not the act's adoption date. |
| C9 | `official_pit` | A fixture whose served version date differs from the requested date records the requested date; a fixture of a redirected request records no redirect, or records the requested URI as the final one; a superseded fixture does not report supersession. |
| C10 | Signature profile | A 404 fixture is not "not served"; a 5xx or timeout fixture produces a signature check; two fixtures with the same identifier prefix and different outcomes get the same status. |
| C11 | Coverage | A fixture with deliberately dropped units passes; a source with no declared count reports anything but `not_measured` without a declared method. |
| C12 | Refusal | For a source with neither `official_pit` nor a consolidation, a dated request returns text. |
| C13 | Personal data | A record or fixture carries a certificate field outside the allowlist of `docs/SCOPE.md:94-103`, or signature bytes. |

### Follow-up tasks for the Russian adapter

Gaps against the contract as decided, read at commit `c07e744`. Each becomes a tracked exception in the conformance suite until fixed.

| # | Gap | Where |
|---|---|---|
| F1 | API responses are parsed and the bytes discarded; no URI form, time, status or hash is recorded. | `scripts/country_modules/russia/scrapers/pravo_api_client.py:80-83` |
| F2 | A failed request and a missing document both become `None`, so "failed" and "not served" cannot be told apart. | `scripts/country_modules/russia/scrapers/pravo_api_client.py:276-279`; `scripts/country_modules/russia/parsers/html_parser.py:240-255` |
| F3 | The content path renders the page in a browser and repairs its encoding by trial; the rendered DOM is not the bytes served, so its text can only be heuristic. It is on by default. | `scripts/country_modules/russia/parsers/html_parser.py:362-387`, `:421`; `scripts/country_modules/russia/sync/content_sync.py:104`, `:121` |
| F4 | Content is extracted from our own database rows, not from a captured source response, so the input can never be anchored. | `scripts/country_modules/russia/sync/content_sync.py:327-345` |
| F5 | The text hash is MD5 of the text with no canonical bytes rule and no extractor version. | `scripts/country_modules/russia/parsers/html_parser.py:412-416` |
| F6 | The content upsert writes no provenance columns; the migration 013 trigger then clears them, so a writer must follow the two-statement pattern of ADR 0001. | `scripts/country_modules/russia/sync/content_sync.py:207-235`; ADR 0001, *Consequences* |
| F7 | Country identifiers are hardcoded as alpha-3, and `countries.code` is stored lowercase (D2). | `scripts/country_modules/russia/scrapers/pravo_api_client.py:40-42`; `scripts/country_modules/russia/parsers/html_parser.py:57-59`; `scripts/country_modules/registry.py:44-47`; `docker/postgres/init.sql:314` |
| F8 | The registry is dead code with class paths that may not import (issue #109). | `scripts/country_modules/registry.py:49-50` |
| F9 | No `data_license` is recorded for publication.pravo.gov.ru or kremlin.ru, and the act on the copyright status of official texts is not cited. Not checked for this ADR. | none yet |
| F10 | The horizon of `docs/SCOPE.md:31-41` exists only as prose and a table ("~2012"); it must become a declaration per source and artifact type (D6). For publication.pravo.gov.ru: `available_from` for `pdf_as_published`, and `signed_from` for `detached_signature` as the earliest observed date with `scope: partial`, because signatures were observed for sampled regional documents and for none of the sampled federal ones (`docs/SCOPE.md:33`, `docs/SCOPE.md:37-39`). The federal and regional split is reported as the measurement behind `scope: partial`, not as rows per class of act. For kremlin.ru: its own `available_from` and `signed_from: none_observed` until measured. Each with the frame of its probe. | `docs/SCOPE.md:31-41` |
| F11 | Whether the official consolidated channel (changes from 01.07.2022, read from the portal's wording on 2026-09-14) qualifies as `official_pit` is unmeasured. Until measured, Russia declares no `official_pit`. | `docs/GLOSSARY.md:51-58`; `docs/ROADMAP.md:62` |
| F12 | The code importer captures no input page, writes an empty `text_hash`, records no extractor version, and checks its result against project-made constants rather than a source-declared count. | `scripts/import/import_base_code.py:296-301`, `:1284` |
| F13 | Legacy scrapers synthesise identifiers from URL hashes, and `verify_document` re-downloads and compares rather than checking a stored claim; in `CourtScraper` the download is not implemented, so the check cannot succeed. | `scripts/country_modules/russia/scrapers/court_scraper.py:268`, `:294-307`, `:582`; `scripts/country_modules/russia/scrapers/ministry_scraper.py:1066`; `scripts/country_modules/russia/scrapers/sudrf_scraper.py:529`, `:552` |
| F14 | `get-article-version` has no horizon reason; MCP answers carry no artifact state (issue #107). | `src/tools/get-article-version.ts:465-480` |
| F15 | The base classes D12 deletes, and the files that import them. | D12 list above |
| F16 | The country proposal template still names the signature profile `signature_served`. | `.github/ISSUE_TEMPLATE/country_proposal.md:22-24`, `:139` |

## Consequences

- Easier: a country proposal can be judged against a fixed list (C1-C13) before any review; the UK pilot has a concrete target.
- Easier: the error-prone parts (retries, hashing, the attempts log, redirects, state derivation) are written once and shared.
- Easier: every claim a tool makes about a non-Russian text can be traced to a source, a licence statement and a horizon.
- Harder: today's Russian publication path conforms to almost nothing (F1-F16); it becomes a list of tracked exceptions before it becomes a conforming adapter.
- Harder: per-source declarations (D3) make the record key three parts wide, and uppercase country codes (D2) change a stored value; issue #110 must reflect both.
- Harder: the schema lacks a place for the final URI and redirect chain (D7), which the manifest work must add before `official_pit` can be checked on live data.
- Given up (with D10 A): dated answers before the horizon, even where a reconstruction exists.
- Not covered: the manifest's signing and its record schema (issue #105), the pack format (issue #112), the rendering of tool output (issue #111).

## Confirmation

The contract's second test is issue #113. Supersede this ADR if the UK pilot shows any of the following:

- **A field the contract lacks.** The UK adapter needs a field or a profile not named here to pass `verify.py`. One case is enough.
- **A check that does not catch the known failures.** C9 or C11, pointed at the third-party corpus's files as a negative control, does not flag `ukpga-2021-6` and `ukpga-2018-17` or the files whose two date fields disagree (issue #113, *Done when*).
- **A horizon that does not fit.** The UK horizon cannot be expressed per source and artifact type as D6 decides.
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
- Airbyte protocol, read 2026-12-18: <https://docs.airbyte.com/understanding-airbyte/airbyte-protocol>
- W3C PROV-O: <https://www.w3.org/TR/prov-o/>
