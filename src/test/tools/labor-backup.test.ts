/**
 * Read-only checks for migration 006 on the 2026-02-11 public backup.
 * See the September 2025 text on the Social Fund website, pp. 244 and 309–310:
 * https://sfr.gov.ru/files/branches/kirov/2025/3/6_Trudovoy_kodeks_Rossiyskoy_Federatsii_ot_30-12-2001_N_197-FZ.pdf
 */
import { afterAll, describe, expect, it } from 'vitest';
import { closePool } from '../../db/postgres.js';
import { executeGetArticleVersion, GetArticleVersionInputSchema } from '../../tools/get-article-version.js';

async function laborArticle(article_number: string): Promise<string> {
  const args = GetArticleVersionInputSchema.parse({ code_id: 'TK_RF', article_number });
  return (await executeGetArticleVersion(args)).replace(/\s+/gu, ' ');
}

describe.runIf(process.env.LAW7_TEST_PUBLIC_BACKUP === '1')('labour article boundaries in the public backup', () => {
  afterAll(closePool);

  it('returns the age-limit provision under Article 336.3 and refers to Article 336.2', async () => {
    const answer = await laborArticle('336.3');
    expect(answer).toContain('Статья 336.3. Дополнительные основания');
    expect(answer).toContain('достижение предельного возраста');
    expect(answer).toContain('со статьей 336.2 настоящего Кодекса');
    expect(await laborArticle('3.363')).not.toContain('достижение предельного возраста');
  });

  it('keeps collective dispute definitions in Article 398', async () => {
    const answer = await laborArticle('398');
    expect(answer).toContain('временный добровольный отказ работников от исполнения трудовых обязанностей');
    expect(answer).not.toContain('Выдвижение требований работников');
    expect(answer).not.toContain('излагаются в письменной форме');
  });

  it('returns the form of workers’ demands under Article 399', async () => {
    const answer = await laborArticle('399');
    expect(answer).toContain('Статья 399. Выдвижение требований работников и их представителей');
    expect(answer).toContain('излагаются в письменной форме и направляются работодателю');
    expect(answer).not.toContain('временный добровольный отказ работников');
  });
});
