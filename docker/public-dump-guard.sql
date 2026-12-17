-- =============================================================================
-- public-dump-guard.sql
--
-- Refuses a database whose dump would publish personal data from detached
-- signatures (docs/SCOPE.md section 1.4; docs/BACKUP_RESTORE.md, "Personal data
-- guard"). Run by docker/backup.sh before pg_dump, and by docker/check-backup.sh
-- on the provenance tables restored from a dump. Read-only.
--
-- Refused:
--   * a detached_signature row of source_artifacts whose raw_bytes is not NULL
--     (a signature's certificate names the official who signed it);
--   * a source_artifacts row of any type whose raw_bytes contains the DER encoding
--     of a certificate attribute that holds a personal identifier (SNILS, INN,
--     OGRNIP, e-mail): the refuse_oids of scripts/tools/git-hooks/config.toml,
--     the same byte search the commit hook makes;
--   * a source_artifacts.bytes_uri that is not a store key such as
--     sig/<sha256>.sig (STORE_KEY of scripts/tools/provenance/capture_sample.py):
--     an absolute path or a file: URI names a place on someone's machine;
--   * a signature_checks.signer_observed key outside the allowlist, or an INN_LE
--     value that is not exactly 10 digits.
-- The allowlist is SIGNER_OBSERVED_KEYS, CERTIFICATE_KEYS, SUBJECT_KEYS and
-- ISSUER_KEYS of scripts/tools/provenance/verify_sig.py; the offline test
-- scripts/test/test_public_dump_guard_sql.py keeps the two equal, and the byte
-- markers equal to the hook's refuse_oids.
--
-- With psql -v ON_ERROR_STOP=1 a refusal exits non-zero and names the rule; a
-- database without the provenance tables (before migration 013) passes.
-- =============================================================================

DO $$
DECLARE
  kept_signatures bigint;
  personal_bytes bigint;
  local_uris bigint;
  outside text;
BEGIN
  IF to_regclass('public.source_artifacts') IS NOT NULL THEN
    SELECT count(*) INTO kept_signatures FROM source_artifacts
    WHERE artifact_type = 'detached_signature' AND raw_bytes IS NOT NULL;
    IF kept_signatures > 0 THEN
      RAISE EXCEPTION 'public dump guard: % detached_signature row(s) keep raw_bytes; signatures carry personal data and stay outside the database', kept_signatures;
    END IF;

    SELECT count(*) INTO personal_bytes FROM source_artifacts
    WHERE raw_bytes IS NOT NULL AND (
      position(decode('06052a85036403', 'hex') IN raw_bytes) > 0       -- 1.2.643.100.3 SNILS
      OR position(decode('06082a85030381030101', 'hex') IN raw_bytes) > 0 -- 1.2.643.3.131.1.1 INN
      OR position(decode('06052a85036405', 'hex') IN raw_bytes) > 0    -- 1.2.643.100.5 OGRNIP
      OR position(decode('06092a864886f70d010901', 'hex') IN raw_bytes) > 0 -- 1.2.840.113549.1.9.1 e-mail
    );
    IF personal_bytes > 0 THEN
      RAISE EXCEPTION 'public dump guard: % source_artifacts row(s) keep raw_bytes with a certificate attribute that holds a personal identifier', personal_bytes;
    END IF;

    SELECT count(*) INTO local_uris FROM source_artifacts
    WHERE bytes_uri IS NOT NULL AND (
      bytes_uri !~ '^(sig|pdf)/[0-9a-f]{64}[.](sig|pdf)$'
      OR split_part(bytes_uri, '/', 1) <> split_part(bytes_uri, '.', 2)
    );
    IF local_uris > 0 THEN
      RAISE EXCEPTION 'public dump guard: % source_artifacts row(s) have a bytes_uri that is not a store key such as sig/<sha256>.sig', local_uris;
    END IF;
  END IF;

  IF to_regclass('public.signature_checks') IS NOT NULL THEN
    WITH observed AS (
      SELECT signer_observed AS j FROM signature_checks WHERE signer_observed IS NOT NULL
    ), parts AS (
      SELECT j, j -> 'certificate' AS cert FROM observed
    ), found AS (
      SELECT 'signer_observed is not an object' AS what FROM parts WHERE jsonb_typeof(j) <> 'object'
      UNION ALL
      SELECT 'signer_observed.' || key FROM parts,
        jsonb_object_keys(CASE WHEN jsonb_typeof(j) = 'object' THEN j ELSE '{}' END) AS key
      WHERE key NOT IN ('source_encoding', 'detached', 'digest_algorithm', 'signature_algorithm', 'signed_attributes', 'signing_time', 'certificates_in_signature', 'certificate')
      UNION ALL
      SELECT 'certificate is not an object' FROM parts
      WHERE cert IS NOT NULL AND jsonb_typeof(cert) <> 'object'
      UNION ALL
      SELECT 'certificate.' || key FROM parts,
        jsonb_object_keys(CASE WHEN jsonb_typeof(cert) = 'object' THEN cert ELSE '{}' END) AS key
      WHERE key NOT IN ('subject', 'issuer', 'serial_number', 'not_before', 'not_after', 'public_key_algorithm', 'public_key_param_set', 'signature_algorithm', 'cert_sha256')
      UNION ALL
      SELECT 'subject.' || key FROM parts,
        jsonb_object_keys(CASE WHEN jsonb_typeof(cert -> 'subject') = 'object' THEN cert -> 'subject' ELSE '{}' END) AS key
      WHERE key NOT IN ('O', 'OU', 'OGRN', 'ST', 'L', 'C', 'INN_LE')
      UNION ALL
      SELECT 'issuer.' || key FROM parts,
        jsonb_object_keys(CASE WHEN jsonb_typeof(cert -> 'issuer') = 'object' THEN cert -> 'issuer' ELSE '{}' END) AS key
      WHERE key NOT IN ('O', 'OU', 'OGRN', 'ST', 'L', 'C', 'CN', 'INN_LE')
      UNION ALL
      SELECT part || ' is not an object' FROM parts, (VALUES ('subject'), ('issuer')) AS p(part)
      WHERE cert -> part IS NOT NULL AND jsonb_typeof(cert -> part) <> 'object'
      UNION ALL
      SELECT part || '.INN_LE is not 10 digits' FROM parts, (VALUES ('subject'), ('issuer')) AS p(part),
        jsonb_array_elements(CASE WHEN jsonb_typeof(cert -> part -> 'INN_LE') = 'array' THEN cert -> part -> 'INN_LE' ELSE '[]' END) AS v
      WHERE jsonb_typeof(v) <> 'string' OR v #>> '{}' !~ '^[0-9]{10}$'
      UNION ALL
      SELECT part || '.INN_LE is not a list' FROM parts, (VALUES ('subject'), ('issuer')) AS p(part)
      WHERE cert -> part -> 'INN_LE' IS NOT NULL AND jsonb_typeof(cert -> part -> 'INN_LE') <> 'array'
    )
    SELECT string_agg(DISTINCT what, ', ' ORDER BY what) INTO outside FROM found;
    IF outside IS NOT NULL THEN
      RAISE EXCEPTION 'public dump guard: signer_observed holds what the allowlist does not: %', outside;
    END IF;
  END IF;

  RAISE NOTICE 'public dump guard: ok';
END
$$;
