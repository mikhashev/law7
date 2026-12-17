/**
 * Tests for the query-laws OR fallback tsquery builder (issue #116).
 *
 * The old fallback joined raw user terms with ' | ' and passed the result
 * to to_tsquery, so tsquery operator characters in a term raised
 * "syntax error in tsquery". buildOrTsQuery must keep every term as a
 * separate plainto_tsquery parameter: user text appears only in params,
 * never in the SQL expression.
 */

import { describe, it, expect, vi } from 'vitest';

vi.mock('../../config.js', () => ({
  config: {
    db: { user: 'law7', host: 'localhost', port: 5433, database: 'law7', password: '' },
    logging: { level: 'info' },
  },
}));

import { buildOrTsQuery } from '../../db/postgres.js';

describe('buildOrTsQuery', () => {
  it('keeps a plain two-word query as two plainto_tsquery parameters', () => {
    expect(buildOrTsQuery('tax law')).toEqual({
      expression: "plainto_tsquery('russian', $1) || plainto_tsquery('russian', $2)",
      params: ['tax', 'law'],
    });
  });

  it.each(['&', '|', '!', '(', ')', ':', "'", '<->', '*'])(
    'never lets the operator character %s reach the tsquery expression',
    (op) => {
      const plan = buildOrTsQuery(`article ${op} 5`);
      expect(plan).not.toBeNull();
      // The operator survives only as data in params (or is dropped when it
      // is a punctuation-only term); the expression is placeholders only.
      expect(plan!.expression).toMatch(
        /^plainto_tsquery\('russian', \$\d+\)( \|\| plainto_tsquery\('russian', \$\d+\))*$/
      );
      expect(plan!.params).toContain('article');
      expect(plan!.params).toContain('5');
    }
  );

  it('handles an unbalanced parenthesis as plain text', () => {
    expect(buildOrTsQuery('tax (law')).toEqual({
      expression: "plainto_tsquery('russian', $1) || plainto_tsquery('russian', $2)",
      params: ['tax', '(law'],
    });
  });

  it('keeps a leading apostrophe as parameter data', () => {
    // A term starting with an apostrophe is what raised the syntax error
    // on main; a mid-word apostrophe (o'clock) parsed fine in to_tsquery.
    const plan = buildOrTsQuery("марсианин 'нил");
    expect(plan!.params).toEqual(['марсианин', "'нил"]);
    expect(plan!.expression).not.toContain("'нил");
  });

  it('drops an operator already present in the input instead of joining around it', () => {
    // Reproduced on main at 5477519: the old fallback turned this into
    // to_tsquery('налог | | | НДС') and raised a syntax error.
    expect(buildOrTsQuery('налог | НДС')).toEqual({
      expression: "plainto_tsquery('russian', $1) || plainto_tsquery('russian', $2)",
      params: ['налог', 'НДС'],
    });
  });

  it('collapses duplicate terms', () => {
    expect(buildOrTsQuery('tax law tax law tax')!.params).toEqual(['tax', 'law']);
  });

  it('caps the number of OR terms at 64', () => {
    const input = Array.from({ length: 5000 }, (_, i) => `term${i}`).join(' ');
    const plan = buildOrTsQuery(input);
    expect(plan!.params).toHaveLength(64);
    expect(plan!.params[0]).toBe('term0');
    expect(plan!.params[63]).toBe('term63');
    expect(plan!.expression.match(/plainto_tsquery/g)).toHaveLength(64);
  });

  it.each(['!', ':', '& | !', '( )', '   ', ''])(
    'returns null for a punctuation-only or empty query %j, so no second query is issued',
    (input) => {
      expect(buildOrTsQuery(input)).toBeNull();
    }
  );

  it('keeps Cyrillic words with hyphens and digits (neighbouring case)', () => {
    expect(buildOrTsQuery('статья 5-1 гражданского кодекса')).toEqual({
      expression:
        "plainto_tsquery('russian', $1) || plainto_tsquery('russian', $2) || " +
        "plainto_tsquery('russian', $3) || plainto_tsquery('russian', $4)",
      params: ['статья', '5-1', 'гражданского', 'кодекса'],
    });
  });

  it('collapses repeated whitespace instead of emitting empty parameters', () => {
    expect(buildOrTsQuery('  tax   law  ')!.params).toEqual(['tax', 'law']);
  });
});
