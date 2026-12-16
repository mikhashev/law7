/** Integration checks on the published February 2026 backup, using the usual DB_* settings. */
import { afterAll, describe, expect, it, vi } from 'vitest';
import * as database from '../../db/postgres.js';
import { getAppliedArticleActNumbers } from '../../db/consolidation_queries.js';
import { executeGetArticleVersion, GetArticleVersionInputSchema } from '../../tools/get-article-version.js';
import { executeTraceAmendmentHistory, TraceAmendmentHistoryInputSchema } from '../../tools/trace-amendment-history.js';

describe.runIf(process.env.LAW7_TEST_PUBLIC_BACKUP === '1')('article provenance in the public backup', () => {
  afterAll(database.closePool);

  it('selects only applied acts for this code and article across all four recorded article lists', async () => {
    const client = await database.getPool().connect();
    try {
      await client.query('BEGIN');
      await client.query('CREATE TEMP TABLE amendment_applications AS TABLE public.amendment_applications WITH NO DATA');
      await client.query('SET LOCAL search_path TO pg_temp');
      await client.query(`INSERT INTO pg_temp.amendment_applications
        (amendment_eo_number, code_id, status, articles_affected, articles_added, articles_modified, articles_repealed)
        VALUES
          ('a', 'GK_RF', 'applied', '{420}', NULL, NULL, NULL),
          ('b', 'GK_RF', 'applied', NULL, '{420}', NULL, NULL),
          ('c', 'GK_RF', 'applied', NULL, NULL, '{420}', NULL),
          ('d', 'GK_RF', 'applied', NULL, NULL, NULL, '{420}'),
          ('a', 'GK_RF', 'applied', '{420,421}', NULL, NULL, NULL),
          ('pending', 'GK_RF', 'pending', '{420}', NULL, NULL, NULL),
          ('failed', 'GK_RF', 'failed', '{420}', NULL, NULL, NULL),
          ('other-article', 'GK_RF', 'applied', '{421}', NULL, NULL, NULL),
          ('other-code', 'TK_RF', 'applied', '{420}', NULL, NULL, NULL),
          ('unattributed', 'GK_RF', 'applied', NULL, NULL, NULL, NULL)`);
      // Run the production SELECT on the session that owns the temporary table.
      const query = vi.spyOn(database, 'query').mockImplementation(async (sql, params) => (await client.query(sql, params)).rows);
      try {
        expect(await getAppliedArticleActNumbers('GK_RF', '420')).toEqual(new Set(['a', 'b', 'c', 'd']));
      } finally {
        query.mockRestore();
      }
    } finally {
      try {
        await client.query('ROLLBACK');
      } finally {
        client.release();
      }
    }
  });

  it('returns every combined article-addition line together with the subsequent revision or repeal', async () => {
    const rows = await database.query<{ code_id: string; article_number: string; article_text: string }>(
      "SELECT code_id, article_number, article_text FROM code_article_versions WHERE article_text LIKE '%(Дополнение стать%'"
    );
    let revisions = 0;
    let repeals = 0;
    for (const row of rows) {
      const lines = row.article_text.split(/\r?\n/u).map(line => line.trim());
      for (const line of lines) {
        if (!line.startsWith('(Дополнение стать')) continue;
        const next = line.match(/\)\s*\((В\s+редакции|Утратила\s+силу)/u);
        if (!next) continue;
        const args = { code_id: row.code_id, article_number: row.article_number };
        const history = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(args));
        expect(history, JSON.stringify(args)).toContain(line);
        expect(history).toContain('**history_available**: false');
        if (next[1].startsWith('В')) {
          revisions++;
        } else {
          repeals++;
          if (row.article_text.trim() === line) {
            const stored = await executeGetArticleVersion(GetArticleVersionInputSchema.parse(args));
            expect(stored, JSON.stringify(args)).toContain('## Repeal notice');
            expect(stored).toContain(line);
          }
        }
      }
    }
    // Counts in the 2026-02-11 restore, before applying article-key repairs.
    expect(revisions).toBeGreaterThanOrEqual(96);
    expect(repeals).toBeGreaterThanOrEqual(47);
  }, 60_000);
});
