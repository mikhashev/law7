---
status: accepted  # proposed | accepted | superseded
date: 2026-12-17  # the date the decision was accepted (kept when it is later superseded)
deciders: mikhashev  # the maintainer who accepts it; left empty while proposed
superseded_by:  # NNNN-short-title.md of the replacing ADR, when superseded
---

# 0001. Store provenance as source artifacts, retrievals and signature checks

## Context

[Issue #103](https://github.com/mikhashev/law7/issues/103) asks for the schema behind the first hop of the provenance chain: official artifact, stored bytes, signature or hash (Stage 3 item 2 of [ROADMAP.md](../ROADMAP.md)). The question is the shape of that schema, because every later Stage 3 item reads it: the signature verifier and sample backfill ([issue #104](https://github.com/mikhashev/law7/issues/104)), manifest v0 ([issue #105](https://github.com/mikhashev/law7/issues/105)) and the provenance block of `get-law` ([issue #107](https://github.com/mikhashev/law7/issues/107)).

What is measured, cited from [SCOPE.md](../SCOPE.md) (section 1, *Provenance*, measured 2026-09-14 against publication.pravo.gov.ru):

- The publication URL scheme `file/pdf?eoNumber=…` has not changed since 2019: on 200 documents from both epochs, every reconstructed URL answered (400 of 400). For 2019–2022 the database stores no URL at all.
- `documents.pdf_file_size` matched the download for 199 of 200 PDFs. A size is an indirect anchor only: it survives a byte-for-byte substitution. One file was 360 MB.
- A detached CAdES-BES signature (`/file/sig?eoNumber=…`) was served for 30 of 31 sampled regional publication blocks and for 0 of 12 sampled federal documents (HTTP 404). One regional block returned 404, so signature status must be recorded per document and never inferred from the `eo_number` prefix.
- What a signature proves is bounded: it binds the PDF bytes to the signer (`content_bound`); chain and revocation were not validated (`chain_validation: not_performed`); the signer's authority is observed from the certificate, not judged.
- The portal reserves the right to replace a file ("Взамен разосланного") while keeping the publication details, so a (PDF, `.sig`) pair is a dated snapshot and `retrieved_at` is part of the claim.

Measured 2026-12-17 in the repository ([SCOPE.md](../SCOPE.md) section 1.3): no object in the database is anchored. `docker/postgres/init.sql` has no column for a source hash, a retrieval time or a stored signature, and no script records an extractor version. The only integrity value stored for text is `text_hash`, which on `document_content` holds MD5 or SHA-256 depending on the script that wrote the row.

The vocabulary (anchored, available and signed; reproducible; heuristic with the reason *unverified derived text*; source hash; text hash; canonical bytes rule) is defined in [SCOPE.md](../SCOPE.md) sections 1.2–1.3 and listed in [GLOSSARY.md](../GLOSSARY.md), which this proposal extends with *source artifact*, *retrieval*, *signature check* and *derived hash*.

The design was discussed in a comment on issue #103 (two tables rather than columns on `documents`). This ADR records that choice and the refinements made after it: the key, the attempts log, where the bytes live, and the trigger.

## Decision drivers

1. **A stranger can re-check every claim.** An anchored claim is the hash of the bytes as received together with `retrieved_at` and the exact request URI ([SCOPE.md](../SCOPE.md) section 1.3). The schema must hold all three, every time.
2. **A replaced file keeps both versions.** The portal can serve different bytes under the same publication details; overwriting the first measurement destroys the evidence that it changed.
3. **"Not measured" is never "unsigned".** The schema must tell apart "never tried", "tried and the source did not serve it (404)" and "tried and the attempt failed (5xx, timeout, truncated download)", per document.
4. **Derived text never carries stale provenance.** Text that changes without its input being recorded again must drop back to heuristic (*the weakest link decides*), automatically, not by the discipline of every writer.
5. **More than one kind of artifact.** Manifest v0 and future country adapters need the API JSON and HTML pages a record came from, not only PDFs and signatures.
6. **Storage cost.** PDFs can be hundreds of megabytes; a detached signature is a few kilobytes. Bytes are kept where they are cheap and needed, hashed everywhere.
7. **Safe to apply.** Idempotent, no backfill, mirrored in `docker/postgres/init.sql`, applied the same way to a restored backup and to a fresh database.

## Prior art

- **WARC 1.1** (the web archive format, ISO 28500): every captured response is a record with `WARC-Target-URI`, `WARC-Date` and `WARC-Payload-Digest`, and a later capture of an identical payload can be written as a short `revisit` record instead of a second copy. We take the triple (URI, time, digest) as the identity of a capture, and the separation of "the bytes" from "each time we looked at them": one source artifact row per distinct bytes, one retrieval row per attempt. <https://iipc.github.io/warc-specifications/specifications/warc-format/warc-1.1/>
- **TUF targets metadata**: each target file is described by its length and its hashes, and a client rejects a file whose length or hash differs. We take length and hash recorded together, and a download whose length disagrees with the declared one is not an artifact (`content_length = source_bytes_len`). TUF's signed metadata itself is the subject of the manifest ADR, not of this one. <https://theupdateframework.github.io/specification/latest/>
- **Sigstore Rekor** (transparency log): entries are appended, never replaced, and each binds an artifact digest to a signature and its verification material. We take append-and-supersede over update-in-place (`superseded_by`), and a signature check as its own record next to the artifact rather than a flag on it. Whether a public log is adopted is again the manifest ADR's question. <https://docs.sigstore.dev/logging/overview/>
- **legislation.gov.uk URIs**: every version of an item has its own URI and "the current version" is a separate document URI. We take the idea that *current* is a pointer, not an overwrite: the newest bytes are the one row per document and type with no `superseded_by`. <https://www.legislation.gov.uk/developer/uris>
- **W3C PROV-O**: an entity was generated by an activity and derived from another entity by a software agent. The tables map onto it: a source artifact is an entity, a retrieval is an activity, `document_content.input_artifact_id` is *derived from*, and `extractor_id@extractor_version` is the agent. We do not adopt the RDF serialisation. <https://www.w3.org/TR/prov-o/>

## Options

### Option 1: Columns on `documents`

Add `source_sha256`, `retrieved_at`, the signature bytes and the status fields to `documents`.

- Pro: the simplest query; one row per document.
- Con: holds one retrieval per document, so a replaced file overwrites the first measurement (driver 2), unless every column is duplicated.
- Con: no place for an API JSON or HTML artifact, or for an artifact not yet matched to a document (driver 5).
- Con: no place for a failed attempt, so "never tried" and "tried, 404" both become NULL (driver 3).

### Option 2: Separate tables keyed per document

`source_artifacts` with the unique key (`document_id`, `artifact_type`, `sha256`) and `signature_checks`, as in the first design comment on issue #103.

- Pro: keeps both versions of a replaced file; holds every artifact type.
- Con: an artifact must be matched to a document before it can be recorded, yet an API response or a page is often fetched before that match exists.
- Con: the request URI is not part of the identity, though the bytes depend on it: the same version requested in two URI forms can return different bytes, and both would then compete for one document slot.
- Con: without an attempts log, a 404 and a timeout look the same as "never tried".

### Option 3: Separate tables keyed per measured bytes, with an attempts log

`source_artifacts` keyed by (`source_uri`, `artifact_type`, `source_sha256`), with an optional `document_id` and at most one current version per document and type; `source_retrievals` for every attempt; `signature_checks` per (content artifact, signature artifact, verifier version).

- Pro: meets drivers 1, 2, 3 and 5: the identity is the claim itself (URI, bytes, time), a replacement is a second row, and an attempt that produced nothing is still recorded.
- Pro: an identical re-download inserts no new artifact; it is one more retrieval row.
- Con: three tables instead of one; "the current PDF of document D" is a query with a predicate (`superseded_by IS NULL`), not a column read.
- Con: the same bytes fetched through two URI forms are two artifact rows. That is deliberate (the URI is part of the claim), but it has to be watched (see *Confirmation*).

### Choices inside the chosen shape

- **Where the bytes live.** (a) Hash only: cheapest, but a replaced file can then never be re-verified. (b) All bytes in the database: re-verifiable, but PDFs would multiply the database size. (c) Hash always, the bytes in the row only where small and needed (`raw_bytes`, meant for detached signatures), and an optional pointer to bytes kept elsewhere (`bytes_uri`). Option (c) is chosen: `bytes_uri` NULL states honestly that only the hash was kept.
- **Keeping derived provenance fresh.** (a) Rely on every writer to clear the provenance columns when it changes text: the existing sync scripts know nothing about them and would leave a stale hash next to new text. (b) Compute `derived_sha256` in the database: it would tie the canonical bytes rule to SQL and still say nothing about the extractor. (c) A `BEFORE UPDATE` trigger that clears all provenance of derived text when `full_text` or `raw_text` changes and the same statement records no new input artifact (it leaves `input_artifact_id` unchanged or sets it to NULL). Option (c) is chosen.
- **Attempts log.** (a) None: an absent artifact row then means both "not measured" and "not served". (b) `source_retrievals`, one row per attempt, with the HTTP status or the error, pointing at the artifact only on success. Option (b) is chosen; it is also where a 5xx or a timeout goes, so that `signature_checks.signature_served = false` can be reserved for a 404.

## Decision

Option 3, with bytes stored as in choice (c), the trigger, and the attempts log, implemented as migration `013_source_provenance.sql` and mirrored in `docker/postgres/init.sql`:

- **`source_artifacts`**: one row per complete retrieval of an official artifact (`artifact_type` in `pdf_as_published`, `detached_signature`, `api_json`, `html_page`). It records `source_uri` in the exact request form, `retrieved_at`, `http_status` (always 200), `content_type`, `content_length` (equal to `source_bytes_len` when present), `source_sha256` (lowercase hex of the bytes as received), `source_bytes_len`, `raw_bytes` (length checked), `bytes_uri`, and `superseded_by` (never itself). The row is unique on (`source_uri`, `artifact_type`, `source_sha256`), with at most one current row per (`document_id`, `artifact_type`) and an optional `document_id`. The `superseded_by` foreign key is deferred, so the old row can be marked and the new row inserted in one transaction.
- **`source_retrievals`**: one row per attempt, with `requested_uri`, `artifact_type`, optional `document_id`, `attempted_at`, `http_status` or `error` (at least one of them), and `artifact_id` set only with HTTP 200 and no error, so a truncated 200 links to nothing.
- **`signature_checks`**: one row per (content artifact, signature artifact, `verifier_id`, `verifier_version`), unique with NULLs not distinct. It records `signature_served`, `content_bound` (`content_bound`, `not_bound`, `not_measured`), `chain_validation` (`not_performed`), `signer_authority` (`observed`, `not_measured`), `signer_observed` (the certificate fields as observed, present exactly when `signer_authority` is `observed`), and `verified_at`. A served signature must name its artifact, and that artifact cannot be the content artifact itself. A signature that was not served has no artifact, and both of its statuses are `not_measured`. `signature_served = false` is written only after a 404.
- **`document_content`** gains `extractor_id`, `extractor_version`, `canonical_bytes_rule`, `normalization_profile`, `input_artifact_id` and `derived_sha256` (the `canonical_sha256` of `full_text`, `scripts/core/canonical_bytes.py`), all NULL. A `derived_sha256` is accepted only together with its `canonical_bytes_rule`. The trigger above keeps them from going stale. `text_hash` is left as it is and documented as legacy change detection.
- Column names follow one convention: `source_sha256`, `source_bytes_len` and `retrieved_at` (as in [SCOPE.md](../SCOPE.md) section 1.3). There is no separate `sig_sha256`: a signature's hash is the `source_sha256` of its `detached_signature` artifact.
- Every column carries a comment in the words of [GLOSSARY.md](../GLOSSARY.md), and NULL means "not measured". No backfill: capturing artifacts is issue #104.

## Consequences

- Easier: every anchored claim the manifest (issue #105) and `get-law` (issue #107) need is a row with its URI, time and hash; "not measured", "not served" and "failed" are three different answers.
- Easier: a replaced publication is detected by a second retrieval of the same URI returning a different `source_sha256`, and both versions stay queryable.
- Easier: a new artifact kind or chain-validation status is a widened CHECK in a later migration, not a new table.
- Harder: writers must use the two-table pattern (log the retrieval, then insert or reuse the artifact), and replacing a version takes one transaction with two statements.
- Harder: re-extracting text from the *same* input artifact with a newer extractor cannot be done in one `UPDATE` of the text, because the trigger sees an unchanged `input_artifact_id` and clears the provenance. The writer updates the text first and records the provenance in a second statement that leaves the text unchanged.
- Given up: a PDF whose bytes were not kept (`bytes_uri` NULL) and whose file the source later replaced can no longer be re-verified against its first hash; the claim stays dated, but it cannot be re-proved.
- Not covered here: `version_key`, `version_key_source` and coverage (issue #105) belong to the manifest and the adapter contract; chain validation and the signer's authority remain unjudged.
- Personal data in signatures (note added 2026-12-17, [issue #104](https://github.com/mikhashev/law7/issues/104)): a detached signature's certificate names the official who signed it and carries personal identifiers. Such data is kept out of every distributed artifact. The capture tool leaves `raw_bytes` NULL for signatures and keeps the files only on request, outside the repository and the database (`bytes_uri`); `signer_observed` holds an allowlist of fields ([SCOPE.md](../SCOPE.md) section 1.4); and a public backup refuses a database that breaks either rule.
- A database restored from the public backup needs the migration applied by hand ([BACKUP_RESTORE.md](../BACKUP_RESTORE.md), *Post-Restore Migrations*); a fresh database gets the same schema from `init.sql`.

## Confirmation

Reopen this decision if the issue #104 sample shows any of the following:

- **The same bytes under two keys.** The same `source_sha256` and `artifact_type` appear under two `source_uri` values for one document in more than a handful of cases (more than 1% of sampled documents). The URI would then need a recorded canonical form, or the key would need to drop it.
- **A replaced file that cannot be re-verified.** A sampled document has a superseded `pdf_as_published` row whose bytes were not kept. One such case is enough to decide whether `bytes_uri` becomes mandatory for PDFs.
- **`signature_served = false` without a 404.** A check records "not served" while the retrieval log shows no 404 for that signature URI.
- **Lost provenance.** The trigger clears provenance for a writer that re-derived text from an anchored input, as found by a re-derivation run whose `derived_sha256` comes back NULL.

The live schema tests (`scripts/test/db/test_source_provenance_live.py`) are the standing check that the constraints above still hold in a given database.

## References

- [Issue #103](https://github.com/mikhashev/law7/issues/103): provenance schema migration, with the design comment.
- [Issue #104](https://github.com/mikhashev/law7/issues/104), [issue #105](https://github.com/mikhashev/law7/issues/105), [issue #107](https://github.com/mikhashev/law7/issues/107): the consumers of these tables.
- [SCOPE.md](../SCOPE.md) sections 1, 1.2 and 1.3; [GLOSSARY.md](../GLOSSARY.md); [ROADMAP.md](../ROADMAP.md) Stage 3.
- WARC 1.1: <https://iipc.github.io/warc-specifications/specifications/warc-format/warc-1.1/>
- TUF specification: <https://theupdateframework.github.io/specification/latest/>
- Sigstore transparency log: <https://docs.sigstore.dev/logging/overview/>
- legislation.gov.uk URI scheme: <https://www.legislation.gov.uk/developer/uris>
- W3C PROV-O: <https://www.w3.org/TR/prov-o/>
- PostgreSQL 15, `UNIQUE NULLS NOT DISTINCT`: <https://www.postgresql.org/docs/15/sql-createtable.html>
