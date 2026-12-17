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
--     'content_bound' (constraint signature_checks_reason_check).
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

COMMIT;
