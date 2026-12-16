import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterAll, describe, expect, it } from 'vitest';
import { closePool, getPool } from '../../db/postgres.js';
import { executeGetArticleVersion, GetArticleVersionInputSchema } from '../../tools/get-article-version.js';

// Compare the archived laws linked in migration 010. Fee amounts are checks
// of the imported text in the February 2026 backup.
const cases = [
  ['NK_RF_2', '2142.1', '214.2.1', 'How much time may elapse after the interest rate exceeded the threshold in paragraph 2?',
    'увеличенную на пять процентных пунктов, прошло не более трех лет'],
  ['NK_RF_2', '2842.1', '284.2.1', 'How long must the taxpayer have continuously held the securities under paragraph 1?',
    'на праве собственности или ином вещном праве более одного года'],
  ['NK_RF_2', '33332.1', '333.32.1', 'What is the fee for ethical review and examination of documents for a clinical trial of a medicinal product?',
    'исследования лекарственного препарата для медицинского применения - 135 000 рублей'],
  ['NK_RF_2', '33332.2', '333.32.2', 'What is the fee for issuing a medical device registration certificate?',
    'за выдачу регистрационного удостоверения на медицинское изделие - 11 000 рублей'],
  ['NK_RF_2', '33332.3', '333.32.3', 'What is the fee for permission for a post-registration clinical trial of a biomedical cell product?',
    'за выдачу разрешения на проведение пострегистрационного клинического исследования биомедицинского клеточного продукта - 100 000 рублей'],
  ['NK_RF_2', '33332.4', '333.32.4', 'What is the fee for confirming permission to use an unregistered in vitro diagnostic medical device?',
    'за подтверждение разрешения на применение незарегистрированного медицинского изделия для диагностики in vitro - 7 000 рублей'],
  ['NK_RF_2', '34625.1', '346.25.1', 'Which law repealed the article on the simplified patent tax system?',
    'Утратила силу - Федеральный закон от 25.06.2012 № 94-ФЗ'],
  ['GK_RF_4', '12441', '1244.1', 'On what basis does the accredited organisation’s supervisory council carry out its activities?',
    'Наблюдательный совет аккредитованной организации осуществляет свою деятельность на общественных началах'],
  ['GK_RF_4', '12442', '1244.2', 'When may the author of a work or another right holder be presumed unknown?',
    'предполагается неизвестным, если не установлено его имя или наименование'],
] as const;

describe.runIf(process.env.LAW7_TEST_PUBLIC_BACKUP === '1')('Inserted Tax Code and Civil Code IV articles in the public backup', () => {
  afterAll(closePool);

  it.each(cases)('%s %s → %s: %s', async (code_id, oldNumber, article_number, _question, expected) => {
    const lookup = (number: string) => executeGetArticleVersion(
      GetArticleVersionInputSchema.parse({ code_id, article_number: number }),
    );
    const article = (await lookup(article_number)).replace(/\s+/gu, ' ');
    expect(article).toContain(`Статья ${article_number}. `);
    expect(article).toContain(expected);
    if (article_number === '346.25.1') {
      expect(article).toContain('[REPEALED]');
      expect(article).not.toContain('ГЛАВА 263');
    }
    expect(await lookup(oldNumber)).toContain('## Article not found');
  });

  it('preserves occupied destinations and modified rows, and only applies once to an exact backup row', async () => {
    const migration = readFileSync(resolve('docker/postgres/migrations/010_code_article_numbers.sql'), 'utf8');
    const client = await getPool().connect();
    try {
      await client.query('BEGIN');
      await client.query('SET LOCAL search_path TO pg_temp');
      await client.query(`CREATE TEMP TABLE code_article_versions ON COMMIT DROP AS
        SELECT * FROM public.code_article_versions WHERE code_id = 'GK_RF_4' AND article_number = '1244.1'`);
      await client.query('INSERT INTO code_article_versions SELECT * FROM code_article_versions');
      await client.query(`UPDATE code_article_versions SET article_number = '12441',
        article_title = replace(article_title, 'Статья 1244.1.', 'Статья 12441.')
        WHERE ctid = (SELECT ctid FROM code_article_versions LIMIT 1)`);
      expect((await client.query(migration)).rowCount).toBe(0);
      await client.query("DELETE FROM code_article_versions WHERE article_number = '1244.1'");
      await client.query("UPDATE code_article_versions SET article_title = article_title || '!'");
      expect((await client.query(migration)).rowCount).toBe(0);
      await client.query("UPDATE code_article_versions SET article_title = rtrim(article_title, '!'), article_text = article_text || '!'");
      expect((await client.query(migration)).rowCount).toBe(0);
      await client.query("UPDATE code_article_versions SET article_text = left(article_text, -1)");
      expect((await client.query(migration)).rowCount).toBe(1);
      expect((await client.query(migration)).rowCount).toBe(0);
      expect((await client.query('SELECT article_number FROM code_article_versions')).rows).toEqual([{ article_number: '1244.1' }]);
    } finally {
      try {
        await client.query('ROLLBACK');
      } finally {
        client.release();
      }
    }
  });
});
