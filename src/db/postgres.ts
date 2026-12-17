/**
 * PostgreSQL Client for Law7 MCP Server
 * Handles database connections and queries for legal documents
 */

import pg, { Pool, PoolClient } from 'pg';
import { config } from '../config.js';

// Query result types
export interface Document {
  id: string;
  eo_number: string;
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
 * A tsquery SQL expression plus the user-text parameters it references.
 * The expression only ever contains placeholders ($1, $2, ...), never user
 * text, so user input cannot reach the tsquery parser as syntax.
 */
export interface TsQueryPlan {
  expression: string;
  params: string[];
}

/**
 * Build the OR-fallback tsquery for a search string (issue #116, Option A).
 *
 * Each whitespace-separated term becomes its own parameter passed to
 * plainto_tsquery, and the per-term tsqueries are combined with the tsquery
 * || operator. Raw user text is therefore never parsed as tsquery syntax,
 * so operator characters (&, |, !, parentheses, :, ', <->, *) in a term
 * cannot raise "syntax error in tsquery" the way the previous
 * to_tsquery('russian', $1) over terms joined with ' | ' could.
 *
 * Terms with no letter or digit (pure punctuation such as "!" or ":") are
 * dropped: plainto_tsquery would turn them into an empty tsquery, which
 * contributes nothing to an OR. If no term survives, returns null and the
 * caller must return an empty result without issuing a second query.
 *
 * Terms are deduplicated and capped at 64: each term adds a
 * plainto_tsquery node, and the expression appears twice in the SQL
 * (ts_rank and WHERE), so an uncapped long query can exhaust the
 * planner's stack ("stack depth limit exceeded").
 */
export function buildOrTsQuery(searchText: string): TsQueryPlan | null {
  const terms = [
    ...new Set(
      searchText
        .trim()
        .split(/\s+/)
        .filter((t) => /[\p{L}\p{N}]/u.test(t))
    ),
  ].slice(0, 64);

  if (terms.length === 0) {
    return null;
  }

  return {
    expression: terms
      .map((_, i) => `plainto_tsquery('russian', $${i + 1})`)
      .join(' || '),
    params: terms,
  };
}

/**
 * Internal helper: search with a tsquery plan. The plan's parameters occupy
 * $1..$n; the optional country filter and the limit follow them.
 */
async function searchWithTsQuery(
  plan: TsQueryPlan,
  limit: number,
  countryId?: number
): Promise<(Document & DocumentContent)[]> {
  const countryPlaceholder = plan.params.length + 1;
  const limitPlaceholder = plan.params.length + (countryId ? 2 : 1);
  const text = `
    SELECT
      d.*,
      dc.full_text,
      dc.raw_text,
      dc.pdf_url,
      dc.html_url,
      dc.text_hash,
      ts_rank(to_tsvector('russian', dc.full_text), (${plan.expression})) as rank
    FROM documents d
    LEFT JOIN document_content dc ON d.id = dc.document_id
    WHERE to_tsvector('russian', dc.full_text) @@ (${plan.expression})
    ${countryId ? `AND d.country_id = $${countryPlaceholder}` : ''}
    ORDER BY rank DESC
    LIMIT $${limitPlaceholder}
  `;

  const params = countryId
    ? [...plan.params, countryId, limit]
    : [...plan.params, limit];

  return query<Document & DocumentContent>(text, params);
}

/**
 * Search documents by text content using full-text search
 *
 * Implements OR fallback: tries exact AND match first, falls back to OR if no results
 * @param searchText Search query text
 * @param limit Maximum results to return
 * @param countryId Numeric country ID (deprecated, use countryCode)
 * @param countryCode Country code (ISO 3166-1 alpha-2, e.g., "RU", "US")
 */
export async function searchDocuments(
  searchText: string,
  limit: number = 10,
  countryId?: number,
  countryCode?: string
): Promise<(Document & DocumentContent)[]> {
  // Convert country code to ID if provided
  let effectiveCountryId: number | undefined;
  if (countryCode) {
    effectiveCountryId = await getCountryIdFromCode(countryCode) || undefined;
  } else {
    effectiveCountryId = countryId;
  }

  // Try exact match first (AND logic via plainto_tsquery)
  let results = await searchWithTsQuery(
    { expression: `plainto_tsquery('russian', $1)`, params: [searchText] },
    limit,
    effectiveCountryId
  );

  // Fallback to OR if no results found. buildOrTsQuery keeps every term as
  // a separate plainto_tsquery parameter (issue #116), and returns null for
  // a punctuation-only query, which then stays an empty result, not an error.
  if (results.length === 0) {
    const orPlan = buildOrTsQuery(searchText);

    if (orPlan) {
      results = await searchWithTsQuery(orPlan, limit, effectiveCountryId);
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

/**
 * Get country ID from country code (ISO 3166-1 alpha-2)
 * @param countryCode Country code (e.g., "RU", "US")
 * @returns Country ID or null if not found
 */
export async function getCountryIdFromCode(countryCode: string): Promise<number | null> {
  const text = 'SELECT id FROM countries WHERE LOWER(code) = LOWER($1)';
  const results = await query<{ id: number }>(text, [countryCode]);
  return results[0]?.id || null;
}

/**
 * Get document count by country
 * @param countryId Numeric country ID (optional)
 * @param countryCode Country code (ISO 3166-1 alpha-2, optional)
 */
export async function getDocumentCount(countryId?: number, countryCode?: string): Promise<number> {
  let effectiveCountryId: number | undefined;

  // If country code is provided, look up the ID
  if (countryCode) {
    effectiveCountryId = await getCountryIdFromCode(countryCode) || undefined;
  } else {
    effectiveCountryId = countryId;
  }

  const text = effectiveCountryId
    ? 'SELECT COUNT(*) as count FROM documents WHERE country_id = $1'
    : 'SELECT COUNT(*) as count FROM documents';

  const result = await query<{ count: bigint }>(text, effectiveCountryId ? [effectiveCountryId] : []);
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
