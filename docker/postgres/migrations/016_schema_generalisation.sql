-- =============================================================================
-- 016_schema_generalisation.sql
--
-- Schema generalisation for a second country (issue #110, ADR
-- docs/adr/0004-schema-generalisation.md). Vocabulary: docs/GLOSSARY.md
-- (source_id and source_doc_id, official_sources and source_doc_id_kind,
-- fts_config, source extension table).
--
-- Changes, in this order:
--   1. Refusals: a database whose shape this file does not expect stops it
--      before anything changes (see below).
--   2. countries: codes upper case under countries_code_check; fts_config
--      (Russia: russian), NOT NULL.
--   3. The tables of 001_phase7c_regional_courts_ministry.sql, where present:
--      an empty regional_codes keyed by a text country_id ('RUS') gets that
--      file's shape (integer country_id, country_code); every country_code is
--      upper-cased and checked.
--   4. official_sources, keyed by (country_id, source_id); Russia's publication
--      portal is publication.pravo.gov.ru.
--   5. documents: the key (country_id, source_id, source_doc_id) with
--      source_doc_id_kind, backfilled from eo_number; eo_number stays as
--      Russia's alias, nullable, held equal to source_doc_id by a check; the
--      portal columns are fenced to publication.pravo.gov.ru.
--   6. consolidated_codes: country_id NOT NULL, and the founding-act index
--      extended with it under the same name.
--   7. Comments.
--
-- Rules:
--   * Refuse rather than guess. The file stops, and changes nothing, when it
--     meets: a countries code that is not two ASCII letters, or two codes equal
--     but for case; a documents row without a country, or of a country other
--     than RU; an eo_number the backfill would mark that is not 16 digits or
--     begins with KREMLIN_ (a synthesised identifier is forbidden by ADR 0002
--     D4: correct such rows by hand first); a non-empty regional_codes whose
--     country_id is text; a country_code that is not two letters; a country
--     without an fts_config; a founding-act index missing (apply 003 and 004
--     first) or of a shape it does not know; no country with code RU.
--   * Russia's id is read with SELECT id FROM countries WHERE code = 'RU',
--     never written as a constant.
--   * Idempotent: every statement is guarded by the existence and the current
--     shape of its object; a second run changes no object and no row. A table
--     that may be absent (regional_codes and the other tables of 001_phase7c)
--     is looked up in current_schema(), where information_schema is read.
--   * One transaction. Its first statement locks documents (ACCESS EXCLUSIVE)
--     until COMMIT, so no row is written between the refusals and the
--     backfill. The backfill rewrites every documents row once (the
--     updated_at trigger is held off for it, so updated_at keeps its value);
--     run VACUUM ANALYZE documents after the commit, outside a transaction.
--   * Order on a restored backup: after 004 (which writes an older comment on
--     the founding-act index), 013, 014 and 015.
--   * Mirrored in docker/postgres/init.sql statement for statement;
--     scripts/test/test_schema_generalisation_sql.py keeps the two equal.
-- =============================================================================

BEGIN;

-- -----------------------------------------------------------------------------
-- 1. Refusals, before any change and before any UPDATE of documents
-- -----------------------------------------------------------------------------
-- documents is locked first, so no row can be written between the checks below
-- and the backfill of step 5. In a DO block because init.sql runs this text in
-- autocommit, where a bare LOCK TABLE is an error; there the lock is released at
-- once, in the migration's transaction it is held to COMMIT.
DO $$
BEGIN
  LOCK TABLE documents IN ACCESS EXCLUSIVE MODE;
END
$$;

DO $$
DECLARE
  legacy_tables CONSTANT TEXT[] := ARRAY[
    'regional_documents', 'regional_codes', 'regional_code_articles', 'court_decisions',
    'practice_reviews', 'legal_positions', 'government_agencies', 'official_interpretations'];
  legacy_table TEXT;
  bad_rows BIGINT;
  kremlin_rows BIGINT;
  first_values TEXT;
  column_type TEXT;
  index_definition TEXT;
BEGIN
  SELECT count(*), string_agg(quote_nullable(code), ', ' ORDER BY code)
    INTO bad_rows, first_values
    FROM countries WHERE code IS NULL OR code !~ '^[A-Za-z]{2}$';
  IF bad_rows > 0 THEN
    RAISE EXCEPTION '016 refused: % countries row(s) have a code that is not two ASCII letters: %',
      bad_rows, first_values;
  END IF;

  SELECT string_agg(folded, ', ' ORDER BY folded) INTO first_values
    FROM (SELECT upper(code) AS folded FROM countries GROUP BY upper(code) HAVING count(*) > 1) d;
  IF first_values IS NOT NULL THEN
    RAISE EXCEPTION '016 refused: countries holds codes equal but for case: %', first_values;
  END IF;

  SELECT count(*) INTO bad_rows FROM documents WHERE country_id IS NULL;
  IF bad_rows > 0 THEN
    RAISE EXCEPTION '016 refused: % documents row(s) have no country_id', bad_rows;
  END IF;

  IF EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = current_schema() AND table_name = 'documents'
      AND column_name = 'source_doc_id'
  ) THEN
    -- A database 016 has already run on: only rows the backfill would mark.
    SELECT count(*),
           count(*) FILTER (WHERE eo_number LIKE 'KREMLIN\_%'),
           array_to_string((array_agg(coalesce(eo_number, '<NULL>') ORDER BY eo_number))[1:5], ', ')
      INTO bad_rows, kremlin_rows, first_values
      FROM documents
      WHERE source_doc_id IS NULL
        AND (eo_number IS NULL OR eo_number !~ '^[0-9]{16}$' OR eo_number LIKE 'KREMLIN\_%');
  ELSE
    SELECT count(*),
           count(*) FILTER (WHERE eo_number LIKE 'KREMLIN\_%'),
           array_to_string((array_agg(coalesce(eo_number, '<NULL>') ORDER BY eo_number))[1:5], ', ')
      INTO bad_rows, kremlin_rows, first_values
      FROM documents
      WHERE eo_number IS NULL OR eo_number !~ '^[0-9]{16}$' OR eo_number LIKE 'KREMLIN\_%';
  END IF;
  IF bad_rows > 0 THEN
    RAISE EXCEPTION '016 refused: % documents row(s) (% beginning with KREMLIN_) have an eo_number that is not 16 digits or begins with KREMLIN_; first: %',
      bad_rows, kremlin_rows, first_values
      USING HINT = 'The backfill would mark them as native identifiers of publication.pravo.gov.ru. '
        'A synthesised identifier is forbidden by ADR 0002 D4. Read each row, correct its source '
        'and identifier by hand, then run 016 again.';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = current_schema() AND table_name = 'documents'
      AND column_name = 'source_id'
  ) THEN
    -- The first run marks every existing row as a record of a Russian source.
    SELECT count(*) INTO bad_rows FROM documents d
      WHERE d.country_id IS DISTINCT FROM (SELECT c.id FROM countries c WHERE upper(c.code) = 'RU');
    IF bad_rows > 0 THEN
      RAISE EXCEPTION '016 refused: % documents row(s) belong to a country other than RU; the backfill marks every row as a record of publication.pravo.gov.ru',
        bad_rows;
    END IF;
  END IF;

  FOREACH legacy_table IN ARRAY legacy_tables LOOP
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = current_schema() AND table_name = legacy_table
        AND column_name = 'country_code'
    ) THEN
      EXECUTE format(
        'SELECT count(*) FROM %I WHERE country_code IS NULL OR country_code !~ ''^[A-Za-z]{2}$''',
        legacy_table) INTO bad_rows;
      IF bad_rows > 0 THEN
        RAISE EXCEPTION '016 refused: % row(s) of % have a country_code that is not two ASCII letters',
          bad_rows, legacy_table;
      END IF;
    END IF;
  END LOOP;

  IF to_regclass(format('%I.regional_codes', current_schema())) IS NOT NULL THEN
    SELECT data_type INTO column_type FROM information_schema.columns
      WHERE table_schema = current_schema() AND table_name = 'regional_codes'
        AND column_name = 'country_id';
    IF column_type IS NULL THEN
      RAISE EXCEPTION '016 refused: regional_codes has no country_id column';
    ELSIF column_type <> 'integer' AND EXISTS (SELECT 1 FROM regional_codes) THEN
      RAISE EXCEPTION '016 refused: regional_codes keys its country as % and holds rows; 016 converts only an empty table',
        column_type;
    END IF;
  END IF;

  index_definition := pg_get_indexdef(to_regclass('uq_consolidated_codes_founding_act'));
  IF index_definition IS NULL THEN
    RAISE EXCEPTION '016 refused: index uq_consolidated_codes_founding_act is missing; apply 003 and 004 first';
  ELSIF index_definition NOT LIKE '%USING btree (original_eo_number, original_date) WHERE (original_eo_number IS NOT NULL)'
    AND index_definition NOT LIKE '%USING btree (country_id, original_eo_number, original_date) WHERE (original_eo_number IS NOT NULL)' THEN
    RAISE EXCEPTION '016 refused: index uq_consolidated_codes_founding_act has a shape 016 does not know: %',
      index_definition;
  END IF;
END
$$;

-- -----------------------------------------------------------------------------
-- 2. countries: one stored form, and the text search configuration
-- -----------------------------------------------------------------------------
UPDATE countries SET code = upper(code) WHERE code <> upper(code);

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'countries'::regclass AND conname = 'countries_code_check'
  ) THEN
    ALTER TABLE countries ADD CONSTRAINT countries_code_check CHECK (code ~ '^[A-Z]{2}$');
  END IF;
END
$$;

ALTER TABLE countries ADD COLUMN IF NOT EXISTS fts_config regconfig;

UPDATE countries SET fts_config = 'russian' WHERE code = 'RU' AND fts_config IS NULL;

DO $$
DECLARE
  missing TEXT;
BEGIN
  SELECT string_agg(code, ', ' ORDER BY code) INTO missing FROM countries WHERE fts_config IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION '016 refused: no text search configuration (fts_config) for %', missing;
  END IF;
END
$$;

ALTER TABLE countries ALTER COLUMN fts_config SET NOT NULL;

-- -----------------------------------------------------------------------------
-- 3. Legacy tables of 001_phase7c_regional_courts_ministry.sql, where present
-- -----------------------------------------------------------------------------
DO $$
BEGIN
  IF to_regclass(format('%I.regional_codes', current_schema())) IS NOT NULL AND (
    SELECT data_type FROM information_schema.columns
    WHERE table_schema = current_schema() AND table_name = 'regional_codes'
      AND column_name = 'country_id'
  ) <> 'integer' THEN
    -- Empty: step 1 refused a table with rows.
    ALTER TABLE regional_codes ALTER COLUMN country_id DROP DEFAULT;
    ALTER TABLE regional_codes ALTER COLUMN country_id TYPE INTEGER USING country_id::integer;
    ALTER TABLE regional_codes ADD COLUMN IF NOT EXISTS country_code VARCHAR(2) NOT NULL DEFAULT 'RU';
  END IF;
END
$$;

DO $$
DECLARE
  legacy_table TEXT;
BEGIN
  FOREACH legacy_table IN ARRAY ARRAY[
    'regional_documents', 'regional_codes', 'regional_code_articles', 'court_decisions',
    'practice_reviews', 'legal_positions', 'government_agencies', 'official_interpretations']
  LOOP
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = current_schema() AND table_name = legacy_table
        AND column_name = 'country_code'
    ) THEN
      EXECUTE format(
        'UPDATE %I SET country_code = upper(country_code) WHERE country_code <> upper(country_code)',
        legacy_table);
      IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = to_regclass(format('%I.%I', current_schema(), legacy_table))
          AND conname = legacy_table || '_country_code_check'
      ) THEN
        EXECUTE format(
          'ALTER TABLE %I ADD CONSTRAINT %I CHECK (country_code ~ ''^[A-Z]{2}$'')',
          legacy_table, legacy_table || '_country_code_check');
      END IF;
    END IF;
  END LOOP;
END
$$;

-- -----------------------------------------------------------------------------
-- 4. official_sources
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS official_sources (
  country_id INTEGER NOT NULL REFERENCES countries(id) ON DELETE CASCADE,
  source_id TEXT NOT NULL,
  PRIMARY KEY (country_id, source_id)
);

DO $$
DECLARE
  russia INTEGER;
BEGIN
  SELECT id INTO russia FROM countries WHERE code = 'RU';
  IF russia IS NULL THEN
    RAISE EXCEPTION '016 refused: no country with code RU';
  END IF;
  INSERT INTO official_sources (country_id, source_id)
    VALUES (russia, 'publication.pravo.gov.ru')
    ON CONFLICT DO NOTHING;
END
$$;

-- -----------------------------------------------------------------------------
-- 5. documents: the key of a record of one official source
-- -----------------------------------------------------------------------------
-- A constant default fills the existing rows without a rewrite; dropped at once,
-- so every later insert must name the column.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_id TEXT DEFAULT 'publication.pravo.gov.ru';
ALTER TABLE documents ALTER COLUMN source_id DROP DEFAULT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_doc_id_kind TEXT DEFAULT 'native';
ALTER TABLE documents ALTER COLUMN source_doc_id_kind DROP DEFAULT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_doc_id TEXT;

-- Every eo_number copied here passed the refusal of step 1.
DO $$
DECLARE
  hold_trigger BOOLEAN;
BEGIN
  IF EXISTS (SELECT 1 FROM documents WHERE source_doc_id IS NULL) THEN
    SELECT tgenabled <> 'D' INTO hold_trigger FROM pg_trigger
      WHERE tgrelid = 'documents'::regclass AND tgname = 'update_documents_updated_at';
    IF hold_trigger THEN
      ALTER TABLE documents DISABLE TRIGGER update_documents_updated_at;
    END IF;
    UPDATE documents SET source_doc_id = eo_number WHERE source_doc_id IS NULL;
    IF hold_trigger THEN
      ALTER TABLE documents ENABLE TRIGGER update_documents_updated_at;
    END IF;
  END IF;
END
$$;

ALTER TABLE documents ALTER COLUMN country_id SET NOT NULL;
ALTER TABLE documents ALTER COLUMN source_id SET NOT NULL;
ALTER TABLE documents ALTER COLUMN source_doc_id SET NOT NULL;
ALTER TABLE documents ALTER COLUMN source_doc_id_kind SET NOT NULL;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'documents'::regclass AND conname = 'documents_source_doc_id_kind_check'
  ) THEN
    ALTER TABLE documents ADD CONSTRAINT documents_source_doc_id_kind_check
      CHECK (source_doc_id_kind IN ('native', 'request_uri'));
  END IF;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_documents_source_key
  ON documents (country_id, source_id, source_doc_id);

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'documents'::regclass AND conname = 'documents_official_source_fkey'
  ) THEN
    ALTER TABLE documents ADD CONSTRAINT documents_official_source_fkey
      FOREIGN KEY (country_id, source_id) REFERENCES official_sources (country_id, source_id);
  END IF;
END
$$;

ALTER TABLE documents ALTER COLUMN eo_number DROP NOT NULL;

-- has_svg defaulted to false, which a second country's row would carry into the
-- fenced column below; the portal writer sets it explicitly.
ALTER TABLE documents ALTER COLUMN has_svg DROP DEFAULT;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'documents'::regclass AND conname = 'documents_eo_number_alias_check'
  ) THEN
    ALTER TABLE documents ADD CONSTRAINT documents_eo_number_alias_check
      CHECK (eo_number IS NULL OR (
        source_doc_id = eo_number
        AND source_doc_id_kind = 'native'
        AND source_id = 'publication.pravo.gov.ru'))
      NOT VALID;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'documents'::regclass AND conname = 'documents_portal_columns_check'
  ) THEN
    ALTER TABLE documents ADD CONSTRAINT documents_portal_columns_check
      CHECK (source_id = 'publication.pravo.gov.ru' OR (
        jd_reg_number IS NULL AND jd_reg_date IS NULL AND publication_block_id IS NULL
        AND view_date IS NULL AND has_svg IS NULL AND zip_file_length IS NULL))
      NOT VALID;
  END IF;
END
$$;

ALTER TABLE documents VALIDATE CONSTRAINT documents_eo_number_alias_check;
ALTER TABLE documents VALIDATE CONSTRAINT documents_portal_columns_check;

-- -----------------------------------------------------------------------------
-- 6. consolidated_codes: the country, and the founding-act index under its name
-- -----------------------------------------------------------------------------
ALTER TABLE consolidated_codes ADD COLUMN IF NOT EXISTS country_id INTEGER;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'consolidated_codes'::regclass
      AND conname = 'consolidated_codes_country_id_fkey'
  ) THEN
    ALTER TABLE consolidated_codes ADD CONSTRAINT consolidated_codes_country_id_fkey
      FOREIGN KEY (country_id) REFERENCES countries(id);
  END IF;
END
$$;

UPDATE consolidated_codes SET country_id = (SELECT id FROM countries WHERE code = 'RU')
WHERE country_id IS NULL;

ALTER TABLE consolidated_codes ALTER COLUMN country_id SET NOT NULL;

DO $$
BEGIN
  IF pg_get_indexdef(to_regclass('uq_consolidated_codes_founding_act'))
    LIKE '%USING btree (original_eo_number, original_date) WHERE (original_eo_number IS NOT NULL)' THEN
    DROP INDEX uq_consolidated_codes_founding_act;
  END IF;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_consolidated_codes_founding_act
  ON consolidated_codes (country_id, original_eo_number, original_date)
  WHERE original_eo_number IS NOT NULL;

-- -----------------------------------------------------------------------------
-- 7. Comments
-- -----------------------------------------------------------------------------
COMMENT ON COLUMN countries.code IS
  'ISO 3166-1 alpha-2 code in upper case (ADR 0002 D2), the one stored form, under countries_code_check; compared exactly, never case-folded.';
COMMENT ON COLUMN countries.fts_config IS
  'The PostgreSQL text search configuration this country''s texts are searched with (Russia: russian). A search uses the configuration of the requested country, never a hardcoded one; each configuration has its own index on document_content (ADR 0004 D6).';
COMMENT ON TABLE official_sources IS
  'One row per official source of a country, keyed by (country_id, source_id): the one place where source names live. Holds identity only, not the source''s declaration (licence, horizon, profiles), which stays in the adapter (ADR 0002 D3, ADR 0004 D4). Russia''s publication portal is publication.pravo.gov.ru, the identifier at the time of declaration, never re-derived from a URL.';
COMMENT ON COLUMN official_sources.source_id IS
  'Names one official source within its country (docs/GLOSSARY.md, source_id).';
COMMENT ON COLUMN documents.source_id IS
  'The official source this record comes from; with country_id it refers to official_sources. Part of the key (country_id, source_id, source_doc_id), ADR 0002 D3.';
COMMENT ON COLUMN documents.source_doc_id IS
  'The identifier the source itself gives the document (for publication.pravo.gov.ru its eoNumber), or the exact request URI for a source that numbers nothing; never an identifier synthesised by an adapter (ADR 0002 D4).';
COMMENT ON COLUMN documents.source_doc_id_kind IS
  'native: source_doc_id is the source''s own identifier; request_uri: it is the exact request URI (ADR 0002 D4).';
COMMENT ON COLUMN documents.eo_number IS
  'The publication.pravo.gov.ru eoNumber, kept as Russia''s readable alias of source_doc_id; NULL for every other source. Held equal to source_doc_id by documents_eo_number_alias_check.';
COMMENT ON CONSTRAINT documents_eo_number_alias_check ON documents IS
  'eo_number is set only on records of publication.pravo.gov.ru, equal to their native source_doc_id. The source_id literal publication.pravo.gov.ru is repeated here because a check cannot read another table; official_sources is the place where source names live.';
COMMENT ON CONSTRAINT documents_portal_columns_check ON documents IS
  'The portal columns (jd_reg_number, jd_reg_date, publication_block_id, view_date, has_svg, zip_file_length) are NULL unless source_id is publication.pravo.gov.ru (ADR 0004 D5). The literal is repeated here because a check cannot read another table; official_sources is the place where source names live.';
COMMENT ON COLUMN documents.jd_reg_number IS
  'Ministry of Justice registration number as publication.pravo.gov.ru serves it. A column of that source only, fenced by documents_portal_columns_check: no other source may copy this shape; a new source keeps its own columns in a source extension table keyed by documents.id (ADR 0004 D5).';
COMMENT ON COLUMN documents.jd_reg_date IS
  'Ministry of Justice registration date as publication.pravo.gov.ru serves it. A column of that source only, fenced by documents_portal_columns_check: no other source may copy this shape; a new source keeps its own columns in a source extension table keyed by documents.id (ADR 0004 D5).';
COMMENT ON COLUMN documents.publication_block_id IS
  'The publication.pravo.gov.ru publication block. A column of that source only, fenced by documents_portal_columns_check: no other source may copy this shape; a new source keeps its own columns in a source extension table keyed by documents.id (ADR 0004 D5).';
COMMENT ON COLUMN documents.view_date IS
  'viewDate of the publication.pravo.gov.ru API, DD.MM.YYYY. A column of that source only, fenced by documents_portal_columns_check: no other source may copy this shape; a new source keeps its own columns in a source extension table keyed by documents.id (ADR 0004 D5).';
COMMENT ON COLUMN documents.has_svg IS
  'hasSvg of the publication.pravo.gov.ru API. A column of that source only, fenced by documents_portal_columns_check: no other source may copy this shape; a new source keeps its own columns in a source extension table keyed by documents.id (ADR 0004 D5).';
COMMENT ON COLUMN documents.zip_file_length IS
  'zipFileLength of the publication.pravo.gov.ru API. A column of that source only, fenced by documents_portal_columns_check: no other source may copy this shape; a new source keeps its own columns in a source extension table keyed by documents.id (ADR 0004 D5).';
COMMENT ON COLUMN consolidated_codes.country_id IS
  'The country whose code this is. code stays globally unique: a new country''s code ids carry its own suffix, as Russia''s carry _RF (ADR 0004 D7).';
COMMENT ON INDEX uq_consolidated_codes_founding_act IS
  'A founding act is identified by (country, number, date), never by the number alone: 146-ФЗ is both NK_RF (31.07.1998) and GK_RF_3 (26.11.2001), and two countries may number acts alike. Extended with country_id by migration 016 (ADR 0004 D7).';

COMMIT;
