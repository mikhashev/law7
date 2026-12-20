/**
 * Regression tests for issue #172: an unknown country_code removed the country
 * filter, so query-laws and get-statistics answered for every country.
 *
 * `pg` is mocked: the real postgres.ts and the real tools run against an
 * in-memory fake whose `countries` table holds only `RU`, with its text search
 * configuration (`fts_config`, migration 016). No test here opens a database
 * connection.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

const poolQuery = vi.hoisted(() => vi.fn());

vi.mock('pg', () => {
  class Pool {
    query = poolQuery;
    on = vi.fn();
    end = vi.fn();
    connect = vi.fn(() => {
      throw new Error('tests must not connect to a database');
    });
  }
  return { default: { Pool }, Pool };
});

vi.mock('../../config.js', () => ({
  config: {
    db: { user: 'nobody', host: 'db.invalid', port: 1, database: 'none', password: '' },
    qdrant: { url: 'http://qdrant.invalid' },
    logging: { level: 'error' },
  },
}));

vi.mock('../../db/qdrant.js', () => ({
  getPointCount: vi.fn().mockResolvedValue(0),
}));

import { searchDocuments, getDocumentCount } from '../../db/postgres.js';
import { executeQueryLaws, QueryLawsInputSchema, queryLawsTool } from '../../tools/query-laws.js';
import {
  executeGetStatistics,
  GetStatisticsInputSchema,
  getStatisticsTool,
} from '../../tools/get-statistics.js';

type Country = { id: number; code: string; fts_config: string };

/** The text search configurations the fake PostgreSQL lists in pg_ts_config. */
const INSTALLED_FTS_CONFIGS = ['english', 'russian', 'simple'];

/** Point the mocked pool at a fake database holding the given countries. */
function fakeDatabase(countries: Country[] = [{ id: 1, code: 'RU', fts_config: 'russian' }]): void {
  poolQuery.mockImplementation(async (text: string, params: unknown[] = []) => {
    if (text.includes('FROM countries WHERE code = $1')) {
      const rows = countries.filter((c) => c.code === params[0]).map((c) => ({ id: c.id }));
      return { rows, rowCount: rows.length };
    }
    if (text.includes('FROM countries WHERE id = $1')) {
      const rows = countries.filter((c) => c.id === params[0]).map((c) => ({ fts_config: c.fts_config }));
      return { rows, rowCount: rows.length };
    }
    if (text.includes('SELECT code, fts_config::text AS fts_config FROM countries')) {
      const rows = countries
        .map((c) => ({ code: c.code, fts_config: c.fts_config }))
        .sort((a, b) => a.code.localeCompare(b.code));
      return { rows, rowCount: rows.length };
    }
    if (text.includes('FROM pg_ts_config')) {
      const rows = INSTALLED_FTS_CONFIGS.includes(String(params[0])) ? [{ '?column?': 1 }] : [];
      return { rows, rowCount: rows.length };
    }
    if (text.includes('SELECT code FROM countries')) {
      const rows = countries.map((c) => ({ code: c.code })).sort((a, b) => a.code.localeCompare(b.code));
      return { rows, rowCount: rows.length };
    }
    if (text.includes('COUNT(*) as count')) {
      return { rows: [{ count: 3n }], rowCount: 1 };
    }
    if (text.includes('snapshot_date')) {
      return { rows: [{}], rowCount: 1 };
    }
    if (text.includes('ts_rank')) {
      const rows = [{ eo_number: 'TEST0001', title: 'Налоговый документ', full_text: 'налог' }];
      return { rows, rowCount: rows.length };
    }
    return { rows: [], rowCount: 0 };
  });
}

/** Every SQL text sent to the mocked pool, with its parameters. */
function issued(): { text: string; params: unknown[] }[] {
  return poolQuery.mock.calls.map(([text, params]) => ({ text: String(text), params: params ?? [] }));
}

/** SQL that reads documents or their content, as opposed to the countries lookup. */
function documentQueries(): { text: string; params: unknown[] }[] {
  return issued().filter(({ text }) => /FROM documents|FROM document_content/.test(text));
}

describe('unknown country_code (issue #172)', () => {
  beforeEach(() => {
    poolQuery.mockReset();
    fakeDatabase();
  });

  describe('searchDocuments', () => {
    it('refuses an unknown code and runs no document query', async () => {
      await expect(searchDocuments('налог', 10, undefined, 'US')).rejects.toThrow(
        "Unknown country_code 'US'; available: RU"
      );
      expect(documentQueries()).toEqual([]);
    });

    it.each(['ru', 'RU'])('adds the country filter with id 1 for %s', async (code) => {
      const results = await searchDocuments('налог', 10, undefined, code);

      expect(results).toHaveLength(1);
      const [search] = documentQueries();
      expect(search.text).toContain('AND d.country_id = $2');
      expect(search.params).toEqual(['налог', 1, 10]);
    });

    it('keeps the filter for a country whose id is 0', async () => {
      fakeDatabase([{ id: 0, code: 'ZZ', fts_config: 'russian' }]);

      await searchDocuments('налог', 10, undefined, 'ZZ');

      const [search] = documentQueries();
      expect(search.text).toContain('AND d.country_id = $2');
      expect(search.params).toEqual(['налог', 0, 10]);
    });

    it('keeps the filter for a country_id of 0', async () => {
      fakeDatabase([{ id: 0, code: 'ZZ', fts_config: 'russian' }]);

      await searchDocuments('налог', 10, 0);

      const [search] = documentQueries();
      expect(search.text).toContain('AND d.country_id = $2');
      expect(search.params).toEqual(['налог', 0, 10]);
    });

    it('refuses a country_id and a country_code that name different countries', async () => {
      await expect(searchDocuments('налог', 10, 2, 'RU')).rejects.toThrow(
        "country_id 2 and country_code 'RU' (id 1) name different countries"
      );
      expect(documentQueries()).toEqual([]);
    });

    it('accepts a country_id and a country_code that agree', async () => {
      await searchDocuments('налог', 10, 1, 'RU');

      expect(documentQueries()[0].params).toEqual(['налог', 1, 10]);
    });

    it('searches without a filter when no country is requested', async () => {
      await searchDocuments('налог', 10);

      const [search] = documentQueries();
      expect(search.text).not.toContain('country_id');
      expect(search.params).toEqual(['налог', 10]);
    });
  });

  describe('getDocumentCount', () => {
    it('refuses an unknown code and runs no count query', async () => {
      await expect(getDocumentCount(undefined, 'US')).rejects.toThrow(
        "Unknown country_code 'US'; available: RU"
      );
      expect(documentQueries()).toEqual([]);
    });

    it('keeps the filter for a country_id of 0', async () => {
      await getDocumentCount(0);

      const [count] = documentQueries();
      expect(count.text).toContain('WHERE country_id = $1');
      expect(count.params).toEqual([0]);
    });
  });

  describe('query-laws', () => {
    it.each(['US', 'us'])('refuses %s, names the available codes, and runs no search', async (code) => {
      const result = await executeQueryLaws(QueryLawsInputSchema.parse({ query: 'налог', country_code: code }));

      expect(result).toContain('## Unknown country_code');
      expect(result).toContain("Unknown country_code 'US'; available: RU");
      expect(result).toContain('no document search was run');
      expect(result).not.toContain('Found');
      expect(documentQueries()).toEqual([]);
    });

    it('searches Russia for ru', async () => {
      const result = await executeQueryLaws(QueryLawsInputSchema.parse({ query: 'налог', country_code: 'ru' }));

      expect(result).toContain('Found 1 document(s)');
      expect(documentQueries()[0].params).toEqual(['налог', 1, 10]);
    });

    it.each(['RUS', '', 'R', 'R1', 'ру'])('rejects the malformed country_code %j in the schema', (code) => {
      expect(QueryLawsInputSchema.safeParse({ query: 'налог', country_code: code }).success).toBe(false);
    });

    it('advertises the two-letter rule and no unsupported example code', () => {
      const property = (queryLawsTool.inputSchema.properties as Record<string, Record<string, unknown>>)
        .country_code;
      expect(property.pattern).toBe('^[A-Za-z]{2}$');
      expect(JSON.stringify(queryLawsTool)).not.toContain('"US"');
    });
  });

  describe('get-statistics', () => {
    it('refuses US instead of returning totals and runs no count query', async () => {
      const result = await executeGetStatistics(GetStatisticsInputSchema.parse({ country_code: 'US' }));

      expect(result).toContain('## Unknown country_code');
      expect(result).toContain("Unknown country_code 'US'; available: RU");
      expect(result).toContain('no statistics were computed');
      expect(result).not.toContain('Total Documents');
      expect(documentQueries()).toEqual([]);
    });

    it('narrows the counts to Russia for ru', async () => {
      const result = await executeGetStatistics(
        GetStatisticsInputSchema.parse({ country_code: 'ru', include_vector_stats: false })
      );

      expect(result).toContain('**Country Code**: RU');
      const total = documentQueries().find(({ text }) => text.includes('FROM documents WHERE country_id'));
      expect(total?.params).toEqual([1]);
    });

    it.each(['RUS', '', 'R1'])('rejects the malformed country_code %j in the schema', (code) => {
      expect(GetStatisticsInputSchema.safeParse({ country_code: code }).success).toBe(false);
    });

    it('advertises the two-letter rule and no unsupported example code', () => {
      const property = (getStatisticsTool.inputSchema.properties as Record<string, Record<string, unknown>>)
        .country_code;
      expect(property.pattern).toBe('^[A-Za-z]{2}$');
      expect(JSON.stringify(getStatisticsTool)).not.toContain('"US"');
    });
  });
});
