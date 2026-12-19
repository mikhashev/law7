/**
 * Tests for the fetch-and-ingest output: a document the Python writer refuses because it has
 * no publication.pravo.gov.ru eoNumber (ADR 0002 D4, migration 016) is shown with its reason,
 * and no identifier is invented for it.
 */

import { describe, it, expect } from 'vitest';
import { fetchAndIngestTool, formatResult } from '../../tools/fetch-and-ingest.js';

const base = {
  query: 'налог',
  doc_type: '',
  search_mode: 'text',
  timestamp: '2026-12-19T00:00:00',
  total_found: 1,
  processed: 1,
};

describe('fetch-and-ingest output', () => {
  it('shows a refused document without an identifier and with the reason', () => {
    const output = formatResult({
      ...base,
      ingested: 0,
      skipped: 1,
      errors: 0,
      documents: [
        {
          bank_id: '12345',
          eo_number: null,
          pravo_nd: '102110364',
          title: 'Title',
          url: 'http://www.kremlin.ru/acts/bank/12345',
          ingested: false,
          skipped: true,
          reason: 'refused: no publication.pravo.gov.ru eoNumber is known for this document.',
        },
      ],
    });
    expect(output).toContain('### [SKIPPED] no eoNumber');
    expect(output).toContain('**Reason:** refused: no publication.pravo.gov.ru eoNumber');
    expect(output).not.toContain('null');
    expect(output).not.toContain('KREMLIN_');
    expect(output).not.toContain('Documents are now available');
  });

  it('still shows a stored document by its eoNumber', () => {
    const output = formatResult({
      ...base,
      ingested: 1,
      skipped: 0,
      errors: 0,
      documents: [
        {
          bank_id: '12345',
          eo_number: '0001202601170001',
          title: 'Title',
          url: 'http://www.kremlin.ru/acts/bank/12345',
          ingested: true,
          skipped: false,
          document_id: 'doc-id',
        },
      ],
    });
    expect(output).toContain('### [INGESTED] 0001202601170001');
    expect(output).toContain('Documents are now available');
  });
});

describe('fetch-and-ingest tool metadata', () => {
  it('says that it stores nothing and does not claim to ingest into the database', () => {
    // Line breaks in the description are layout, not wording.
    const description = (fetchAndIngestTool.description ?? '').replace(/\s+/g, ' ');
    expect(description).toContain('It stores none of them in the law7 database.');
    expect(description).toContain('publication.pravo.gov.ru eoNumber');
    expect(description).toContain('[SKIPPED] no eoNumber');
    expect(description).toContain('nothing is written to the database');
    expect(description).not.toMatch(/ingest into law7 database/i);
    expect(description).not.toMatch(/stores them in the law7 database/i);
  });
});
