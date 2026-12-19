/**
 * get-regional-koap-article names no country in its query (ADR 0004, issue #110):
 * region_id and code_id name the code, and the article's own country_id is
 * passed through to the join with `regional_codes`.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

vi.mock('../../db/postgres.js', () => ({
  query: vi.fn(),
}));

import { query } from '../../db/postgres.js';
import {
  executeGetRegionalKoapArticle,
  GetRegionalKoapArticleInputSchema,
} from '../../tools/get-regional-koap-article.js';

/** A two-letter or three-letter upper-case value, the shape of a country code. */
const COUNTRY_CODE_SHAPE = /^[A-Z]{2,3}$/;

describe('get-regional-koap-article', () => {
  beforeEach(() => {
    vi.mocked(query).mockReset();
  });

  it('sends no country code and joins the code of the same country', async () => {
    vi.mocked(query).mockResolvedValueOnce([
      {
        code_id: 'KOAP_MOSCOW',
        code_name: 'Кодекс города Москвы об административных правонарушениях',
        region_id: '77',
        region_name: 'Москва',
        article_number: '5.35',
        article_content: 'Текст статьи',
        is_current: true,
      },
    ]);

    const result = await executeGetRegionalKoapArticle(
      GetRegionalKoapArticleInputSchema.parse({ region_id: '77', article_number: '5.35' })
    );

    expect(result).toContain('Article 5.35');
    const [[sql, params]] = vi.mocked(query).mock.calls;
    expect(params).toEqual(['77', 'KOAP_MOSCOW', '5.35']);
    expect((params as unknown[]).filter((p) => COUNTRY_CODE_SHAPE.test(String(p)))).toEqual([]);
    expect(sql).not.toContain('country_code');
    expect(sql).toContain('ON rc.country_id = a.country_id');
    expect(sql).toContain('WHERE a.region_id = $1');
  });

  it('numbers the version date after the three identifying parameters', async () => {
    vi.mocked(query).mockResolvedValueOnce([]).mockResolvedValueOnce([{ articles: '0', codes: '0' }]);

    const result = await executeGetRegionalKoapArticle(
      GetRegionalKoapArticleInputSchema.parse({
        region_id: '78',
        article_number: '1.1',
        version_date: '2020-01-01',
      })
    );

    expect(result).toContain('## No regional data');
    const [[sql, params]] = vi.mocked(query).mock.calls;
    expect(params).toEqual(['78', 'KOAP_SPB', '1.1', '2020-01-01']);
    expect(sql).toContain('AND a.version_date <= $4');
  });
});
