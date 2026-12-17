-- =============================================================================
-- 014_signature_check_reason.sql
--
-- Records why a signature check is not content_bound (issue #104; statuses and
-- reasons in docs/SCOPE.md section 1.4). Detached signatures are no longer kept
-- in the database (raw_bytes stays NULL, because their certificates carry
-- personal data), so the reason cannot be recomputed from the row later and is
-- stored with the check.
--
-- Adds:
--   * signature_checks.reason - TEXT, NULL exactly when content_bound is
--     'content_bound' (constraint signature_checks_reason_check);
--   * new comments on source_artifacts.raw_bytes (never used for detached
--     signatures) and on signature_checks.content_bound, signer_authority and
--     signer_observed (the definitions and the allowlist of docs/SCOPE.md
--     section 1.4). 013 is merged and is not edited; these replace its comments.
--
-- Rules:
--   * Needs 013_source_provenance.sql.
--   * Idempotent: ADD COLUMN IF NOT EXISTS, a DO block that adds the constraint
--     only when it is missing, and an UPDATE that touches only rows the
--     constraint would reject; a second run is a no-op.
--   * Rows checked before this migration have no recorded reason. They get
--     'signature_not_served' when no signature was served (the only reason such
--     a row can have) and 'not_recorded' otherwise: nothing is guessed.
--   * Mirrored verbatim in docker/postgres/init.sql (keep the two in sync).
-- =============================================================================

BEGIN;

ALTER TABLE signature_checks ADD COLUMN IF NOT EXISTS reason TEXT;

UPDATE signature_checks
SET reason = CASE WHEN signature_served THEN 'not_recorded' ELSE 'signature_not_served' END
WHERE reason IS NULL AND content_bound <> 'content_bound';

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'signature_checks'::regclass
      AND conname = 'signature_checks_reason_check'
  ) THEN
    ALTER TABLE signature_checks ADD CONSTRAINT signature_checks_reason_check
      CHECK ((content_bound = 'content_bound') = (reason IS NULL));
  END IF;
END
$$;

COMMENT ON COLUMN signature_checks.reason IS
  'Why the check is not content_bound, as the verifier named it (docs/SCOPE.md section 1.4): message_digest_mismatch or signature_invalid for not_bound; for not_measured, for example signature_not_served, digest_algorithm_unsupported (GOST R 34.11-94) or signature_unparseable. NULL exactly when content_bound is content_bound. not_recorded marks a check made before migration 014.';
COMMENT ON CONSTRAINT signature_checks_reason_check ON signature_checks IS
  'A reason is recorded for every check that is not content_bound, and for no other.';
COMMENT ON COLUMN source_artifacts.raw_bytes IS
  'The bytes as received, kept in the database. NULL means not kept here (see bytes_uri), never "unsigned" or "empty". When present its length equals source_bytes_len. Never used for detached signatures, whose certificates carry personal data (docs/SCOPE.md section 1.4): they are kept, if at all, outside the database and the repository (bytes_uri).';
COMMENT ON COLUMN signature_checks.content_bound IS
  'Whether the content bytes are the bytes that were signed: content_bound (the messageDigest signed attribute equals the digest of the content bytes AND the signature over the signed attributes verifies), not_bound (the verifier computed these checks and one failed), not_measured (not checked, for example an unsupported digest algorithm, an unparseable signature or no signature served; not a failure). Defined in docs/SCOPE.md section 1.4.';
COMMENT ON COLUMN signature_checks.signer_authority IS
  'observed: the signer''s certificate was read and only the allowlisted fields of docs/SCOPE.md section 1.4 copied into signer_observed, each value unchanged and never judged entitled to publish; not_measured: not read. signer_observed is present exactly when this is observed.';
COMMENT ON COLUMN signature_checks.signer_observed IS
  'The signer certificate fields of the allowlist in docs/SCOPE.md section 1.4, as observed and never judged: organisation, unit, OGRN, a 10-digit legal-entity INN, region, locality, country, the issuer, serial number, validity, algorithm identifiers and the certificate sha256. Names, SNILS, a personal INN, e-mail and every other attribute are never stored. NULL means not observed; present exactly when signer_authority is observed.';

COMMIT;
