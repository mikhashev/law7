import { afterAll, describe, expect, it } from 'vitest';
import { closePool, getPool } from '../../db/postgres.js';
import { executeGetArticleVersion, GetArticleVersionInputSchema } from '../../tools/get-article-version.js';

import { executeTraceAmendmentHistory, TraceAmendmentHistoryInputSchema } from '../../tools/trace-amendment-history.js';

// Check the saved answers after migration 011 on the February 2026 public backup.
// The corresponding issue and record in the Collection of Legislation are cited there.
const cases = [
  ['GRK_RF', '81', '8.1', 'Which regulatory acts are checked for compliance with town-planning legislation?',
    'соответствием нормативных правовых актов субъектов Российской Федерации, муниципальных правовых актов законодательству о градостроительной деятельности'],
  ['GRK_RF', '82', '8.2', 'Can the planning powers of municipal bodies and a region’s authorities be redistributed between them?',
    'могут быть перераспределены между ними в порядке'],
  ['GRK_RF', '83', '8.3', 'Who establishes the procedure for monitoring construction resource prices?',
    'предоставлять указанную информацию, устанавливается Правительством Российской Федерации'],
  ['UPK_RF', '281', '28.1', 'Which 2009 law introduced this ground for terminating prosecution?',
    'Дополнение статьей - Федеральный закон от 29.12.2009 № 383-ФЗ'],
  ['UPK_RF', '401', '40.1', 'May the head of an inquiry unit assign an inquiry officer to check a report of a crime?',
    'поручать дознавателю проверку сообщения о преступлении'],
  ['VZK_RF', '83', '8.3', 'What flight-safety requirement must the equipment certification bases address?',
    'Сертификационные базисы оборудования содержат требования, необходимые для обеспечения безопасности полетов воздушных судов'],
] as const;

describe.runIf(process.env.LAW7_TEST_PUBLIC_BACKUP === '1')('Inserted provisions of the Town Planning, Criminal Procedure and Air codes', () => {
  afterAll(closePool);

  it.each(cases)('%s %s → %s: %s', async (code_id, oldNumber, article_number, _question, expected) => {
    const lookup = (number: string) => executeGetArticleVersion(
      GetArticleVersionInputSchema.parse({ code_id, article_number: number }),
    );
    const answer = (await lookup(article_number)).replace(/\s+/gu, ' ');
    expect(answer).toContain(`Статья ${article_number}. `);
    expect(answer).toContain(expected);
    expect(await lookup(oldNumber)).toContain('## Article not found');
  });

  it('preserves the three actual editorial notes in the otherwise empty UPK 28.1', async () => {
    const records = await getPool().query(
      "SELECT article_text FROM code_article_versions WHERE code_id = 'UPK_RF' AND article_number = '28.1' AND is_current",
    );
    expect(records.rows.map(row => row.article_text.replace(/\s+/gu, ' '))).toEqual([
      '(Наименование в редакции Федерального закона от 27.12.2018 № 533-ФЗ) ' +
      '(Дополнение статьей - Федеральный закон от 29.12.2009 № 383-ФЗ) (В редакции Федерального закона от 07.12.2011 № 420-ФЗ)',
    ]);
  });

  it('keeps the GRK 6.1 delegation rules and their 199-ФЗ origin out of GRK 8.1 and its amendment history', async () => {
    const input = { code_id: 'GRK_RF', article_number: '8.1' };
    const article = await executeGetArticleVersion(GetArticleVersionInputSchema.parse(input));
    expect(article).not.toContain('199-ФЗ');
    expect(article).not.toContain('временном изъятии соответствующих полномочий');
    const history = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));
    expect(history).toContain('8.1');
    expect(history).not.toContain('199-ФЗ');
  });
});
