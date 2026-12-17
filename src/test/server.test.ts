/**
 * Tests for the MCP server request plumbing.
 *
 * These drive the real `createServer()` over an in-memory transport, so they
 * cover what a client actually gets - in particular that tool arguments are run
 * through each tool's zod schema (applying documented defaults) instead of being
 * cast with `args as any`.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';

vi.mock('../db/postgres.js', () => ({
  query: vi.fn().mockResolvedValue([]),
  getDocumentByEoNumber: vi.fn(),
  getDocumentCount: vi.fn().mockResolvedValue(0),
  getCountryIdFromCode: vi.fn().mockResolvedValue(null),
  searchDocuments: vi.fn().mockResolvedValue([]),
}));

vi.mock('../db/qdrant.js', () => ({
  getPointCount: vi.fn().mockResolvedValue(0),
}));

vi.mock('../db/consolidation_queries.js', () => ({
  getCurrentArticleVersion: vi.fn(),
  getArticleVersionOnDate: vi.fn(),
  getAmendmentChain: vi.fn(),
  getAmendmentApplications: vi.fn(),
  getAmendmentApplicationCount: vi.fn().mockResolvedValue(0),
  getAppliedArticleActNumbers: vi.fn().mockResolvedValue(new Set()),
  getCodeStructure: vi.fn(),
  listConsolidatedCodes: vi.fn().mockResolvedValue([]),
}));

import { createServer } from '../server.js';
import { getDocumentByEoNumber } from '../db/postgres.js';

const SAMPLE_DOCUMENT = {
  id: 'doc-1',
  eo_number: '0001202512290061',
  title: 'Test Federal Law',
  complex_name: 'Федеральный закон о тестировании',
  document_number: '123-ФЗ',
  document_date: new Date('2025-12-29'),
  publish_date: new Date('2025-12-29'),
  pages_count: 4,
  full_text: 'THE FULL BODY TEXT OF THE ACT',
  pdf_url: 'http://example.invalid/doc.pdf',
  html_url: null,
  text_hash: 'hash-1',
};

async function connectedClient() {
  const [clientTransport, serverTransport] = InMemoryTransport.createLinkedPair();
  const server = createServer();
  const client = new Client({ name: 'test-client', version: '0.0.0' }, { capabilities: {} });

  await Promise.all([server.connect(serverTransport), client.connect(clientTransport)]);

  return client;
}

/** Concatenate the text blocks of a tools/call result. */
function textOf(result: any): string {
  return (result.content ?? [])
    .filter((block: any) => block.type === 'text')
    .map((block: any) => block.text)
    .join('\n');
}

describe('MCP server tool dispatch', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getDocumentByEoNumber).mockResolvedValue(SAMPLE_DOCUMENT as any);
  });

  it('should list all registered tools', async () => {
    const client = await connectedClient();

    const { tools } = await client.listTools();
    const names = tools.map((tool) => tool.name);

    expect(names).toContain('get-law');
    expect(names).toContain('query-laws');
    expect(names).toContain('get-statistics');
    // use_hybrid was removed from query-laws: the advertised schema must agree.
    const queryLaws = tools.find((tool) => tool.name === 'query-laws');
    expect(Object.keys(queryLaws!.inputSchema.properties ?? {})).not.toContain('use_hybrid');
  });

  it('should apply schema defaults: get-law without include_content returns content', async () => {
    const client = await connectedClient();

    const result = await client.callTool({
      name: 'get-law',
      arguments: { eo_number: '0001202512290061' },
    });

    expect(result.isError).toBeFalsy();
    const text = textOf(result);
    expect(text).toContain('## Content');
    expect(text).toContain('THE FULL BODY TEXT OF THE ACT');
  });

  it('should honour include_content: false', async () => {
    const client = await connectedClient();

    const result = await client.callTool({
      name: 'get-law',
      arguments: { eo_number: '0001202512290061', include_content: false },
    });

    const text = textOf(result);
    expect(text).toContain('0001202512290061');
    expect(text).not.toContain('## Content');
    expect(text).not.toContain('THE FULL BODY TEXT OF THE ACT');
  });

  it('should reject invalid arguments with the zod issues', async () => {
    const client = await connectedClient();

    const result = await client.callTool({
      name: 'get-law',
      arguments: { include_content: 'yes' },
    });

    expect(result.isError).toBe(true);
    const text = textOf(result);
    expect(text).toContain('Invalid arguments for tool "get-law"');
    expect(text).toContain('eo_number');
    expect(text).toContain('include_content');
    // Nothing should have reached the database.
    expect(getDocumentByEoNumber).not.toHaveBeenCalled();
  });

  it('should reject an unknown tool name', async () => {
    const client = await connectedClient();

    const result = await client.callTool({ name: 'no-such-tool', arguments: {} });

    expect(result.isError).toBe(true);
    expect(textOf(result)).toContain('Unknown tool: no-such-tool');
  });
});

/**
 * The exact text a client sees when its arguments fail validation. This is the
 * server's contract with the model on the other end, so pin it verbatim: a zod
 * upgrade that rewords or drops a message must show up as a test diff.
 *
 * The missing-field, wrong-type and enum lines are zod 4's default wording
 * (zod 3 said "Required", "Expected boolean, received string" and "Invalid
 * enum value. Expected 'supreme' | 'constitutional', received 'arbitration'").
 */
describe('MCP server validation error text', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  async function errorText(name: string, args: Record<string, unknown>): Promise<string> {
    const client = await connectedClient();
    const result = await client.callTool({ name, arguments: args });
    expect(result.isError).toBe(true);
    return textOf(result);
  }

  it.each([
    ['get-article-version', { code_id: 'KoAP_RF' }],
    ['get-regional-koap-article', { region_id: '77' }],
  ])('%s: a fractional article number asks for a dotted string', async (name, args) => {
    // JSON.parse turns "12.10" into 12.1 - the trailing zero is already gone.
    const input = JSON.parse('{"article_number":12.10}');
    expect(await errorText(name, { ...args, ...input })).toBe(
      `Error: Invalid arguments for tool "${name}":\n` +
        '  - article_number: Send a dotted article number as a string (e.g., "12.10").'
    );
  });

  it('reports a missing required field', async () => {
    expect(await errorText('get-law', {})).toBe(
      'Error: Invalid arguments for tool "get-law":\n' +
        '  - eo_number: Invalid input: expected string, received undefined'
    );
  });

  it('reports a wrong type', async () => {
    expect(await errorText('get-law', { eo_number: '0001202512290061', include_content: 'yes' })).toBe(
      'Error: Invalid arguments for tool "get-law":\n' +
        '  - include_content: Invalid input: expected boolean, received string'
    );
  });

  it.each(['query-laws', 'get-statistics'])('%s: a country_code that is not two letters is rejected', async (name) => {
    const args = name === 'query-laws' ? { query: 'налог', country_code: 'RUS' } : { country_code: 'RUS' };
    expect(await errorText(name, args)).toBe(
      `Error: Invalid arguments for tool "${name}":\n` +
        '  - country_code: country_code must be two ASCII letters (ISO 3166-1 alpha-2), e.g. "RU".'
    );
  });

  it('reports an enum value outside the allowed set', async () => {
    expect(await errorText('search-court-decisions', { court_type: 'arbitration' })).toBe(
      'Error: Invalid arguments for tool "search-court-decisions":\n' +
        '  - court_type: Invalid option: expected one of "supreme"|"constitutional"'
    );
  });

  it('reports a value matching no branch of a union', async () => {
    expect(await errorText('get-article-version', { code_id: 'KoAP_RF', article_number: true })).toBe(
      'Error: Invalid arguments for tool "get-article-version":\n' +
        '  - article_number: Invalid input'
    );
  });
});
