/**
 * How get-law and query-laws print a document's ID.
 *
 * The ID they print is the publication.pravo.gov.ru eoNumber, which only that
 * source's records carry: since migration 016 `documents.eo_number` is NULL for
 * a record of any other source (ADR 0004 D3). Such a record is said to have
 * none; it is never printed as "null" or given an identifier made up here. What
 * these tools print for it instead is an output contract change left to issues
 * #107 and #111 (ADR 0004 G6).
 */
export function formatDocumentId(eoNumber: string | null): string {
  return eoNumber ?? 'none (no publication.pravo.gov.ru eoNumber; get-law cannot retrieve this document)';
}
