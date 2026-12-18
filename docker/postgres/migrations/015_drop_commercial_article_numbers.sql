-- =============================================================================
-- 015_drop_commercial_article_numbers.sql
--
-- Removes the schema that held article numbers taken from a commercial copy of
-- the codes (follow-up to issue #176, which removed the code that wrote it).
-- Legal data comes from official sources only (AGENTS.md, CONTRIBUTING.md), and
-- nothing in scripts/ or src/ reads or writes these objects any more.
--
-- Drops:
--   * the table article_number_reference, with its primary key, its indexes
--     (those of 001_fix_article_number_reference.sql and
--     002_add_full_unique_constraint.sql among them) and its id sequence;
--   * the index idx_code_article_versions_consultant_number;
--   * the columns code_article_versions.article_number_consultant and
--     code_article_versions.article_number_pattern, with their comments.
--
-- Where these exist: the public backup law7_backup_20260211_014519 has all of
-- them (article_number_reference with 5,928 rows; both columns empty), and so
-- may a database that ran the removed import code. Neither init.sql nor any
-- earlier migration creates the two columns or that index.
--
-- Rules:
--   * Idempotent: DROP ... IF EXISTS only; a second run, or a run on a database
--     that never had these objects (a fresh database built from init.sql), is a
--     no-op.
--   * DROP TABLE without CASCADE: if another object depends on the table, the
--     migration fails and changes nothing instead of dropping that object too.
--   * Nothing to mirror in init.sql: it creates none of these objects, so a
--     fresh database already ends with the schema this migration leaves.
--   * After it, 001_fix_article_number_reference.sql and
--     002_add_full_unique_constraint.sql fail on every database (the table is
--     gone); do not apply them.
-- =============================================================================

BEGIN;

DROP TABLE IF EXISTS article_number_reference;
DROP SEQUENCE IF EXISTS article_number_reference_id_seq;

DROP INDEX IF EXISTS idx_code_article_versions_consultant_number;
ALTER TABLE code_article_versions
  DROP COLUMN IF EXISTS article_number_consultant,
  DROP COLUMN IF EXISTS article_number_pattern;

COMMIT;
