/**
 * Read-only checks for migration 006 on the 2026-02-11 public backup.
 * Collection of Legislation of the Russian Federation, retrieved 2026-12-18.
 * 336.3 and its reference to 336.2 appear as 336-3 and 336-2 in chapter 52-1.
 * 443-ФЗ of 22.12.2014, art. 1(7) https://www.szrf.ru/api/issues/document?volid=1002014052010&nd=26
 * 398 ends with the definition of a strike, followed by the heading of 399.
 * 197-ФЗ of 30.12.2001, arts. 398–399 https://www.szrf.ru/api/issues/document?volid=1002002001000&nd=99
 * 90-ФЗ of 30.06.2006, art. 1(329–330) amends both articles, including the written form in 399.
 * https://www.szrf.ru/api/issues/document?volid=1002006027000&nd=93
 * 227-ФЗ of 27.07.2010, art. 16(1) replaces part 7 of 399.
 * https://www.szrf.ru/api/issues/document?volid=1002010031000&nd=42
 * 334-ФЗ of 22.11.2011, point 1 amends parts 2, 3 and 6 of 399.
 * https://www.szrf.ru/api/issues/document?volid=1002011048000&nd=12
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
    expect(answer).toContain('в целях разрешения коллективного трудового спора.');
    expect(answer).not.toContain('Выдвижение требований работников');
    expect(answer).not.toContain('излагаются в письменной форме');
  });

  it('returns the form of workers’ demands under Article 399', async () => {
    const answer = await laborArticle('399');
    expect(answer).toContain('Статья 399. Выдвижение требований работников и их представителей');
    expect(answer).toContain('излагаются в письменной форме и направляются работодателю представительным органом работников');
    expect(answer).toContain('обязан проверить получение требований (копии требований) другой стороной коллективного трудового спора.');
    expect(answer).not.toContain('временный добровольный отказ работников');
  });
});
