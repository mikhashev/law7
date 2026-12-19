import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterAll, describe, expect, it } from 'vitest';
import { closePool, getPool } from '../../db/postgres.js';
import { executeGetArticleVersion, GetArticleVersionInputSchema } from '../../tools/get-article-version.js';

// Restore the February 2026 public backup and apply migration 007 before running.
// Collection of Legislation of the Russian Federation, retrieved 2026-12-18.
// 51-ФЗ of 30.11.1994, arts. 451–453, supplies the headings and original paragraph boundaries.
// https://www.szrf.ru/api/issues/document?volid=1001994032000&nd=4570
// 42-ФЗ of 08.03.2015, art. 1, points 89 and 90 remove «делового оборота» from 451(2)(4)
// and 452(1) respectively. Point 91 amends 453(2) and adds a paragraph to 453(4).
// https://www.szrf.ru/api/issues/document?volid=1002015010000&nd=23
// 347-ФЗ of 24.07.2023, art. 1 replaces 453(3), including the rule for a judicial change.
// https://www.szrf.ru/api/issues/document?volid=1002023031030&nd=16
describe.runIf(process.env.LAW7_TEST_PUBLIC_BACKUP === '1')('Civil Code contract provisions in the public backup', () => {
  afterAll(closePool);

  async function readArticle(number: string, parts: number[]) {
    const input = GetArticleVersionInputSchema.parse({ code_id: 'GK_RF', article_number: number });
    const result = await executeGetArticleVersion(input);
    const body = result.split(/## (?:Stored article text|Full Text)/u)[1]?.trim() ?? '';
    expect(result).toContain(`Статья ${number}. `);
    const { rows } = await getPool().query(
      'SELECT source, version_date::text AS date FROM code_article_versions WHERE code_id = $1 AND article_number = $2',
      ['GK_RF', number],
    );
    expect(rows).toEqual([{ source: 'kremlin.ru', date: '1994-11-30' }]);
    expect([...body.matchAll(/^(\d+)\.\s/gmu)].map(match => Number(match[1]))).toEqual(parts);
    expect(body).not.toMatch(/Статья 45[123]\.|Президент Российской Федерации/u);
    return body.replace(/\s+/gu, ' ');
  }

  it('451: who must bear the risk of changed circumstances and when may the court modify the contract?', async () => {
    const body = await readArticle('451', [1, 2, 3, 4]);
    expect(body).toContain('из обычаев или существа договора не вытекает, что риск изменения обстоятельств несет заинтересованная сторона');
    expect(body).toContain('когда расторжение договора противоречит общественным интересам либо повлечет для сторон ущерб, значительно превышающий затраты');
    expect(body).toMatch(/для исполнения договора на измененных судом условиях\.$/u);
    expect(body.match(/вправе рассчитывать при заключении договора/gu)).toHaveLength(1);
  });

  it('452: which form must the parties use and how long must they wait when no response period is set?', async () => {
    const body = await readArticle('452', [1, 2]);
    expect(body).toContain('в той же форме, что и договор, если из закона, иных правовых актов, договора или обычаев не вытекает иное');
    expect(body).toMatch(/^1\. Соглашение об изменении или о расторжении договора/u);
    expect(body).toContain('только после получения отказа другой стороны');
    expect(body).toContain('либо неполучения ответа в срок, указанный в предложении или установленный законом либо договором, а при его отсутствии - в тридцатидневный срок');
  });

  it('453: what obligations survive termination, when does a judicial change take effect and who may claim damages?', async () => {
    const body = await readArticle('453', [1, 2, 3, 4, 5]);
    expect(body).toContain('обязательства сторон прекращаются, если иное не предусмотрено законом, договором или не вытекает из существа обязательства');
    expect(body).toContain('с момента вступления в законную силу решения суда об изменении или о расторжении договора, если этим решением не предусмотрена дата');
    expect(body).toContain('если иное не установлено законом или соглашением сторон');
    expect(body).toContain('применяются правила об обязательствах вследствие неосновательного обогащения (глава 60)');
    expect(body).toContain('существенное нарушение договора одной из сторон, другая сторона вправе требовать возмещения убытков');
  });

  it('leaves all three recovered records intact when the migration is applied again', async () => {
    const migration = readFileSync(resolve('docker/postgres/migrations/007_civil_article_boundaries.sql'), 'utf8');
    const client = await getPool().connect();
    try {
      await client.query('BEGIN');
      await client.query('CREATE TEMP TABLE code_article_versions (LIKE public.code_article_versions INCLUDING ALL) ON COMMIT DROP');
      await client.query('SET LOCAL search_path TO pg_temp');
      await client.query(`INSERT INTO pg_temp.code_article_versions
        SELECT * FROM public.code_article_versions
        WHERE code_id = 'GK_RF' AND article_number IN ('451', '452', '453')`);
      const readRecords = 'SELECT * FROM pg_temp.code_article_versions ORDER BY article_number, version_date';
      const before = await client.query(readRecords);
      expect(before.rowCount).toBe(3);
      expect((await client.query(migration)).rowCount).toBe(0);
      const after = await client.query(readRecords);
      expect(after.rows).toEqual(before.rows);
    } finally {
      try {
        await client.query('ROLLBACK');
      } finally {
        client.release();
      }
    }
  });
});
