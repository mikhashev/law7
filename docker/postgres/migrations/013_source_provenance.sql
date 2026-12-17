-- =============================================================================
-- 013_source_provenance.sql
--
-- Provenance schema for the first hop of the provenance chain (issue #103,
-- docs/ROADMAP.md Stage 3 item 2, ADR docs/adr/0001-provenance-storage.md).
-- Vocabulary: docs/GLOSSARY.md (source artifact, retrieval, signature check,
-- source hash, derived hash, text hash) and docs/SCOPE.md sections 1.2-1.3
-- (anchored / available / signed, reproducible, heuristic).
--
-- Adds:
--   * source_artifacts   - one row per COMPLETE retrieval of an official
--                          artifact, keyed by the bytes measured;
--   * source_retrievals  - every attempt, successful or not;
--   * signature_checks   - one row per (content artifact, signature artifact,
--                          verifier version);
--   * document_content   - nullable provenance columns for derived text, and a
--                          trigger that clears them when the text changes
--                          without a new input artifact.
--
-- Rules:
--   * NULL means "not measured", never "unsigned" and never "failed".
--   * No backfill: every new table is empty and every new column is NULL for
--     existing rows. Capturing artifacts is issue #104.
--   * Idempotent: CREATE ... IF NOT EXISTS, ADD COLUMN IF NOT EXISTS,
--     CREATE OR REPLACE, and a DO block that adds a constraint only when it
--     is missing; a second run is a no-op.
--   * Mirrored in docker/postgres/init.sql (keep the two in sync).
--   * Needs PostgreSQL 15+ (UNIQUE NULLS NOT DISTINCT); the image is
--     postgres:15-alpine.
-- =============================================================================

BEGIN;

-- -----------------------------------------------------------------------------
-- source_artifacts
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS source_artifacts (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
  artifact_type TEXT NOT NULL
    CONSTRAINT source_artifacts_artifact_type_check
    CHECK (artifact_type IN ('pdf_as_published', 'detached_signature', 'api_json', 'html_page')),
  source_uri TEXT NOT NULL,
  retrieved_at TIMESTAMPTZ NOT NULL,
  http_status SMALLINT NOT NULL
    CONSTRAINT source_artifacts_http_status_check CHECK (http_status = 200),
  content_type TEXT,
  content_length BIGINT,
  source_sha256 CHAR(64) NOT NULL
    CONSTRAINT source_artifacts_source_sha256_check CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
  source_bytes_len BIGINT NOT NULL
    CONSTRAINT source_artifacts_source_bytes_len_check CHECK (source_bytes_len >= 0),
  raw_bytes BYTEA,
  bytes_uri TEXT,
  superseded_by UUID
    CONSTRAINT source_artifacts_superseded_by_fkey
    REFERENCES source_artifacts(id) DEFERRABLE INITIALLY DEFERRED,
  CONSTRAINT source_artifacts_content_length_check
    CHECK (content_length IS NULL OR content_length = source_bytes_len),
  CONSTRAINT source_artifacts_raw_bytes_len_check
    CHECK (raw_bytes IS NULL OR octet_length(raw_bytes) = source_bytes_len),
  CONSTRAINT source_artifacts_superseded_by_check
    CHECK (superseded_by IS NULL OR superseded_by <> id),
  CONSTRAINT uq_source_artifacts_uri_type_sha256
    UNIQUE (source_uri, artifact_type, source_sha256)
);

-- One current version per (document, artifact type). A replaced file keeps its
-- row, marked superseded_by the newer one.
CREATE UNIQUE INDEX IF NOT EXISTS uq_source_artifacts_current_per_document
  ON source_artifacts (document_id, artifact_type)
  WHERE superseded_by IS NULL AND document_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_source_artifacts_document
  ON source_artifacts (document_id);
CREATE INDEX IF NOT EXISTS idx_source_artifacts_source_sha256
  ON source_artifacts (source_sha256);

COMMENT ON TABLE source_artifacts IS
  'Source artifact (docs/GLOSSARY.md): one row per COMPLETE retrieval of an official artifact, recorded by the source hash of its bytes exactly as the source served them. The record of the anchored state; on its own it shows the available part only, signed needs a signature check (signature_checks). Keyed by the bytes measured, not by the document: a file the source replaced is a second row, and the first is kept and marked superseded_by. An attempt that produced no complete download is a source_retrievals row only.';
COMMENT ON COLUMN source_artifacts.id IS
  'Identifier of this source artifact row.';
COMMENT ON COLUMN source_artifacts.document_id IS
  'The document this artifact belongs to, when known. Optional: an artifact can be anchored before it is matched to a document. NULL means not linked, not "no document".';
COMMENT ON COLUMN source_artifacts.artifact_type IS
  'Kind of official artifact: pdf_as_published (the publication PDF), detached_signature (the .sig served next to it), api_json (an API response), html_page (an HTML page). Widened by a later migration when a source adapter needs a new kind.';
COMMENT ON COLUMN source_artifacts.source_uri IS
  'The exact request URI the bytes were retrieved from, in the form actually requested: the bytes depend on it, so it is part of the anchored claim together with source_sha256 and retrieved_at.';
COMMENT ON COLUMN source_artifacts.retrieved_at IS
  'When the complete bytes were retrieved (UTC). Part of the anchored claim: the source may replace a file under the same publication details, so a hash without its retrieval time proves nothing. A later retrieval of identical bytes does not change it; that attempt is a source_retrievals row.';
COMMENT ON COLUMN source_artifacts.http_status IS
  'HTTP status of the retrieval. Always 200: a row exists only for a complete download. Other statuses are recorded in source_retrievals.';
COMMENT ON COLUMN source_artifacts.content_type IS
  'Content-Type header as returned by the source, unchanged. NULL means the source sent none.';
COMMENT ON COLUMN source_artifacts.content_length IS
  'Content-Length header as returned by the source. NULL means the source sent none; when present it equals source_bytes_len, otherwise the download was incomplete and is not an artifact.';
COMMENT ON COLUMN source_artifacts.source_sha256 IS
  'Source hash (docs/GLOSSARY.md): sha256 of the bytes exactly as received, lowercase hex, never normalised (no re-encoding, no line-ending conversion). Not a text hash and not a derived hash.';
COMMENT ON COLUMN source_artifacts.source_bytes_len IS
  'Length in bytes of the bytes as received, measured on the bytes hashed into source_sha256.';
COMMENT ON COLUMN source_artifacts.raw_bytes IS
  'The bytes as received, kept in the database. NULL means not kept here (see bytes_uri), never "unsigned" or "empty". When present its length equals source_bytes_len. Never used for detached signatures, whose certificates carry personal data (docs/SCOPE.md section 1.4): they are kept, if at all, outside the database and the repository (bytes_uri).';
COMMENT ON COLUMN source_artifacts.bytes_uri IS
  'Where the bytes as received are kept outside the database. NULL means only the hash is kept (unless raw_bytes holds them): the artifact can be re-verified only by fetching it from the source again.';
COMMENT ON COLUMN source_artifacts.superseded_by IS
  'The newer source artifact of the same document and artifact type whose bytes differ from these, when the source replaced the file. NULL means this is the current version known to us. Both rows are kept. The foreign key is deferred so the old row can be marked and the new row inserted in one transaction.';
COMMENT ON INDEX uq_source_artifacts_current_per_document IS
  'At most one current (not superseded) source artifact per document and artifact type.';
COMMENT ON CONSTRAINT uq_source_artifacts_uri_type_sha256 ON source_artifacts IS
  'One row per distinct bytes measured at one URI: a repeated retrieval of identical bytes inserts nothing here and is logged in source_retrievals.';

-- -----------------------------------------------------------------------------
-- source_retrievals
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS source_retrievals (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  requested_uri TEXT NOT NULL,
  artifact_type TEXT NOT NULL
    CONSTRAINT source_retrievals_artifact_type_check
    CHECK (artifact_type IN ('pdf_as_published', 'detached_signature', 'api_json', 'html_page')),
  document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
  attempted_at TIMESTAMPTZ NOT NULL,
  http_status SMALLINT,
  error TEXT,
  artifact_id UUID
    CONSTRAINT source_retrievals_artifact_id_fkey REFERENCES source_artifacts(id),
  CONSTRAINT source_retrievals_artifact_on_success_check
    CHECK (artifact_id IS NULL OR (http_status = 200 AND error IS NULL)),
  CONSTRAINT source_retrievals_outcome_check
    CHECK (http_status IS NOT NULL OR error IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_source_retrievals_document
  ON source_retrievals (document_id);
CREATE INDEX IF NOT EXISTS idx_source_retrievals_artifact
  ON source_retrievals (artifact_id);
CREATE INDEX IF NOT EXISTS idx_source_retrievals_requested_uri
  ON source_retrievals (requested_uri);

COMMENT ON TABLE source_retrievals IS
  'Retrieval (docs/GLOSSARY.md): one row per attempt to fetch an official artifact, successful or not. Separates "tried, and the source did not serve it" (a 404) and "tried, the attempt failed" (5xx, timeout, truncated download) from "not measured" (no row at all).';
COMMENT ON COLUMN source_retrievals.id IS
  'Identifier of this retrieval attempt.';
COMMENT ON COLUMN source_retrievals.requested_uri IS
  'The exact URI requested, in the form actually sent.';
COMMENT ON COLUMN source_retrievals.artifact_type IS
  'Kind of official artifact the attempt was for; same values as source_artifacts.artifact_type.';
COMMENT ON COLUMN source_retrievals.document_id IS
  'The document the attempt was for, when known. NULL means not linked.';
COMMENT ON COLUMN source_retrievals.attempted_at IS
  'When the attempt was made (UTC).';
COMMENT ON COLUMN source_retrievals.http_status IS
  'HTTP status the source answered with. NULL means no HTTP answer was received (timeout, connection error); error then says what happened.';
COMMENT ON COLUMN source_retrievals.error IS
  'What went wrong, as observed (timeout, connection reset, truncated download, ...). NULL when the attempt completed without an error.';
COMMENT ON COLUMN source_retrievals.artifact_id IS
  'The source artifact this attempt produced or re-measured. Set only on success (HTTP 200, the complete bytes, no error); NULL for every failed or incomplete attempt, including a 200 whose download was truncated.';

-- -----------------------------------------------------------------------------
-- signature_checks
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS signature_checks (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  content_artifact_id UUID NOT NULL
    CONSTRAINT signature_checks_content_artifact_id_fkey REFERENCES source_artifacts(id),
  signature_artifact_id UUID
    CONSTRAINT signature_checks_signature_artifact_id_fkey REFERENCES source_artifacts(id),
  signature_served BOOLEAN NOT NULL,
  content_bound TEXT NOT NULL
    CONSTRAINT signature_checks_content_bound_check
    CHECK (content_bound IN ('content_bound', 'not_bound', 'not_measured')),
  chain_validation TEXT NOT NULL
    CONSTRAINT signature_checks_chain_validation_check
    CHECK (chain_validation IN ('not_performed')),
  signer_authority TEXT NOT NULL
    CONSTRAINT signature_checks_signer_authority_check
    CHECK (signer_authority IN ('observed', 'not_measured')),
  signer_observed JSONB,
  verifier_id TEXT NOT NULL,
  verifier_version TEXT NOT NULL,
  verified_at TIMESTAMPTZ NOT NULL,
  CONSTRAINT signature_checks_served_has_signature_check
    CHECK (NOT signature_served OR signature_artifact_id IS NOT NULL),
  CONSTRAINT signature_checks_distinct_artifacts_check
    CHECK (signature_artifact_id IS NULL OR signature_artifact_id <> content_artifact_id),
  CONSTRAINT signature_checks_signer_observed_check
    CHECK ((signer_authority = 'observed') = (signer_observed IS NOT NULL)),
  CONSTRAINT signature_checks_not_served_not_measured_check
    CHECK (
      signature_served
      OR (
        signature_artifact_id IS NULL
        AND content_bound = 'not_measured'
        AND signer_authority = 'not_measured'
      )
    ),
  CONSTRAINT uq_signature_checks_per_verifier
    UNIQUE NULLS NOT DISTINCT
    (content_artifact_id, signature_artifact_id, verifier_id, verifier_version)
);

CREATE INDEX IF NOT EXISTS idx_signature_checks_signature_artifact
  ON signature_checks (signature_artifact_id);

COMMENT ON TABLE signature_checks IS
  'Signature check (docs/GLOSSARY.md): one check of one content artifact against its detached signature artifact by one verifier version. Records signature_served, content_bound, chain_validation and signer_authority separately and never folds them into one verdict. An artifact is signed only through a check with content_bound = ''content_bound''. No row means not measured.';
COMMENT ON COLUMN signature_checks.id IS
  'Identifier of this signature check.';
COMMENT ON COLUMN signature_checks.content_artifact_id IS
  'The source artifact whose bytes the signature is checked over (for example the publication PDF).';
COMMENT ON COLUMN signature_checks.signature_artifact_id IS
  'The detached signature source artifact that was checked. NULL only when signature_served is false.';
COMMENT ON COLUMN signature_checks.signature_served IS
  'Whether the source served a signature for the content artifact, recorded per document and never inferred from the eo_number prefix. FALSE is recorded only when the source answered 404 (not found); a 5xx answer or a timeout is not a measurement and produces no signature check, only a source_retrievals row.';
COMMENT ON COLUMN signature_checks.content_bound IS
  'Whether the content bytes are the bytes that were signed: content_bound (the messageDigest signed attribute equals the digest of the content bytes AND the signature over the signed attributes verifies), not_bound (the verifier computed these checks and one failed), not_measured (not checked, for example an unsupported digest algorithm, an unparseable signature or no signature served; not a failure). Defined in docs/SCOPE.md section 1.4.';
COMMENT ON COLUMN signature_checks.chain_validation IS
  'Certificate chain and revocation validation: not_performed. Widened by a later migration when a chain validator exists.';
COMMENT ON COLUMN signature_checks.signer_authority IS
  'observed: the signer''s certificate was read and only the allowlisted fields of docs/SCOPE.md section 1.4 copied into signer_observed, each value unchanged and never judged entitled to publish; not_measured: not read. signer_observed is present exactly when this is observed.';
COMMENT ON COLUMN signature_checks.signer_observed IS
  'The signer certificate fields of the allowlist in docs/SCOPE.md section 1.4, as observed and never judged: organisation, unit, OGRN, a 10-digit legal-entity INN, region, locality, country, the issuer, serial number, validity, algorithm identifiers and the certificate sha256. Names, SNILS, a personal INN, e-mail and every other attribute are never stored. NULL means not observed; present exactly when signer_authority is observed.';
COMMENT ON COLUMN signature_checks.verifier_id IS
  'Identifier of the verifier program that made this check (the verifier_id of verifier_id@verifier_version).';
COMMENT ON COLUMN signature_checks.verifier_version IS
  'Version of the verifier program that made this check (the verifier_version of verifier_id@verifier_version). A new version checks again in a new row.';
COMMENT ON COLUMN signature_checks.verified_at IS
  'When the check was made (UTC).';
COMMENT ON CONSTRAINT uq_signature_checks_per_verifier ON signature_checks IS
  'One check per content artifact, signature artifact and verifier version; a NULL signature artifact (not served) counts as one value.';

-- -----------------------------------------------------------------------------
-- document_content: provenance of derived text
-- -----------------------------------------------------------------------------
ALTER TABLE document_content ADD COLUMN IF NOT EXISTS extractor_id TEXT;
ALTER TABLE document_content ADD COLUMN IF NOT EXISTS extractor_version TEXT;
ALTER TABLE document_content ADD COLUMN IF NOT EXISTS canonical_bytes_rule TEXT;
ALTER TABLE document_content ADD COLUMN IF NOT EXISTS normalization_profile TEXT;
ALTER TABLE document_content ADD COLUMN IF NOT EXISTS input_artifact_id UUID
  CONSTRAINT document_content_input_artifact_id_fkey
  REFERENCES source_artifacts(id) ON DELETE SET NULL;
ALTER TABLE document_content ADD COLUMN IF NOT EXISTS derived_sha256 CHAR(64)
  CONSTRAINT document_content_derived_sha256_check
  CHECK (derived_sha256 ~ '^[0-9a-f]{64}$');

-- A derived hash is meaningless without the rule it was computed under.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'document_content'::regclass
      AND conname = 'document_content_derived_sha256_rule_check'
  ) THEN
    ALTER TABLE document_content ADD CONSTRAINT document_content_derived_sha256_rule_check
      CHECK (derived_sha256 IS NULL OR canonical_bytes_rule IS NOT NULL);
  END IF;
END
$$;

CREATE INDEX IF NOT EXISTS idx_document_content_input_artifact
  ON document_content (input_artifact_id);

COMMENT ON COLUMN document_content.text_hash IS
  'Text hash (docs/GLOSSARY.md): legacy change detection of our own copy of the text. Holds MD5 or SHA-256 depending on the script that wrote the row, with no canonical bytes rule and no record of which. Not provenance: it cannot be re-derived and proves nothing about the official artifact. See derived_sha256.';
COMMENT ON COLUMN document_content.extractor_id IS
  'Identifier of the program that derived full_text / raw_text from input_artifact_id (the extractor_id of extractor_id@extractor_version). NULL means not recorded: the text is heuristic, with the reason unverified derived text.';
COMMENT ON COLUMN document_content.extractor_version IS
  'Version of that program (the extractor_version of extractor_id@extractor_version). NULL means not recorded: the text cannot be re-derived and is heuristic (unverified derived text).';
COMMENT ON COLUMN document_content.canonical_bytes_rule IS
  'Identifier of the canonical bytes rule derived_sha256 was computed under (for example lf-utf8-nobom-v1, scripts/core/canonical_bytes.py). NULL means not recorded.';
COMMENT ON COLUMN document_content.normalization_profile IS
  'Identifier of the text normalisation the extractor applied before the canonical bytes rule, if any. NULL means not recorded.';
COMMENT ON COLUMN document_content.input_artifact_id IS
  'The source artifact this text was derived from. NULL means the input was not anchored: the text is heuristic, with the reason unverified derived text. Cleared, with the other provenance columns, when the text changes without a new input artifact in the same UPDATE; setting it to NULL in that UPDATE counts as no new input.';
COMMENT ON COLUMN document_content.derived_sha256 IS
  'Derived hash (docs/GLOSSARY.md): sha256 of full_text after the canonical bytes rule named in canonical_bytes_rule (canonical_sha256 in scripts/core/canonical_bytes.py), lowercase hex. Compared with a re-derivation; never with the source hash. NULL means not computed.';
COMMENT ON CONSTRAINT document_content_derived_sha256_rule_check ON document_content IS
  'A derived hash is stored only together with the identifier of the canonical bytes rule it was computed under (docs/GLOSSARY.md, canonical bytes rule).';

-- Clear the provenance of derived text when the text changes without a new
-- input artifact being recorded in the same UPDATE (an unchanged or a NULL
-- input_artifact_id), so stale provenance never stands next to new text.
CREATE OR REPLACE FUNCTION document_content_clear_stale_provenance()
RETURNS TRIGGER AS $$
BEGIN
  IF (NEW.full_text IS DISTINCT FROM OLD.full_text
      OR NEW.raw_text IS DISTINCT FROM OLD.raw_text)
     AND (NEW.input_artifact_id IS NULL
          OR NEW.input_artifact_id IS NOT DISTINCT FROM OLD.input_artifact_id) THEN
    NEW.extractor_id := NULL;
    NEW.extractor_version := NULL;
    NEW.canonical_bytes_rule := NULL;
    NEW.normalization_profile := NULL;
    NEW.input_artifact_id := NULL;
    NEW.derived_sha256 := NULL;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

COMMENT ON FUNCTION document_content_clear_stale_provenance() IS
  'BEFORE UPDATE on document_content: when full_text or raw_text changes and the same statement leaves input_artifact_id unchanged or sets it to NULL (no new input artifact), sets extractor_id, extractor_version, canonical_bytes_rule, normalization_profile, input_artifact_id and derived_sha256 to NULL (not measured).';

CREATE OR REPLACE TRIGGER document_content_clear_stale_provenance
  BEFORE UPDATE ON document_content
  FOR EACH ROW EXECUTE FUNCTION document_content_clear_stale_provenance();

COMMIT;
