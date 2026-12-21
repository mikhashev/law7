/**
 * Query Laws Tool
 * Search for legal documents using keyword (full-text) search
 */

import { z } from 'zod';
import { formatIsoDate } from '../models/ConsolidatedCode.js';
import type { Tool } from '@modelcontextprotocol/sdk/types.js';
import { searchDocuments } from '../db/postgres.js';
import { UnknownCountryCodeError } from '../db/country-errors.js';
import { countryCode, COUNTRY_CODE_PATTERN } from './schema-utils.js';
import { formatUnknownCountryCode } from './country-refusal.js';
import { formatDocumentId } from './document-id.js';

// Input schema for query-laws tool
export const QueryLawsInputSchema = z.object({
  country_code: countryCode('Country code (ISO 3166-1 alpha-2, two letters, case-insensitive, e.g., "RU")')
    .optional()
    .default('RU'),
  query: z.string().describe('Search query for finding relevant legal documents'),
  max_results: z.number().optional().default(10).describe('Maximum number of results to return'),
});

export type QueryLawsInput = z.infer<typeof QueryLawsInputSchema>;

/**
 * Format a document for output
 */
function formatDocument(doc: any): string {
  const parts: string[] = [];

  if (doc.complex_name) {
    parts.push(`**${doc.complex_name}**`);
  } else if (doc.title) {
    parts.push(`**${doc.title}**`);
  }

  if (doc.name && doc.name !== doc.complex_name) {
    parts.push(`*${doc.name}*`);
  }

  if (doc.document_date) {
    const date = formatIsoDate(doc.document_date);
    parts.push(`Date: ${date}`);
  }

  if (doc.document_number) {
    parts.push(`Number: ${doc.document_number}`);
  }

  if (doc.full_text) {
    parts.push(`\nText:\n${doc.full_text}`);
  }

  if (doc.pdf_url) {
    parts.push(`\nPDF: ${doc.pdf_url}`);
  }

  if (doc.html_url) {
    parts.push(`HTML: ${doc.html_url}`);
  }

  return parts.join('\n');
}

/**
 * Execute the query-laws tool
 */
export async function executeQueryLaws(input: QueryLawsInput): Promise<string> {
  const { country_code, query, max_results } = input;

  // Keyword-only search (PostgreSQL Russian full-text search via to_tsvector /
  // plainto_tsquery, with OR fallback via to_tsquery over document_content.full_text).
  // Semantic search is not wired up: the MCP server has no embedding generation,
  // so the vectors in Qdrant are never read. See Stage 6+ of the roadmap.
  let results;
  try {
    results = await searchDocuments(query, max_results, undefined, country_code);
  } catch (error) {
    if (error instanceof UnknownCountryCodeError) {
      return formatUnknownCountryCode(error, 'no document search was run');
    }
    throw error;
  }

  if (results.length === 0) {
    return `No documents found for query: "${query}"`;
  }

  let output = `Found ${results.length} document(s) for query: "${query}"\n\n`;

  for (const doc of results) {
    output += `---\n`;
    output += `ID: ${formatDocumentId(doc.eo_number)}\n`;
    output += formatDocument(doc);
    output += `\n\n`;
  }

  return output;
}

/**
 * Tool definition for MCP server
 */
export const queryLawsTool: Tool = {
  name: 'query-laws',
  description: `Search for INDIVIDUAL legal documents (laws, decrees, resolutions, court decisions, regulations) using full-text search.

SEARCH IS KEYWORD-ONLY (PostgreSQL Russian full-text search: to_tsvector /
plainto_tsquery over document_content.full_text, with an OR fallback via
to_tsquery when AND returns 0 rows).
Semantic / hybrid (embedding) search is NOT implemented: the MCP server does not
generate query embeddings and never reads the Qdrant vector collection. Results are
lexical matches only - a query that uses different wording than the source text may
return nothing even when a relevant document exists. Embeddings are planned for
Stage 6+.

⚠️ IMPORTANT - Choose the RIGHT tool:
❌ DO NOT use this for queries about specific code articles (e.g., "Constitution article 1", "Civil Code article 420")
   → For consolidated legal codes with articles, use get-article-version instead
❌ DO NOT use this for code structure or code listings
   → Use get-code-structure instead
✅ USE this for individual legal acts, court decisions, published documents
   → Examples: "federal law about taxes", "presidential decree", "court decision N100"

This tool searches the documents table which contains individual legal publications.

Args:
  country_code: Country code (ISO 3166-1 alpha-2, two letters, e.g., "RU") to search within (default: "RU").
    A code law7 does not hold is refused ("## Unknown country_code"), never searched across all countries.
  query: Search query text (keywords or phrases)
  max_results: Maximum number of results to return (default: 10)

Examples:
  Search for documents about labor:
  { "country_code": "RU", "query": "labor contract", "max_results": 5 }

  ❌ WRONG: "Constitution article 1" → Use get-article-version with code_id instead
  ❌ WRONG: "Civil Code article 420" → Use get-article-version instead`,
  inputSchema: {
    type: 'object',
    properties: {
      country_code: {
        type: 'string',
        description: 'Country code (ISO 3166-1 alpha-2, two letters, case-insensitive, e.g., "RU")',
        pattern: COUNTRY_CODE_PATTERN,
        default: 'RU',
      },
      query: {
        type: 'string',
        description: 'Search query for finding relevant legal documents',
      },
      max_results: {
        type: 'number',
        description: 'Maximum number of results to return',
        default: 10,
      },
    },
    required: ['query'],
  },
};
