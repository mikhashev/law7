import { describe, expect, it } from 'vitest';
import { GetArticleVersionInputSchema } from '../../tools/get-article-version.js';
import { GetRegionalKoapArticleInputSchema } from '../../tools/get-regional-koap-article.js';
import { TraceAmendmentHistoryInputSchema } from '../../tools/trace-amendment-history.js';

describe.each([
  ['get-article-version', GetArticleVersionInputSchema, { code_id: 'KoAP_RF' }],
  ['trace-amendment-history', TraceAmendmentHistoryInputSchema, { code_id: 'KoAP_RF' }],
  ['get-regional-koap-article', GetRegionalKoapArticleInputSchema, { region_id: '77' }],
] as const)('%s article identifiers', (_name, schema, args) => {
  it('rejects a JSON number whose trailing zero has already been lost', () => {
    const input = JSON.parse('{"article_number":12.10}');
    const result = schema.safeParse({ ...args, ...input });
    expect(result.success).toBe(false);
    if (!result.success) expect(result.error.message).toContain('string');
  });

  it.each([['12.10', '12.10'], ['12.1', '12.1'], [105, '105']])(
    'preserves %j as %j', (article_number, expected) => {
      expect(schema.parse({ ...args, article_number }).article_number).toBe(expected);
    },
  );
});
