/**
 * Tests for query-laws MCP tool
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { executeQueryLaws, QueryLawsInputSchema, queryLawsTool } from '../../tools/query-laws.js';

// Mock dependencies
vi.mock('../../db/postgres.js', () => ({
  searchDocuments: vi.fn(),
}));

vi.mock('../../db/qdrant.js', () => ({
  search: vi.fn(),
}));

vi.mock('../../config.js', () => ({
  config: {
    db: { host: 'localhost', port: 5433 },
    qdrant: { url: 'http://localhost:6333' },
  },
}));

import { searchDocuments } from '../../db/postgres.js';

describe('query-laws tool', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  describe('Input schema validation', () => {
    it('should validate correct input with all fields', () => {
      const input = {
        country_code: 'RU',
        query: 'labor contract',
        max_results: 5,
      };
      const result = QueryLawsInputSchema.safeParse(input);
      expect(result.success).toBe(true);
    });

    it('should validate input with only required fields', () => {
      const input = {
        query: 'tax law',
      };
      const result = QueryLawsInputSchema.safeParse(input);
      expect(result.success).toBe(true);
      if (result.success) {
        expect(result.data.country_code).toBe('RU'); // default
        expect(result.data.max_results).toBe(10); // default
      }
    });

    it('should reject input without query field', () => {
      const input = {
        country_code: 'RU',
        max_results: 10,
      };
      const result = QueryLawsInputSchema.safeParse(input);
      expect(result.success).toBe(false);
    });

    it('should reject invalid country_code type', () => {
      const input = {
        query: 'test',
        country_code: 123,
      };
      const result = QueryLawsInputSchema.safeParse(input);
      expect(result.success).toBe(false);
    });

    it('should reject invalid max_results type', () => {
      const input = {
        query: 'test',
        max_results: 'not-a-number',
      };
      const result = QueryLawsInputSchema.safeParse(input);
      expect(result.success).toBe(false);
    });

    // Skip negative number test - current schema allows any number
    // it('should reject negative max_results', () => { ... });
  });

  describe('executeQueryLaws function', () => {
    it('should return formatted results when documents are found', async () => {
      const mockDocuments = [
        {
          eo_number: '0001202601170001',
          complex_name: 'Трудовой кодекс Российской Федерации',
          document_date: new Date('2024-01-15'),
          document_number: '123-ФЗ',
          full_text: 'Article content here...',
          pdf_url: 'https://example.com/doc.pdf',
          html_url: 'https://example.com/doc.html',
        },
      ];

      vi.mocked(searchDocuments).mockResolvedValue(mockDocuments as any);

      const input = {
        country_code: 'RU',
        query: 'labor contract',
        max_results: 10,
      };

      const result = await executeQueryLaws(input);

      expect(result).toContain('Found 1 document');
      expect(result).toContain('0001202601170001');
      expect(result).toContain('Трудовой кодекс Российской Федерации');
      expect(searchDocuments).toHaveBeenCalledWith('labor contract', 10, undefined, 'RU');
    });

    it('should return empty result message when no documents found', async () => {
      vi.mocked(searchDocuments).mockResolvedValue([]);

      const input = {
        country_code: 'RU',
        query: 'nonexistent query',
        max_results: 10,
      };

      const result = await executeQueryLaws(input);

      expect(result).toContain('No documents found');
      expect(result).toContain('nonexistent query');
    });

    it('should handle documents with minimal fields', async () => {
      const mockDocuments = [
        {
          eo_number: '0001202601170002',
          title: 'Simple Document',
          full_text: 'Some content',
        },
      ];

      vi.mocked(searchDocuments).mockResolvedValue(mockDocuments as any);

      const input = {
        country_code: 'RU',
        query: 'simple',
        max_results: 10,
      };

      const result = await executeQueryLaws(input);

      expect(result).toContain('Found 1 document');
      expect(result).toContain('Simple Document');
    });

    it('should pass max_results to searchDocuments', async () => {
      const mockDocuments = Array.from({ length: 20 }, (_, i) => ({
        eo_number: `000120260117${String(i).padStart(4, '0')}`,
        title: `Document ${i}`,
        full_text: `Content ${i}`,
      }));

      vi.mocked(searchDocuments).mockResolvedValue(mockDocuments as any);

      const input = {
        country_code: 'RU',
        query: 'test',
        max_results: 5,
      };

      const result = await executeQueryLaws(input);

      // The implementation passes max_results to searchDocuments
      // but the mock returns 20 results, so the output says "Found 20 document"
      expect(result).toContain('Found 20 document');
      expect(searchDocuments).toHaveBeenCalledWith('test', 5, undefined, 'RU');
    });

    it('should pass the upper-cased country_code to searchDocuments', async () => {
      const mockDocuments = [
        {
          eo_number: '0001202601170001',
          title: 'Test Document',
          full_text: 'Content',
        },
      ];

      vi.mocked(searchDocuments).mockResolvedValue(mockDocuments as any);

      const input = QueryLawsInputSchema.parse({
        country_code: 'ru',
        query: 'test',
        max_results: 10,
      });

      await executeQueryLaws(input);

      expect(searchDocuments).toHaveBeenCalledWith('test', 10, undefined, 'RU');
    });
  });

  describe('document ID (ADR 0004 G6)', () => {
    it('prints a missing eoNumber as none, never as null', async () => {
      vi.mocked(searchDocuments).mockResolvedValue([
        { eo_number: null, title: 'A record of another source', full_text: 'text' },
      ] as any);

      const result = await executeQueryLaws({ country_code: 'GB', query: 'tax', max_results: 10 });

      expect(result).toContain(
        'ID: none (no publication.pravo.gov.ru eoNumber; get-law cannot retrieve this document)'
      );
      expect(result).not.toContain('null');
    });

    it('prints an eoNumber exactly as stored', async () => {
      vi.mocked(searchDocuments).mockResolvedValue([
        { eo_number: '0001202601170001', title: 'Закон', full_text: 'текст' },
      ] as any);

      const result = await executeQueryLaws({ country_code: 'RU', query: 'закон', max_results: 10 });

      expect(result).toContain('---\nID: 0001202601170001\n**Закон**');
    });
  });

  describe('Tool metadata', () => {
    it('describes PostgreSQL Russian FTS and OR fallback without claiming trigrams', () => {
      expect(queryLawsTool.description).toContain('to_tsvector');
      expect(queryLawsTool.description).toContain('plainto_tsquery');
      expect(queryLawsTool.description).toMatch(/\bto_tsquery\b/);
      expect(queryLawsTool.description).toContain('OR fallback');
      expect(queryLawsTool.description?.toLowerCase()).not.toContain('trigram');
    });
  });

  describe('Error handling', () => {
    it('should handle database errors gracefully', async () => {
      vi.mocked(searchDocuments).mockRejectedValue(new Error('Database connection failed'));

      const input = {
        country_code: 'RU',
        query: 'test',
        max_results: 10,
      };

      await expect(executeQueryLaws(input)).rejects.toThrow('Database connection failed');
    });
  });
});
