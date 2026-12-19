/**
 * PostgreSQL Client for Law7 MCP Server
 * Handles database connections and queries for legal documents
 */

import pg, { Pool, PoolClient } from 'pg';
import { config } from '../config.js';
import {
  COUNTRY_CODE_PATTERN,
  CountryMismatchError,
  CountryRequiredError,
  InvalidCountryCodeError,
  InvalidFtsConfigError,
  UnknownCountryCodeError,
  UnknownCountryIdError,
} from './country-errors.js';

export {
  CountryMismatchError,
  CountryRequiredError,
  InvalidCountryCodeError,
  InvalidFtsConfigError,
  UnknownCountryCodeError,
  UnknownCountryIdError,
} from './country-errors.js';

// Query result types
export interface Document {
  id: string;
  /**
   * The publication.pravo.gov.ru eoNumber, Russia's alias of `source_doc_id`;
   * NULL for a record of any other source (migration 016, ADR 0004 D3).
   */
  eo_number: string | null;
  title: string | null;
  name: string | null;
  complex_name: string | null;
  document_number: string | null;
  document_date: Date | null;
  publish_date: Date | null;
  pages_count: number | null;
  pdf_file_size: number | null;
  signatory_authority_id: string | null;
  document_type_id: string | null;
  publication_block_id: string | null;
  country_id: number;
  jd_reg_number: string | null;
  jd_reg_date: Date | null;
  created_at: Date;
  updated_at: Date;
}

export interface DocumentContent {
  document_id: string;
  full_text: string | null;
  raw_text: string | null;
  pdf_url: string | null;
  html_url: string | null;
  text_hash: string | null;
  updated_at: Date;
}

export interface SignatoryAuthority {
  id: string;
  name: string | null;
  code: string | null;
  description: string | null;
}

export interface DocumentType {
  id: string;
  name: string | null;
  code: string | null;
  description: string | null;
}

export interface PublicationBlock {
  id: string;
  short_name: string | null;
  code: string | null;
  description: string | null;
}

// Singleton pool instance
let pool: Pool | null = null;

/**
 * Get or create the PostgreSQL connection pool
 */
export function getPool(): Pool {
  if (!pool) {
    pool = new Pool({
      user: config.db.user,
      host: config.db.host,
      port: config.db.port,
      database: config.db.database,
      password: config.db.password,
      max: 20, // Maximum pool size
      idleTimeoutMillis: 30000, // Close idle clients after 30 seconds
      connectionTimeoutMillis: 2000, // Return an error after 2 seconds if connection could not be established
    });

    pool.on('error', (err) => {
      console.error('Unexpected error on idle client', err);
      process.exit(-1);
    });
  }

  return pool;
}

/**
 * Execute a SQL query and return all rows
 */
export async function query<T = any>(text: string, params?: any[]): Promise<T[]> {
  const pool = getPool();
  const start = Date.now();

  try {
    const res = await pool.query(text, params);
    const duration = Date.now() - start;

    if (config.logging.level === 'debug') {
      console.log('Executed query', { text, duration, rows: res.rowCount });
    }

    return res.rows as T[];
  } catch (error) {
    console.error('Query error', { text, error });
    throw error;
  }
}

/**
 * Get a document by eo_number
 */
export async function getDocumentByEoNumber(eoNumber: string): Promise<(Document & DocumentContent) | null> {
  const text = `
    SELECT
      d.*,
      dc.full_text,
      dc.raw_text,
      dc.pdf_url,
      dc.html_url,
      dc.text_hash
    FROM documents d
    LEFT JOIN document_content dc ON d.id = dc.document_id
    WHERE d.eo_number = $1
  `;

  const results = await query<Document & DocumentContent>(text, [eoNumber]);
  return results[0] || null;
}

/**
 * Get multiple documents by eo_numbers
 */
export async function getDocumentsByEoNumbers(eoNumbers: string[]): Promise<(Document & DocumentContent)[]> {
  if (eoNumbers.length === 0) return [];

  const text = `
    SELECT
      d.*,
      dc.full_text,
      dc.raw_text,
      dc.pdf_url,
      dc.html_url,
      dc.text_hash
    FROM documents d
    LEFT JOIN document_content dc ON d.id = dc.document_id
    WHERE d.eo_number = ANY($1)
  `;

  return query<Document & DocumentContent>(text, [eoNumbers]);
}

/**
 * Internal helper: search with specific tsquery function
 */
async function searchWithTsQuery(
  searchText: string,
  queryFunction: 'plainto_tsquery' | 'to_tsquery',
  limit: number,
  ftsConfig: FtsConfig,
  countryId?: number
): Promise<(Document & DocumentContent)[]> {
  // The configuration is a literal, not a parameter, so that the expression
  // index of its language (for Russia idx_document_content_full_text_russian,
  // to_tsvector('russian', full_text)) matches; checkFtsConfig has vouched for it.
  const text = `
    SELECT
      d.*,
      dc.full_text,
      dc.raw_text,
      dc.pdf_url,
      dc.html_url,
      dc.text_hash,
      ts_rank(to_tsvector('${ftsConfig.name}', dc.full_text), ${queryFunction}('${ftsConfig.name}', $1)) as rank
    FROM documents d
    LEFT JOIN document_content dc ON d.id = dc.document_id
    WHERE to_tsvector('${ftsConfig.name}', dc.full_text) @@ ${queryFunction}('${ftsConfig.name}', $1)
    ${countryId !== undefined ? 'AND d.country_id = $2' : ''}
    ORDER BY rank DESC
    LIMIT $${countryId !== undefined ? 3 : 2}
  `;

  // The filter depends on whether a country was requested, not on whether its id
  // is truthy: an id of 0 must still narrow the search (issue #172).
  const params = countryId !== undefined
    ? [searchText, countryId, limit]
    : [searchText, limit];

  return query<Document & DocumentContent>(text, params);
}

/**
 * Search documents by text content using full-text search
 *
 * Implements OR fallback: tries exact AND match first, falls back to OR if no results
 * @param searchText Search query text
 * @param limit Maximum results to return
 * @param countryId Numeric country ID (deprecated, use countryCode)
 * @param countryCode Country code (ISO 3166-1 alpha-2, e.g., "RU")
 * @throws UnknownCountryCodeError when countryCode is not in `countries`; no
 *   document query is run
 * @throws CountryMismatchError when countryId and countryCode disagree
 * @throws InvalidCountryCodeError when countryCode is not two ASCII letters; no
 *   query is run
 * @throws UnknownCountryIdError when countryId alone is given and is not in `countries`
 * @throws CountryRequiredError when no country is given and `countries` does not
 *   hold exactly one
 * @throws InvalidFtsConfigError when the country's text search configuration
 *   cannot be written into SQL text; no document query is run
 */
export async function searchDocuments(
  searchText: string,
  limit: number = 10,
  countryId?: number,
  countryCode?: string
): Promise<(Document & DocumentContent)[]> {
  const effectiveCountryId = await resolveCountryId(countryId, countryCode);
  const ftsConfig = await getSearchFtsConfig(effectiveCountryId, countryCode);

  // Try exact match first (AND logic via plainto_tsquery)
  let results = await searchWithTsQuery(searchText, 'plainto_tsquery', limit, ftsConfig, effectiveCountryId);

  // Fallback to OR if no results found
  if (results.length === 0) {
    const orTerms = searchText
      .trim()
      .split(/\s+/)
      .filter(t => t.length > 0)
      .join(' | ');

    if (orTerms) {
      results = await searchWithTsQuery(orTerms, 'to_tsquery', limit, ftsConfig, effectiveCountryId);
    }
  }

  return results;
}

/**
 * Get documents by date range
 */
export async function getDocumentsByDateRange(
  startDate: string,
  endDate: string,
  limit: number = 100
): Promise<(Document & DocumentContent)[]> {
  const text = `
    SELECT
      d.*,
      dc.full_text,
      dc.raw_text,
      dc.pdf_url,
      dc.html_url,
      dc.text_hash
    FROM documents d
    LEFT JOIN document_content dc ON d.id = dc.document_id
    WHERE d.document_date >= $1 AND d.document_date <= $2
    ORDER BY d.document_date DESC
    LIMIT $3
  `;

  return query<Document & DocumentContent>(text, [startDate, endDate, limit]);
}

/** Two ASCII letters, either case: the shape of an ISO 3166-1 alpha-2 code. */
const COUNTRY_CODE_SHAPE = new RegExp(COUNTRY_CODE_PATTERN);

/**
 * Get country ID from country code (ISO 3166-1 alpha-2)
 *
 * `countries.code` holds two upper-case letters (migration 016), compared
 * exactly. The only normalisation is the case of a well-formed input, which the
 * MCP contract already promises; anything else is refused, never folded into a
 * match (ADR 0004 D1).
 * @param countryCode Country code, either case (e.g., "RU" or "ru")
 * @returns Country ID or null if not found
 * @throws InvalidCountryCodeError when countryCode is not two ASCII letters; no
 *   query is run
 */
export async function getCountryIdFromCode(countryCode: string): Promise<number | null> {
  if (!COUNTRY_CODE_SHAPE.test(countryCode)) {
    throw new InvalidCountryCodeError(countryCode);
  }
  const text = 'SELECT id FROM countries WHERE code = $1';
  const results = await query<{ id: number }>(text, [countryCode.toUpperCase()]);
  return results[0]?.id ?? null;
}

/** The pattern a text search configuration name must match to enter SQL text. */
const FTS_CONFIG_NAME = /^[a-z][a-z0-9_]*$/;

declare const ftsConfigChecked: unique symbol;

/** A text search configuration name that checkFtsConfig has vouched for. */
type FtsConfig = { readonly name: string; readonly [ftsConfigChecked]: true };

/**
 * Vouch for a stored text search configuration before it enters SQL text: it
 * must match `^[a-z][a-z0-9_]*$` (no quote, dot or schema qualification can
 * pass), checked before any query, and PostgreSQL must list it in
 * `pg_ts_config`, visible on the search path so that the unqualified name means
 * that configuration (ADR 0004 D6).
 * @param country how the refusal names the country, e.g. "country RU"
 * @throws InvalidFtsConfigError otherwise
 */
async function checkFtsConfig(country: string, stored: string): Promise<FtsConfig> {
  // RegExp.test coerces its argument, and "null" or "undefined" match the
  // pattern; a value that is not a string is refused here, before any query.
  if (typeof stored !== 'string' || !FTS_CONFIG_NAME.test(stored)) {
    throw new InvalidFtsConfigError(country, stored, 'pattern');
  }
  const known = await query(
    'SELECT 1 FROM pg_ts_config WHERE cfgname = $1 AND pg_ts_config_is_visible(oid)',
    [stored]
  );
  if (known.length === 0) {
    throw new InvalidFtsConfigError(country, stored, 'unknown');
  }
  return { name: stored } as FtsConfig;
}

/**
 * The text search configuration a document search uses: that of the requested
 * country, read from `countries.fts_config`; with no country requested, that of
 * the only country held, and a refusal when `countries` holds several or none
 * (ADR 0004 D6 (i)).
 * @param countryId the resolved id, or undefined when no country was requested
 * @param countryCode the requested code, if any, to name it in a refusal
 */
async function getSearchFtsConfig(countryId?: number, countryCode?: string): Promise<FtsConfig> {
  if (countryId !== undefined) {
    const rows = await query<{ fts_config: string }>(
      'SELECT fts_config::text AS fts_config FROM countries WHERE id = $1',
      [countryId]
    );
    if (rows.length === 0) {
      throw new UnknownCountryIdError(countryId);
    }
    const country = countryCode !== undefined
      ? `country ${countryCode.toUpperCase()}`
      : `country_id ${countryId}`;
    return checkFtsConfig(country, rows[0].fts_config);
  }

  const rows = await query<{ code: string; fts_config: string }>(
    'SELECT code, fts_config::text AS fts_config FROM countries ORDER BY code'
  );
  if (rows.length !== 1) {
    throw new CountryRequiredError(rows.map((row) => row.code));
  }
  return checkFtsConfig(`country ${rows[0].code}`, rows[0].fts_config);
}

/**
 * Country codes held in `countries`, upper-cased and sorted.
 */
export async function listCountryCodes(): Promise<string[]> {
  const results = await query<{ code: string }>('SELECT code FROM countries ORDER BY code');
  return results.map((row) => row.code.toUpperCase());
}

/**
 * Resolve the requested country to an id, or `undefined` when no country was
 * requested.
 *
 * A requested code that is not in `countries` is refused with
 * UnknownCountryCodeError instead of being dropped: dropping it would remove the
 * country filter and answer for every country (issue #172). When both an id and
 * a code are given they must name the same country, or CountryMismatchError is
 * thrown.
 */
export async function resolveCountryId(
  countryId?: number,
  countryCode?: string
): Promise<number | undefined> {
  if (countryCode === undefined) {
    return countryId;
  }

  const resolvedId = await getCountryIdFromCode(countryCode);
  if (resolvedId === null) {
    throw new UnknownCountryCodeError(countryCode.toUpperCase(), await listCountryCodes());
  }

  if (countryId !== undefined && countryId !== resolvedId) {
    throw new CountryMismatchError(countryId, countryCode.toUpperCase(), resolvedId);
  }

  return resolvedId;
}

/**
 * Get document count by country
 * @param countryId Numeric country ID (optional)
 * @param countryCode Country code (ISO 3166-1 alpha-2, optional)
 * @throws UnknownCountryCodeError when countryCode is not in `countries`; no
 *   count query is run
 * @throws CountryMismatchError when countryId and countryCode disagree
 */
export async function getDocumentCount(countryId?: number, countryCode?: string): Promise<number> {
  const effectiveCountryId = await resolveCountryId(countryId, countryCode);

  const text = effectiveCountryId !== undefined
    ? 'SELECT COUNT(*) as count FROM documents WHERE country_id = $1'
    : 'SELECT COUNT(*) as count FROM documents';

  const result = await query<{ count: bigint }>(
    text,
    effectiveCountryId !== undefined ? [effectiveCountryId] : []
  );
  return Number(result[0].count);
}

/**
 * Get signatory authority by ID
 */
export async function getSignatoryAuthority(id: string): Promise<SignatoryAuthority | null> {
  const text = 'SELECT * FROM signatory_authorities WHERE id = $1';
  const results = await query<SignatoryAuthority>(text, [id]);
  return results[0] || null;
}

/**
 * Get document type by ID
 */
export async function getDocumentType(id: string): Promise<DocumentType | null> {
  const text = 'SELECT * FROM document_types WHERE id = $1';
  const results = await query<DocumentType>(text, [id]);
  return results[0] || null;
}

/**
 * Get all publication blocks
 */
export async function getPublicationBlocks(): Promise<PublicationBlock[]> {
  const text = 'SELECT * FROM publication_blocks ORDER BY weight DESC';
  return query<PublicationBlock>(text);
}

/**
 * Close the connection pool
 */
export async function closePool(): Promise<void> {
  if (pool) {
    await pool.end();
    pool = null;
  }
}

// Health check
export async function healthCheck(): Promise<boolean> {
  try {
    await query('SELECT 1');
    return true;
  } catch {
    return false;
  }
}
