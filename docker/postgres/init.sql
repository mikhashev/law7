-- Law7 Database Schema
-- PostgreSQL 15+
-- Based on pravo.gov.ru API structure analysis

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";  -- For trigram text search

-- =============================================================================
-- Countries (for multi-country support)
-- =============================================================================
CREATE TABLE IF NOT EXISTS countries (
  id SERIAL PRIMARY KEY,
  code VARCHAR(2) UNIQUE NOT NULL,
  name VARCHAR(100) NOT NULL,
  native_name VARCHAR(100),
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

-- =============================================================================
-- Publication Blocks (from /api/PublicBlocks/)
-- Categories like: president, government, court, subjects, international
-- =============================================================================
CREATE TABLE IF NOT EXISTS publication_blocks (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  short_name VARCHAR(200),
  menu_name VARCHAR(200),
  code VARCHAR(50) UNIQUE NOT NULL,  -- 'president', 'government', 'court', etc.
  description TEXT,
  weight INTEGER,
  is_blocked BOOLEAN DEFAULT FALSE,
  has_children BOOLEAN DEFAULT FALSE,
  is_agencies_of_state_authorities BOOLEAN DEFAULT FALSE,
  image_id VARCHAR(100),
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

-- =============================================================================
-- Signatory Authorities (from /api/SignatoryAuthorities/)
-- Organizations that sign/issue documents
-- =============================================================================
CREATE TABLE IF NOT EXISTS signatory_authorities (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  name VARCHAR(500) NOT NULL,
  code VARCHAR(100),
  description TEXT,
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

-- =============================================================================
-- Document Types (from /api/DocumentTypes/)
-- Types like: federal-law, presidential-decree, government-resolution, etc.
-- =============================================================================
CREATE TABLE IF NOT EXISTS document_types (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  name VARCHAR(200) NOT NULL,
  code VARCHAR(50) UNIQUE,
  description TEXT,
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

-- =============================================================================
-- Categories (from /api/Categories)
-- Additional categorization for documents
-- =============================================================================
CREATE TABLE IF NOT EXISTS categories (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  name VARCHAR(500),
  code VARCHAR(100),
  description TEXT,
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

-- =============================================================================
-- Documents (main table, based on /api/Documents response)
-- =============================================================================
CREATE TABLE IF NOT EXISTS documents (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),

  -- publication.pravo.gov.ru eoNumber. Migration 016 (below) makes the key
  -- (country_id, source_id, source_doc_id) and keeps this as Russia's alias,
  -- nullable for other sources.
  eo_number VARCHAR(50) UNIQUE NOT NULL,

  -- Document names and titles
  title TEXT,                      -- Full title with HTML formatting
  name TEXT,                       -- Short name/description (can be very long)
  complex_name TEXT,               -- Full name with date and number

  -- Document identification
  document_number VARCHAR(100),    -- Number like "28-р"
  document_date DATE,              -- Date of document adoption
  publish_date DATE,               -- Date of publication
  view_date VARCHAR(20),           -- Date in DD.MM.YYYY format

  -- Document metadata
  pages_count INTEGER,
  pdf_file_size BIGINT,
  has_svg BOOLEAN DEFAULT FALSE,
  zip_file_length BIGINT,

  -- Ministry of Justice registration
  jd_reg_number VARCHAR(100),
  jd_reg_date DATE,

  -- Foreign keys
  signatory_authority_id UUID REFERENCES signatory_authorities(id) ON DELETE SET NULL,
  document_type_id UUID REFERENCES document_types(id) ON DELETE SET NULL,
  publication_block_id UUID REFERENCES publication_blocks(id) ON DELETE SET NULL,
  category_id UUID REFERENCES categories(id) ON DELETE SET NULL,
  country_id INTEGER REFERENCES countries(id) ON DELETE CASCADE,

  -- Timestamps
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

-- =============================================================================
-- Document Content (separate table for full text and file URLs)
-- =============================================================================
CREATE TABLE IF NOT EXISTS document_content (
  document_id UUID PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
  full_text TEXT,                   -- Extracted and cleaned text
  raw_text TEXT,                    -- Original extracted text
  text_hash VARCHAR(64),            -- Hash for change detection
  pdf_url TEXT,                     -- URL to download PDF
  html_url TEXT,                    -- URL to HTML version
  updated_at TIMESTAMP DEFAULT NOW()
);

-- =============================================================================
-- Indexes for performance
-- =============================================================================

-- Documents indexes
CREATE INDEX IF NOT EXISTS idx_documents_eo_number ON documents(eo_number);
CREATE INDEX IF NOT EXISTS idx_documents_document_date ON documents(document_date DESC);
CREATE INDEX IF NOT EXISTS idx_documents_publish_date ON documents(publish_date DESC);
CREATE INDEX IF NOT EXISTS idx_documents_signatory_authority ON documents(signatory_authority_id);
CREATE INDEX IF NOT EXISTS idx_documents_document_type ON documents(document_type_id);
CREATE INDEX IF NOT EXISTS idx_documents_publication_block ON documents(publication_block_id);
CREATE INDEX IF NOT EXISTS idx_documents_country ON documents(country_id);

-- Full-text search indexes (Russian and English)
CREATE INDEX IF NOT EXISTS idx_documents_name_trgm ON documents USING gin(name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_documents_title_trgm ON documents USING gin(title gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_documents_complex_name_trgm ON documents USING gin(complex_name gin_trgm_ops);

-- Document content full-text search
CREATE INDEX IF NOT EXISTS idx_document_content_full_text_russian ON document_content
  USING gin(to_tsvector('russian', full_text));
CREATE INDEX IF NOT EXISTS idx_document_content_full_text_english ON document_content
  USING gin(to_tsvector('english', full_text));
CREATE INDEX IF NOT EXISTS idx_document_content_raw_text_trgm ON document_content
  USING gin(raw_text gin_trgm_ops);

-- Reference table indexes
CREATE INDEX IF NOT EXISTS idx_publication_blocks_code ON publication_blocks(code);
CREATE INDEX IF NOT EXISTS idx_signatory_authorities_name ON signatory_authorities(name);
CREATE INDEX IF NOT EXISTS idx_document_types_code ON document_types(code);
CREATE INDEX IF NOT EXISTS idx_categories_code ON categories(code);

-- =============================================================================
-- Views for common queries
-- =============================================================================

-- Recent documents view (last 30 days)
CREATE OR REPLACE VIEW recent_documents AS
SELECT
  d.id,
  d.eo_number,
  d.title,
  d.name,
  d.complex_name,
  d.document_number,
  d.document_date,
  d.publish_date,
  d.pages_count,
  c.code AS country_code,
  pb.code AS publication_block_code,
  pb.short_name AS publication_block_name,
  dt.name AS document_type_name,
  sa.name AS signatory_authority_name
FROM documents d
JOIN countries c ON d.country_id = c.id
LEFT JOIN publication_blocks pb ON d.publication_block_id = pb.id
LEFT JOIN document_types dt ON d.document_type_id = dt.id
LEFT JOIN signatory_authorities sa ON d.signatory_authority_id = sa.id
WHERE d.publish_date >= CURRENT_DATE - INTERVAL '30 days'
ORDER BY d.publish_date DESC;

-- =============================================================================
-- Consolidated codes metadata (tracks base codes)
-- Created here (before "Initial data") because the INSERT below populates it.
-- =============================================================================
CREATE TABLE IF NOT EXISTS consolidated_codes (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  -- NOTE: `code` currently MIXES two levels - a whole code ('UK_RF') and a PART
  -- of a code ('GK_RF' + 'GK_RF_2/3/4' are four founding acts of ONE code;
  -- 'NK_RF' + 'NK_RF_2' are two). Each part carries its own founding act below.
  -- The ELI-style work/expression split is PENDING; nothing is renamed yet.
  code VARCHAR(50) UNIQUE NOT NULL,  -- 'GK_RF', 'TK_RF', etc.
  name VARCHAR(500) NOT NULL,  -- Official name of the code (or of its part), spelled as in the
                               -- founding act title: «Гражданский кодекс Российской Федерации (часть вторая)»
  short_name VARCHAR(100),  -- DISPLAY LABEL ONLY - NOT A KEY AND NOT UNIQUE: «ВК РФ» is the label of
                            -- both VZK_RF (Воздушный) and VDK_RF (Водный). Look up by `code`.
  description TEXT,

  -- Founding official act (see migrations/003_consolidated_codes_official_acts.sql)
  original_eo_number VARCHAR(100),  -- Number of the founding act (e.g. 51-ФЗ), NOT a portal eoNumber.
                                    -- Law numbers restart yearly: key on (number, date), never number alone
                                    -- (146-ФЗ is both NK_RF 31.07.1998 and GK_RF_3 26.11.2001).
  original_date DATE,  -- Date the act is cited by: signing/promulgation date in "от DD.MM.YYYY № N".
                       -- NOT the Duma adoption date, NOT the publication date, NOT the in-force date.
  official_url TEXT,  -- Canonical official URL. WHAT IT POINTS AT VARIES BY ROW - always read
                      -- official_url_kind first (see migrations/004_consolidated_codes_referents.sql).
  official_url_kind VARCHAR(20)
    CHECK (official_url_kind IN ('act_publication', 'code_record')),
    -- Which OBJECT official_url identifies:
    --   'act_publication' = publication.pravo.gov.ru publication of the adopting ACT (only KAS_RF);
    --   'code_record'     = ИПС record of the CODE, i.e. the current consolidated TEXT, not the act.
  ips_document_type VARCHAR(50),  -- Document-type classification of the object at official_url, as its
                                  -- source states it: 'Кодекс' / 'Конституция' / 'Федеральный закон'.
                                  -- A CLASSIFICATION, not the type of the adopting act.
  founding_act_title TEXT,  -- Official designation of the ADOPTING ACT, one convention for every row:
                            -- "<тип акта> от DD.MM.YYYY № <номер> «<официальное наименование кодекса>»",
                            -- тип акта = Федеральный закон (Федеральный конституционный закон where
                            -- applicable); date/number identical to original_date/original_eo_number.
                            -- NOT the ИПС document type. KONST_RF is the sole exception (adopted by
                            -- referendum, no type/date/number): «Конституция Российской Федерации».
  founding_act_eo_number VARCHAR(100),  -- Real portal eoNumber OF THE FOUNDING ACT (works with
                                        -- /file/pdf?eoNumber= and /file/sig?eoNumber=). NULL for every
                                        -- pre-2011 act. An eoNumber of a consolidated TEXT goes to
                                        -- official_text_eo_number, never here.
  official_text_eo_number VARCHAR(100),  -- Portal eoNumber of an officially published CONSOLIDATED TEXT,
                                         -- if any - A DIFFERENT OBJECT FROM THE FOUNDING ACT. Only
                                         -- KONST_RF: 0001202007040001, the official text with the 2020
                                         -- amendments, published 04.07.2020.
  founding_act_status VARCHAR(20) DEFAULT 'unknown'
    CHECK (founding_act_status IN ('known', 'none', 'unknown')),
    -- known = adopting act verified against an official source; none = there is no adopting act with a
    -- number (Constitution, adopted by referendum); unknown = not established yet. Says nothing about
    -- official_text_eo_number, which describes a different object.
  founding_act_published_at DATE,  -- Earliest official publication date verifiable with an exact day
                                   -- (Российская газета / Парламентская газета / pravo.gov.ru).
                                   -- ИПС dates СЗ РФ only by year+issue, so СЗ РФ may precede this.

  -- Consolidation status
  last_amended_date DATE,  -- Date of most recent amendment
  total_amendments INTEGER DEFAULT 0,  -- Total amendments applied
  is_consolidated BOOLEAN DEFAULT FALSE,  -- Whether consolidation is complete
  last_consolidated_at TIMESTAMP,  -- When last consolidation ran
  source VARCHAR(50),  -- Where the base text came from (e.g. 'pravo.gov.ru', 'government.ru')

  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_consolidated_codes_code ON consolidated_codes(code);
CREATE INDEX IF NOT EXISTS idx_consolidated_codes_consolidated ON consolidated_codes(is_consolidated);
CREATE INDEX IF NOT EXISTS idx_consolidated_codes_source ON consolidated_codes(source);

-- A founding act is identified by (number, date), never by the number alone.
-- Permits the expected 146-ФЗ collision (NK_RF 1998 vs GK_RF_3 2001), blocks a
-- genuine duplicate of the same act on two rows.
-- Created here in the form migrations 003 and 004 give it; migration 016 (below)
-- adds consolidated_codes.country_id and redefines this index, under the same
-- name, as (country_id, original_eo_number, original_date), so two countries'
-- acts sharing a number and a date do not collide.
CREATE UNIQUE INDEX IF NOT EXISTS uq_consolidated_codes_founding_act
  ON consolidated_codes (original_eo_number, original_date)
  WHERE original_eo_number IS NOT NULL;

-- Same comments a migrated database carries, so a clean install is not poorer in
-- metadata than an upgraded one. Full rationale: migrations 003 and 004.
COMMENT ON COLUMN consolidated_codes.code IS
  'Identifier that currently mixes a whole code (UK_RF) with a PART of a code (GK_RF/GK_RF_2/3/4 = one code, four founding acts; NK_RF/NK_RF_2 = one code, two). ELI-style work/expression split is pending.';
COMMENT ON COLUMN consolidated_codes.name IS
  'Official name of the code (or of its part) in Russian, spelled as in the founding act title, e.g. «Гражданский кодекс Российской Федерации (часть вторая)».';
COMMENT ON COLUMN consolidated_codes.original_eo_number IS
  'Number of the founding act (e.g. 51-ФЗ), not a portal eoNumber. Federal law numbers restart every year, so always key lookups on (original_eo_number, original_date): 146-ФЗ is both NK_RF (31.07.1998) and GK_RF_3 (26.11.2001).';
COMMENT ON COLUMN consolidated_codes.original_date IS
  'Date the founding act is cited by: the signing/promulgation date in "от DD.MM.YYYY № N" - NOT the Duma adoption date, NOT the publication date (see founding_act_published_at), NOT the in-force date. For KONST_RF: the 12.12.1993 referendum date.';
COMMENT ON COLUMN consolidated_codes.founding_act_status IS
  'known = adopting act verified against an official source; none = there is no adopting act with a number (KONST_RF: the Constitution was adopted by the all-Russian referendum of 12.12.1993); unknown = not established yet. Says nothing about official_text_eo_number, which describes a different object.';
COMMENT ON COLUMN consolidated_codes.founding_act_published_at IS
  'Earliest official publication date verifiable with an exact day (Российская газета / Парламентская газета / pravo.gov.ru). ИПС dates СЗ РФ only by year+issue, so an СЗ РФ publication may precede this by a few days.';
COMMENT ON COLUMN consolidated_codes.short_name IS
  'DISPLAY LABEL ONLY - NOT A KEY AND NOT UNIQUE. «ВК РФ» is the label of both VZK_RF (Воздушный кодекс) and VDK_RF (Водный кодекс). Look codes up by `code`, never by short_name.';
COMMENT ON COLUMN consolidated_codes.official_url IS
  'Canonical official URL for this row. WHAT IT POINTS AT VARIES BY ROW - read official_url_kind before using it: act_publication = the official publication of the adopting act itself; code_record = the ИПС record of the CODE, which shows the current consolidated text, not the act as enacted. Every URL verified HTTP 200 on 2026-09-14.';
COMMENT ON COLUMN consolidated_codes.official_url_kind IS
  'Which object official_url identifies. act_publication = publication.pravo.gov.ru publication of the adopting act (only KAS_RF: the portal covers 2011+ and no earlier founding act has an eoNumber). code_record = pravo.gov.ru/proxy/ips/ record of the code, i.e. the current consolidated text. Never assume: a row without this value has an unclassified URL.';
COMMENT ON COLUMN consolidated_codes.ips_document_type IS
  'Document-type classification of the object at official_url, as its source states it: Кодекс (ИПС record of a code), Конституция (ИПС record of the Constitution), Федеральный закон (portal publication of an adopting act). This is a CLASSIFICATION, not the type of the adopting act - the act that enacted the Civil Code part one is a федеральный закон even though the ИПС record is typed Кодекс.';
COMMENT ON COLUMN consolidated_codes.founding_act_title IS
  'Official designation of the ADOPTING ACT, one convention for every row: "<act type> от DD.MM.YYYY № <number> «<official name of the code>»", act type = Федеральный закон (Федеральный конституционный закон where applicable), date and number identical to original_date/original_eo_number, name as the act itself designates the code - e.g. «Федеральный закон от 30.11.1994 № 51-ФЗ «Гражданский кодекс Российской Федерации (часть первая)»». NOT the ИПС document type (see ips_document_type). KONST_RF is the sole exception: adopted by referendum, no act type, date or number in the title - «Конституция Российской Федерации».';
COMMENT ON COLUMN consolidated_codes.founding_act_eo_number IS
  'Real publication.pravo.gov.ru eoNumber OF THE FOUNDING ACT (usable with /file/pdf?eoNumber= and /file/sig?eoNumber=). NULL for every pre-2011 act: official publication on the portal is normatively in force from 2011 (per the portal description; the enabling act was not re-verified here) and the earliest records found by search on 2026-09-14 were from 2012 - either way the portal holds no artifact for them. An eoNumber of a consolidated TEXT belongs in official_text_eo_number, not here.';
-- Migration 001_add_source_column; code_article_versions.source and its comment come
-- only from that file, since this file does not create that column (README, Known gaps 3).
COMMENT ON COLUMN consolidated_codes.source IS 'Data source: kremlin.ru, government.ru, pravo.gov.ru, etc.';
COMMENT ON COLUMN consolidated_codes.official_text_eo_number IS
  'Portal eoNumber of an officially published CONSOLIDATED TEXT of the code, if any - a DIFFERENT OBJECT from the founding act. Only KONST_RF has one: 0001202007040001, the official text with the amendments approved in the all-Russian vote of 01.07.2020, published 04.07.2020. Never put this value in founding_act_eo_number: the Constitution has no founding act with a number.';
COMMENT ON INDEX uq_consolidated_codes_founding_act IS
  'A founding act is identified by (number, date), never by the number alone: 146-ФЗ is both NK_RF (31.07.1998) and GK_RF_3 (26.11.2001). NO JURISDICTION COLUMN IS INCLUDED because consolidated_codes has none - the table is implicitly Russia-only. Stage 6 debt: a second country adapter MUST add a jurisdiction column and extend this index, otherwise two countries'' acts sharing a number and date will collide.';

-- =============================================================================
-- Initial data
-- =============================================================================

-- Insert Russia as the first country
INSERT INTO countries (code, name, native_name) VALUES
  ('RU', 'Russian Federation', 'Российская Федерация')
ON CONFLICT (code) DO NOTHING;

-- Insert consolidated codes metadata.
--
-- Founding acts verified 2026-09-14 against ИПС «Законодательство России»
-- (pravo.gov.ru/proxy/ips/) and the publication portal; see
-- migrations/003_consolidated_codes_official_acts.sql for the method and for the
-- history of the errors this table used to carry, and
-- migrations/004_consolidated_codes_referents.sql for the referent fixes below.
--
-- THREE DIFFERENT OBJECTS live in these columns - never conflate them:
--   * the ADOPTING ACT: founding_act_title, original_eo_number, original_date,
--     founding_act_eo_number, founding_act_published_at;
--   * what official_url points at, stated by official_url_kind: either that act's
--     official publication ('act_publication' - only KAS_RF) or the ИПС record of
--     the CODE, i.e. its current consolidated text ('code_record' - 22 rows);
--   * an officially published CONSOLIDATED TEXT: official_text_eo_number. Only
--     KONST_RF has one (0001202007040001, the text with the amendments approved
--     on 01.07.2020, published 04.07.2020). It is NOT a founding act - KONST_RF
--     has none, the Constitution was adopted by referendum on 12.12.1993.
--
-- ONE title convention for all 23 rows: "<тип акта> от DD.MM.YYYY № <номер>
-- «<официальное наименование кодекса>»", тип акта = Федеральный закон
-- (Федеральный конституционный закон where applicable). «Кодекс» is the ИПС
-- classification and lives in ips_document_type, not in the title. KONST_RF is
-- the sole exception: «Конституция Российской Федерации», no type/date/number.
--
-- Only KAS_RF has a portal eoNumber for its founding act. Official publication on
-- publication.pravo.gov.ru is normatively in force from 2011 (per the portal's own
-- description; the enabling act was not re-verified here), and the earliest records
-- found by search on 2026-09-14 were from 2012 - either way no pre-2011 act has a
-- portal artifact, so those 22 rows are anchored to their ИПС record instead.
INSERT INTO consolidated_codes (
  code, name, short_name, description, original_eo_number, original_date, official_url, official_url_kind, ips_document_type, founding_act_title, founding_act_eo_number, official_text_eo_number, founding_act_status, founding_act_published_at
) VALUES
  ('KONST_RF', 'Конституция Российской Федерации', 'Конституция', 'Основной закон Российской Федерации', NULL, '1993-12-12', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102027595', 'code_record', 'Конституция', 'Конституция Российской Федерации', NULL, '0001202007040001', 'none', '1993-12-25'),
  ('GK_RF', 'Гражданский кодекс Российской Федерации (часть первая)', 'ГК РФ', 'Основной нормативный акт, регулирующий гражданские правоотношения', '51-ФЗ', '1994-11-30', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102033239', 'code_record', 'Кодекс', 'Федеральный закон от 30.11.1994 № 51-ФЗ «Гражданский кодекс Российской Федерации (часть первая)»', NULL, NULL, 'known', '1994-12-08'),
  ('GK_RF_2', 'Гражданский кодекс Российской Федерации (часть вторая)', 'ГК РФ ч.2', 'Часть 2 Гражданского кодекса', '14-ФЗ', '1996-01-26', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102039276', 'code_record', 'Кодекс', 'Федеральный закон от 26.01.1996 № 14-ФЗ «Гражданский кодекс Российской Федерации (часть вторая)»', NULL, NULL, 'known', '1996-02-10'),
  ('GK_RF_3', 'Гражданский кодекс Российской Федерации (часть третья)', 'ГК РФ ч.3', 'Часть 3 Гражданского кодекса', '146-ФЗ', '2001-11-26', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102073578', 'code_record', 'Кодекс', 'Федеральный закон от 26.11.2001 № 146-ФЗ «Гражданский кодекс Российской Федерации (часть третья)»', NULL, NULL, 'known', '2001-11-28'),
  ('GK_RF_4', 'Гражданский кодекс Российской Федерации (часть четвертая)', 'ГК РФ ч.4', 'Часть 4 Гражданского кодекса', '230-ФЗ', '2006-12-18', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102110716', 'code_record', 'Кодекс', 'Федеральный закон от 18.12.2006 № 230-ФЗ «Гражданский кодекс Российской Федерации (часть четвертая)»', NULL, NULL, 'known', '2006-12-21'),
  ('UK_RF', 'Уголовный кодекс Российской Федерации', 'УК РФ', 'Основной нормативный акт, определяющий преступность и наказуемость деяний', '63-ФЗ', '1996-06-13', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102041891', 'code_record', 'Кодекс', 'Федеральный закон от 13.06.1996 № 63-ФЗ «Уголовный кодекс Российской Федерации»', NULL, NULL, 'known', '1996-06-19'),
  ('TK_RF', 'Трудовой кодекс Российской Федерации', 'ТК РФ', 'Кодекс законов, регулирующих трудовые отношения', '197-ФЗ', '2001-12-30', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102074279', 'code_record', 'Кодекс', 'Федеральный закон от 30.12.2001 № 197-ФЗ «Трудовой кодекс Российской Федерации»', NULL, NULL, 'known', '2001-12-31'),
  ('NK_RF', 'Налоговый кодекс Российской Федерации (часть первая)', 'НК РФ', 'Часть 1 Налогового кодекса', '146-ФЗ', '1998-07-31', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102054722', 'code_record', 'Кодекс', 'Федеральный закон от 31.07.1998 № 146-ФЗ «Налоговый кодекс Российской Федерации (часть первая)»', NULL, NULL, 'known', '1998-08-06'),
  ('NK_RF_2', 'Налоговый кодекс Российской Федерации (часть вторая)', 'НК РФ ч.2', 'Часть 2 Налогового кодекса', '117-ФЗ', '2000-08-05', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102067058', 'code_record', 'Кодекс', 'Федеральный закон от 05.08.2000 № 117-ФЗ «Налоговый кодекс Российской Федерации (часть вторая)»', NULL, NULL, 'known', '2000-08-10'),
  ('KoAP_RF', 'Кодекс Российской Федерации об административных правонарушениях', 'КоАП РФ', 'Основной нормативный акт, регулирующий административную ответственность', '195-ФЗ', '2001-12-30', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102074277', 'code_record', 'Кодекс', 'Федеральный закон от 30.12.2001 № 195-ФЗ «Кодекс Российской Федерации об административных правонарушениях»', NULL, NULL, 'known', '2001-12-31'),
  ('SK_RF', 'Семейный кодекс Российской Федерации', 'СК РФ', 'Кодекс, регулирующий семейные отношения', '223-ФЗ', '1995-12-29', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102038925', 'code_record', 'Кодекс', 'Федеральный закон от 29.12.1995 № 223-ФЗ «Семейный кодекс Российской Федерации»', NULL, NULL, 'known', '1996-01-27'),
  ('ZhK_RF', 'Жилищный кодекс Российской Федерации', 'ЖК РФ', 'Кодекс, регулирующий жилищные отношения', '188-ФЗ', '2004-12-29', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102090645', 'code_record', 'Кодекс', 'Федеральный закон от 29.12.2004 № 188-ФЗ «Жилищный кодекс Российской Федерации»', NULL, NULL, 'known', '2005-01-12'),
  ('ZK_RF', 'Земельный кодекс Российской Федерации', 'ЗК РФ', 'Основной нормативный акт, регулирующий земельные отношения', '136-ФЗ', '2001-10-25', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102073184', 'code_record', 'Кодекс', 'Федеральный закон от 25.10.2001 № 136-ФЗ «Земельный кодекс Российской Федерации»', NULL, NULL, 'known', '2001-10-30'),
  ('APK_RF', 'Арбитражный процессуальный кодекс Российской Федерации', 'АПК РФ', 'Кодекс, регулирующий судопроизводство в арбитражных судах', '95-ФЗ', '2002-07-24', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102079219', 'code_record', 'Кодекс', 'Федеральный закон от 24.07.2002 № 95-ФЗ «Арбитражный процессуальный кодекс Российской Федерации»', NULL, NULL, 'known', '2002-07-27'),
  ('GPK_RF', 'Гражданский процессуальный кодекс Российской Федерации', 'ГПК РФ', 'Кодекс, регулирующий судопроизводство в судах общей юрисдикции', '138-ФЗ', '2002-11-14', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102078828', 'code_record', 'Кодекс', 'Федеральный закон от 14.11.2002 № 138-ФЗ «Гражданский процессуальный кодекс Российской Федерации»', NULL, NULL, 'known', '2002-11-20'),
  ('UPK_RF', 'Уголовно-процессуальный кодекс Российской Федерации', 'УПК РФ', 'Кодекс, регулирующий уголовное судопроизводство', '174-ФЗ', '2001-12-18', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102073942', 'code_record', 'Кодекс', 'Федеральный закон от 18.12.2001 № 174-ФЗ «Уголовно-процессуальный кодекс Российской Федерации»', NULL, NULL, 'known', '2001-12-22'),
  ('BK_RF', 'Бюджетный кодекс Российской Федерации', 'БК РФ', 'Кодекс, регулирующий бюджетные отношения', '145-ФЗ', '1998-07-31', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102054721', 'code_record', 'Кодекс', 'Федеральный закон от 31.07.1998 № 145-ФЗ «Бюджетный кодекс Российской Федерации»', NULL, NULL, 'known', '1998-08-12'),
  ('GRK_RF', 'Градостроительный кодекс Российской Федерации', 'ГрК РФ', 'Кодекс, регулирующий градостроительную деятельность', '190-ФЗ', '2004-12-29', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102090643', 'code_record', 'Кодекс', 'Федеральный закон от 29.12.2004 № 190-ФЗ «Градостроительный кодекс Российской Федерации»', NULL, NULL, 'known', '2004-12-30'),
  ('UIK_RF', 'Уголовно-исполнительный кодекс Российской Федерации', 'УИК РФ', 'Кодекс, регулирующий исполнение уголовных наказаний', '1-ФЗ', '1997-01-08', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102045146', 'code_record', 'Кодекс', 'Федеральный закон от 08.01.1997 № 1-ФЗ «Уголовно-исполнительный кодекс Российской Федерации»', NULL, NULL, 'known', '1997-01-16'),
  ('VZK_RF', 'Воздушный кодекс Российской Федерации', 'ВК РФ', 'Кодекс, регулирующий использование воздушного пространства', '60-ФЗ', '1997-03-19', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102046246', 'code_record', 'Кодекс', 'Федеральный закон от 19.03.1997 № 60-ФЗ «Воздушный кодекс Российской Федерации»', NULL, NULL, 'known', '1997-03-26'),
  ('VDK_RF', 'Водный кодекс Российской Федерации', 'ВК РФ', 'Кодекс, регулирующий водные отношения', '74-ФЗ', '2006-06-03', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102107048', 'code_record', 'Кодекс', 'Федеральный закон от 03.06.2006 № 74-ФЗ «Водный кодекс Российской Федерации»', NULL, NULL, 'known', '2006-06-08'),
  ('LK_RF', 'Лесной кодекс Российской Федерации', 'ЛК РФ', 'Кодекс, регулирующий лесные отношения', '200-ФЗ', '2006-12-04', 'http://pravo.gov.ru/proxy/ips/?docbody=&nd=102110364', 'code_record', 'Кодекс', 'Федеральный закон от 04.12.2006 № 200-ФЗ «Лесной кодекс Российской Федерации»', NULL, NULL, 'known', '2006-12-08'),
  ('KAS_RF', 'Кодекс административного судопроизводства Российской Федерации', 'КАС РФ', 'Кодекс, регулирующий административное судопроизводство', '21-ФЗ', '2015-03-08', 'http://publication.pravo.gov.ru/document/0001201503090041', 'act_publication', 'Федеральный закон', 'Федеральный закон от 08.03.2015 № 21-ФЗ «Кодекс административного судопроизводства Российской Федерации»', '0001201503090041', NULL, 'known', '2015-03-09')
ON CONFLICT (code) DO NOTHING;

-- Insert publication blocks (from API sample data)
INSERT INTO publication_blocks (id, short_name, menu_name, code, description, weight, is_blocked, has_children, is_agencies_of_state_authorities, image_id) VALUES
  ('e94b6872-dcac-414f-b2f1-a538d13a12a0', 'Президент Российской Федерации', 'Президент Российской Федерации', 'president', 'Законы Российской Федерации о поправке к Конституции Российской Федерации, федеральные конституционные законы, федеральные законы, указы Президента Российской Федерации, распоряжения Президента Российской Федерации', 1000, false, false, false, '11f3a3c0-3cbc-4748-85e1-0df692e7138e'),
  ('a30c9c82-4a21-48ab-a41d-d1891a10962c', 'Федеральное Собрание Российской Федерации', 'Федеральное Собрание Российской Федерации', 'assembly', 'Акты палат Федерального Собрания, принятые по вопросам, отнесенным к ведению палат частью 1 статьи 102 и частью 1 статьи 103 Конституции Российской Федерации', 998, false, true, false, NULL),
  ('19bb10cd-32f3-4632-8303-c94dd5f45359', 'Правительство Российской Федерации', 'Правительство Российской Федерации', 'government', 'Правовые акты Правительства Российской Федерации', 997, false, false, false, 'a90a3a19-f8b3-42d1-b9b3-d04a9dced979'),
  ('28bdeebd-e2cf-45ce-8d2a-2bc1aaadd7fc', 'ФОИВ и ФГО РФ', 'ФОИВ и ФГО РФ', 'federal_authorities', 'Правовые акты федеральных органов исполнительной власти и федеральных государственных органов Российской Федерации', 996, false, false, true, 'f19826f2-19e8-4d75-9ae4-476adc52df92'),
  ('b85249b6-f6e6-4562-a783-90ea989af2db', 'Конституционный Суд Российской Федерации', 'Конституционный Суд Российской Федерации', 'court', 'Постановления Конституционного Суда Российской Федерации, определения Конституционного Суда Российской Федерации и иные решения Конституционного Суда Российской Федерации', 995, false, false, false, 'dee8984d-05e3-4903-8bfb-cff7eb27566a'),
  ('022fd55f-9f60-481e-a636-56d74b9ca759', 'ОГВ Субъектов РФ', 'ОГВ Субъектов РФ', 'subjects', 'Законы и иные правовые акты субъектов Российской Федерации', 994, false, false, true, 'e12a919d-54c2-4053-90a3-53fa63ad0de5'),
  ('c79f71a1-c367-4e9d-a8b2-046cc8a1673f', 'Международные Договоры Российской Федерации', 'Международные Договоры Российской Федерации', 'international', 'Международные договоры, вступившие в силу для Российской Федерации, временно применяемые международные договоры Российской Федерации', 993, false, false, false, 'd64b7e9f-8da3-4c97-a74c-69f5fa9e1790'),
  ('f3ddeeb2-0bb5-4f28-989b-e0e8dead6e63', 'Совет Безопасности ООН', 'Совет Безопасности ООН', 'un_securitycouncil', 'Резолюции Совета Безопасности Организации Объединённых Наций', 992, false, false, false, 'fc404e31-1cb1-45cf-8cde-d7efa3faad2e')
ON CONFLICT (code) DO NOTHING;

-- =============================================================================
-- Functions and triggers
-- =============================================================================

-- Function to update updated_at timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END;
$$ language 'plpgsql';

-- Create triggers for updated_at
CREATE TRIGGER update_countries_updated_at BEFORE UPDATE ON countries
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_publication_blocks_updated_at BEFORE UPDATE ON publication_blocks
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_signatory_authorities_updated_at BEFORE UPDATE ON signatory_authorities
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_document_types_updated_at BEFORE UPDATE ON document_types
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_categories_updated_at BEFORE UPDATE ON categories
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_documents_updated_at BEFORE UPDATE ON documents
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_document_content_updated_at BEFORE UPDATE ON document_content
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- =============================================================================
-- Source provenance (migration 013_source_provenance.sql, issue #103)
-- Mirrors docker/postgres/migrations/013_source_provenance.sql statement for
-- statement; scripts/test/test_source_provenance_sql.py keeps the two equal.
-- Vocabulary: docs/GLOSSARY.md. NULL means "not measured", never "unsigned".
-- =============================================================================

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
  'The bytes as received, kept in the database; intended for detached signatures. NULL means not kept here (see bytes_uri), never "unsigned" or "empty". When present its length equals source_bytes_len.';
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
  'Whether the digest inside the signature matches the content bytes: content_bound (they match), not_bound (they do not), not_measured (not checked, for example an unsupported digest algorithm or no signature served; not a failure).';
COMMENT ON COLUMN signature_checks.chain_validation IS
  'Certificate chain and revocation validation: not_performed. Widened by a later migration when a chain validator exists.';
COMMENT ON COLUMN signature_checks.signer_authority IS
  'observed: the signer''s certificate fields were read and stored in signer_observed as they are, never judged entitled to publish; not_measured: not read. signer_observed is present exactly when this is observed.';
COMMENT ON COLUMN signature_checks.signer_observed IS
  'The signer certificate fields as observed (subject, issuer, serial number, validity, ...), never judged. NULL means not observed; present exactly when signer_authority is observed.';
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

-- =============================================================================
-- Signature check reason (migration 014_signature_check_reason.sql, issue #104)
-- Mirrors docker/postgres/migrations/014_signature_check_reason.sql statement for
-- statement; scripts/test/test_signature_check_reason_sql.py keeps the two equal.
-- =============================================================================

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

-- =============================================================================
-- Consolidation Engine Tables
-- =============================================================================

-- Consolidated code article versions (snapshots for version history)
CREATE TABLE IF NOT EXISTS code_article_versions (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  code_id VARCHAR(50) NOT NULL,  -- 'GK_RF', 'TK_RF', 'UK_RF', etc.
  article_number VARCHAR(50) NOT NULL,  -- '123', '124', etc.
  version_date DATE NOT NULL,  -- Effective date of this version
  article_text TEXT NOT NULL,  -- Full article text
  article_title TEXT,  -- Article title/heading

  -- Amendment that created this version
  amendment_eo_number VARCHAR(100),  -- Source amendment document
  amendment_date DATE,  -- Date of amendment

  -- Status tracking
  is_current BOOLEAN DEFAULT TRUE,  -- Whether this is the current version
  is_repealed BOOLEAN DEFAULT FALSE,  -- Whether article is repealed
  repealed_date DATE,  -- When article was repealed

  -- Change detection
  text_hash VARCHAR(64),  -- Hash of article text for comparison

  created_at TIMESTAMP DEFAULT NOW(),

  -- Unique constraint: one version per article per date
  CONSTRAINT code_article_versions_unique UNIQUE (code_id, article_number, version_date)
);

-- Amendment applications (audit log for consolidation process)
CREATE TABLE IF NOT EXISTS amendment_applications (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  amendment_eo_number VARCHAR(100) NOT NULL,  -- The amendment document
  code_id VARCHAR(50) NOT NULL,  -- Code being amended

  -- What was changed
  articles_affected TEXT[],  -- List of article numbers affected ['123', '456']
  articles_added TEXT[],  -- Articles that were added
  articles_modified TEXT[],  -- Articles that were modified
  articles_repealed TEXT[],  -- Articles that were repealed

  -- Change metadata
  amendment_type VARCHAR(50),  -- 'addition', 'modification', 'repeal', 'mixed'
  amendment_date DATE,  -- When amendment takes effect

  -- Processing status
  status VARCHAR(50) DEFAULT 'pending',  -- 'pending', 'applied', 'failed', 'conflict'
  error_message TEXT,  -- Error details if failed
  applied_at TIMESTAMP,  -- When application was processed

  created_at TIMESTAMP DEFAULT NOW()
);

-- Note: consolidated_codes is created earlier, above "Initial data",
-- since that section INSERTs into it.

-- Indexes for consolidation tables
CREATE INDEX IF NOT EXISTS idx_code_article_versions_code_article ON code_article_versions(code_id, article_number);
CREATE INDEX IF NOT EXISTS idx_code_article_versions_code_current ON code_article_versions(code_id, is_current);
CREATE INDEX IF NOT EXISTS idx_code_article_versions_version_date ON code_article_versions(version_date);
CREATE INDEX IF NOT EXISTS idx_code_article_versions_code_date ON code_article_versions(code_id, article_number, version_date);

CREATE INDEX IF NOT EXISTS idx_amendment_applications_eo_number ON amendment_applications(amendment_eo_number);
CREATE INDEX IF NOT EXISTS idx_amendment_applications_code_id ON amendment_applications(code_id);
CREATE INDEX IF NOT EXISTS idx_amendment_applications_status ON amendment_applications(status);
CREATE INDEX IF NOT EXISTS idx_amendment_applications_date ON amendment_applications(amendment_date);

-- Trigger for consolidated_codes updated_at
CREATE TRIGGER update_consolidated_codes_updated_at BEFORE UPDATE ON consolidated_codes
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- =============================================================================
-- Court Decisions System
-- =============================================================================

-- Courts metadata (reference table for court information)
CREATE TABLE IF NOT EXISTS courts (
  id VARCHAR(50) PRIMARY KEY,  -- court code (e.g., 'ASGM' for Arbitration Court of Moscow)
  name TEXT NOT NULL,  -- Full court name
  name_short VARCHAR(200),  -- Short name
  court_type VARCHAR(50) NOT NULL,  -- 'arbitration', 'general', 'supreme', 'constitutional'
  url TEXT,  -- Official court website
  jurisdiction TEXT,  -- Geographic or subject jurisdiction
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

-- Court decisions (main table for storing court decisions)
CREATE TABLE IF NOT EXISTS court_decisions (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),

  -- Foreign keys
  country_id INTEGER REFERENCES countries(id) ON DELETE CASCADE,
  court_id VARCHAR(50) REFERENCES courts(id) ON DELETE SET NULL,

  -- Case identification
  case_number VARCHAR(255) NOT NULL,  -- e.g., 'А40-12345/2023'
  decision_date DATE NOT NULL,  -- Date of decision

  -- Court and case information
  court_name TEXT NOT NULL,  -- Denormalized court name for performance
  case_type VARCHAR(100),  -- Type of case (e.g., 'economic_dispute', 'civil', 'criminal')
  instance VARCHAR(50),  -- Court instance ('first', 'appeal', 'cassation', 'supreme')

  -- Decision content
  decision_text TEXT,  -- Full text of the decision
  summary TEXT,  -- Summary/abstract (for embeddings)

  -- Source information
  source_url TEXT,  -- URL to original decision
  source_type VARCHAR(50),  -- 'pravo_api', 'kad_scraper', 'sudrf_scraper', 'vsrf_scraper'

  -- Text hash for change detection
  text_hash VARCHAR(64),

  -- Timestamps
  publish_date DATE,  -- Date decision was published
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW(),

  -- Unique constraint on case number (may need adjustment for different court systems)
  CONSTRAINT court_decisions_case_unique UNIQUE (case_number, court_id)
);

-- Article references from court decisions (links decisions to legal articles)
CREATE TABLE IF NOT EXISTS court_decision_article_references (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),

  -- Foreign key to court decision
  court_decision_id UUID NOT NULL REFERENCES court_decisions(id) ON DELETE CASCADE,

  -- Article being referenced
  code_id VARCHAR(50) NOT NULL,  -- e.g., 'GK_RF', 'UK_RF', 'TK_RF'
  article_number VARCHAR(50) NOT NULL,  -- e.g., '123', '124.1', '15-3'

  -- Reference context
  reference_context TEXT,  -- Excerpt showing how article was interpreted
  reference_type VARCHAR(50),  -- 'cited', 'interpreted', 'applied', 'distinguished'

  -- Position in decision (for locating the reference)
  position_in_text INTEGER,  -- Character position where reference appears

  created_at TIMESTAMP DEFAULT NOW()
);

-- Indexes for court decision tables
CREATE INDEX IF NOT EXISTS idx_court_decisions_country_id ON court_decisions(country_id);
CREATE INDEX IF NOT EXISTS idx_court_decisions_court_id ON court_decisions(court_id);
CREATE INDEX IF NOT EXISTS idx_court_decisions_decision_date ON court_decisions(decision_date DESC);
CREATE INDEX IF NOT EXISTS idx_court_decisions_case_number ON court_decisions(case_number);
CREATE INDEX IF NOT EXISTS idx_court_decisions_case_type ON court_decisions(case_type);
CREATE INDEX IF NOT EXISTS idx_court_decisions_instance ON court_decisions(instance);
CREATE INDEX IF NOT EXISTS idx_court_decisions_source_type ON court_decisions(source_type);

-- Full-text search indexes for court decisions (Russian and English)
CREATE INDEX IF NOT EXISTS idx_court_decisions_text_trgm ON court_decisions USING gin(decision_text gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_court_decisions_summary_trgm ON court_decisions USING gin(summary gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_court_decisions_full_text_russian ON court_decisions
  USING gin(to_tsvector('russian', decision_text));
CREATE INDEX IF NOT EXISTS idx_court_decisions_full_text_english ON court_decisions
  USING gin(to_tsvector('english', decision_text));

-- Indexes for article references
CREATE INDEX IF NOT EXISTS idx_court_decision_article_refs_decision_id ON court_decision_article_references(court_decision_id);
CREATE INDEX IF NOT EXISTS idx_court_decision_article_refs_code_article ON court_decision_article_references(code_id, article_number);
CREATE INDEX IF NOT EXISTS idx_court_decision_article_refs_code_id ON court_decision_article_references(code_id);
CREATE INDEX IF NOT EXISTS idx_court_decision_article_refs_reference_type ON court_decision_article_references(reference_type);

-- Indexes for courts
CREATE INDEX IF NOT EXISTS idx_courts_court_type ON courts(court_type);
CREATE INDEX IF NOT EXISTS idx_courts_name_trgm ON courts USING gin(name gin_trgm_ops);

-- Triggers for updated_at
CREATE TRIGGER update_courts_updated_at BEFORE UPDATE ON courts
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_court_decisions_updated_at BEFORE UPDATE ON court_decisions
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- =============================================================================
-- View: Court decisions with article references
-- =============================================================================
CREATE OR REPLACE VIEW court_decisions_with_articles AS
SELECT
  cd.id,
  cd.case_number,
  cd.decision_date,
  cd.court_name,
  cd.case_type,
  cd.instance,
  cd.summary,
  cd.source_url,
  c.code AS country_code,
  ct.court_type,
  COALESCE(
    json_agg(
      json_build_object(
        'code_id', ref.code_id,
        'article_number', ref.article_number,
        'reference_type', ref.reference_type,
        'reference_context', ref.reference_context
      ) ORDER BY ref.code_id, ref.article_number
    ) FILTER (WHERE ref.id IS NOT NULL),
    '[]'::json
  ) AS article_references
FROM court_decisions cd
JOIN countries c ON cd.country_id = c.id
LEFT JOIN courts ct ON cd.court_id = ct.id
LEFT JOIN court_decision_article_references ref ON cd.id = ref.court_decision_id
GROUP BY
  cd.id, cd.case_number, cd.decision_date, cd.court_name, cd.case_type,
  cd.instance, cd.summary, cd.source_url, c.code, ct.court_type;

-- =============================================================================
-- Schema generalisation (migration 016_schema_generalisation.sql, issue #110)
-- Mirrors docker/postgres/migrations/016_schema_generalisation.sql statement for
-- statement; scripts/test/test_schema_generalisation_sql.py keeps the two equal.
-- ADR docs/adr/0004-schema-generalisation.md. On a fresh database the refusals
-- and backfills meet nothing to refuse or fill; they matter on an older one.
-- =============================================================================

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

-- =============================================================================
-- Helper functions
-- =============================================================================

-- Function to normalize document text (remove extra whitespace, etc.)
CREATE OR REPLACE FUNCTION normalize_text(text TEXT)
RETURNS TEXT AS $$
BEGIN
  IF text IS NULL THEN
    RETURN NULL;
  END IF;

  -- Replace multiple whitespace with single space
  RETURN regexp_replace(
    regexp_replace(text, E'[\\n\\r\\t]+', ' ', 'g'),
    E'\\s+', ' ', 'g'
  );
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- =============================================================================
-- Grant permissions (uncomment and adjust username as needed)
-- =============================================================================
-- GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO law7;
-- GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO law7;
-- GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO law7;
