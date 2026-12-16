/**
 * Read-only integration test for the public 2026-02-11 backup after migration 005.
 * Point the usual DB_* settings at the restored backup and set LAW7_TEST_PUBLIC_BACKUP=1.
 * Compare part 1 of each provision in the 2024-06-22 KoAP text, pp. 165–170:
 * https://www.mos.ru/upload/documents/files/1661/ot30_12_2001N195-FZKodeksRFobadminpravonarysheniyah.pdf#page=165
 */
import { afterAll, describe, expect, it } from 'vitest';
import { closePool } from '../../db/postgres.js';
import { executeGetArticleVersion, GetArticleVersionInputSchema } from '../../tools/get-article-version.js';

describe.runIf(process.env.LAW7_TEST_PUBLIC_BACKUP === '1')('KoAP answers from the public backup', () => {
  afterAll(closePool);

  it.each([
    ['8.2.1', '8.21', 'озоновый слой', 'на граждан в размере от одной тысячи до двух тысяч рублей'],
    ['8.2.2', '8.22', 'опасных химических веществ', 'на граждан в размере от пяти тысяч до десяти тысяч рублей'],
    ['8.2.3', '8.23', 'отходами животноводства', 'на граждан в размере от двух тысяч до трех тысяч рублей'],
    ['8.5.2', '8.52', 'лесопатологическом состоянии лесов', 'на должностных лиц в размере от пяти тысяч до двадцати тысяч рублей'],
  ])('which fine is in part 1 of article %s?', async (number, oldKey, subject, fine) => {
    async function lookup(article_number: string) {
      const input = GetArticleVersionInputSchema.parse({ code_id: 'KoAP_RF', article_number });
      return (await executeGetArticleVersion(input)).replace(/\s+/gu, ' ');
    }
    const answer = await lookup(number);
    const body = answer.split(/## (?:Stored article text|Full Text)/u)[1] ?? '';
    const firstPart = body.split(/\s2\.\s/u)[0];
    expect(answer).toContain(`Статья ${number}. `);
    expect(answer.split('## Metadata')[0]).toContain(subject);
    expect(firstPart).toContain(fine);
    expect((await lookup(oldKey)).split('## Metadata')[0]).not.toContain(subject);
  });
});
