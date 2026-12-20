/**
 * The country lookup and the per-country text search configuration of the
 * database layer (ADR 0004 D1, D6; issue #110).
 *
 * `pg` is mocked: the real postgres.ts runs against an in-memory fake of
 * `countries` and `pg_ts_config`. No test here opens a database connection. The
 * last block reads the sources of `src/` as text.
 */

import { readdirSync, readFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, it, expect, vi, beforeEach } from 'vitest';

const poolQuery = vi.hoisted(() => vi.fn());

vi.mock('pg', () => {
  class Pool {
    query = poolQuery;
    on = vi.fn();
    end = vi.fn();
    connect = vi.fn(() => {
      throw new Error('tests must not connect to a database');
    });
  }
  return { default: { Pool }, Pool };
});

vi.mock('../../config.js', () => ({
  config: {
    db: { user: 'nobody', host: 'db.invalid', port: 1, database: 'none', password: '' },
    qdrant: { url: 'http://qdrant.invalid' },
    logging: { level: 'error' },
  },
}));

import {
  getCountryIdFromCode,
  searchDocuments,
  CountryRequiredError,
  InvalidCountryCodeError,
  InvalidFtsConfigError,
  UnknownCountryIdError,
} from '../../db/postgres.js';

/**
 * A row of the fake `countries`. `fts_config` is NOT NULL in the schema, but
 * the tests also hand the code a null or a missing value, as a changed query or
 * driver could.
 */
type Country = { id: number; code: string; fts_config: string | null | undefined };

const RUSSIA: Country = { id: 1, code: 'RU', fts_config: 'russian' };
/** A mocked second country searched in English. */
const SECOND: Country = { id: 2, code: 'GB', fts_config: 'english' };

/** The text search configurations the fake PostgreSQL lists in pg_ts_config. */
const INSTALLED_FTS_CONFIGS = ['english', 'russian', 'simple'];

/**
 * Point the mocked pool at a fake database holding the given countries and text
 * search configurations; document searches find nothing.
 */
function fakeDatabase(countries: Country[], installed: string[] = INSTALLED_FTS_CONFIGS): void {
  poolQuery.mockImplementation(async (text: string, params: unknown[] = []) => {
    let rows: unknown[] = [];
    if (text.includes('FROM countries WHERE code = $1')) {
      rows = countries.filter((c) => c.code === params[0]).map((c) => ({ id: c.id }));
    } else if (text.includes('FROM countries WHERE id = $1')) {
      rows = countries.filter((c) => c.id === params[0]).map((c) => ({ fts_config: c.fts_config }));
    } else if (text.includes('SELECT code, fts_config::text AS fts_config FROM countries')) {
      rows = [...countries].sort((a, b) => a.code.localeCompare(b.code));
    } else if (text.includes('SELECT code FROM countries')) {
      rows = countries.map((c) => ({ code: c.code })).sort((a, b) => a.code.localeCompare(b.code));
    } else if (text.includes('FROM pg_ts_config')) {
      rows = installed.includes(String(params[0])) ? [{ '?column?': 1 }] : [];
    }
    return { rows, rowCount: rows.length };
  });
}

/** Every SQL text sent to the mocked pool, with its parameters. */
function issued(): { text: string; params: unknown[] }[] {
  return poolQuery.mock.calls.map(([text, params]) => ({ text: String(text), params: params ?? [] }));
}

/** SQL that reads documents or their content. */
function documentQueries(): { text: string; params: unknown[] }[] {
  return issued().filter(({ text }) => /FROM documents|FROM document_content/.test(text));
}

beforeEach(() => {
  poolQuery.mockReset();
  fakeDatabase([RUSSIA]);
});

describe('getCountryIdFromCode (ADR 0004 D1)', () => {
  it.each(['RU', 'ru', 'Ru'])('compares %j exactly, upper-cased, without LOWER()', async (code) => {
    await expect(getCountryIdFromCode(code)).resolves.toBe(1);

    expect(issued()).toEqual([{ text: 'SELECT id FROM countries WHERE code = $1', params: ['RU'] }]);
  });

  it('returns null for a well-formed code law7 does not hold', async () => {
    await expect(getCountryIdFromCode('gb')).resolves.toBeNull();

    expect(issued()).toEqual([{ text: 'SELECT id FROM countries WHERE code = $1', params: ['GB'] }]);
  });

  it.each(['RUS', '', 'R1', 'R', ' RU', 'RU ', 'ру'])(
    'refuses %j with InvalidCountryCodeError and sends no query',
    async (code) => {
      await expect(getCountryIdFromCode(code)).rejects.toBeInstanceOf(InvalidCountryCodeError);
      await expect(getCountryIdFromCode(code)).rejects.toThrow('is not two ASCII letters');

      expect(issued()).toEqual([]);
    }
  );
});

describe('searchDocuments: the text search configuration of the country (ADR 0004 D6)', () => {
  it('keeps the Russian search text, so idx_document_content_full_text_russian still matches', async () => {
    await searchDocuments('налог', 10, undefined, 'RU');

    const [and, or] = documentQueries();
    expect(and.text).toContain(
      "ts_rank(to_tsvector('russian', dc.full_text), plainto_tsquery('russian', $1)) as rank"
    );
    expect(and.text).toContain(
      "WHERE to_tsvector('russian', dc.full_text) @@ plainto_tsquery('russian', $1)"
    );
    expect(and.params).toEqual(['налог', 1, 10]);
    expect(or.text).toContain("WHERE to_tsvector('russian', dc.full_text) @@ to_tsquery('russian', $1)");
  });

  it('searches a second country with its own configuration, english, not russian', async () => {
    fakeDatabase([RUSSIA, SECOND]);

    await searchDocuments('income tax', 10, undefined, 'GB');

    const searches = documentQueries();
    expect(searches).toHaveLength(2); // the AND search and its OR fallback
    for (const { text, params } of searches) {
      expect(text).toContain("to_tsvector('english', dc.full_text)");
      expect(text).toMatch(/(plainto_tsquery|to_tsquery)\('english', \$1\)/);
      expect(text).not.toContain('russian');
      expect(params[1]).toBe(2);
    }
  });

  it('reads the configuration by the resolved country id and checks it in pg_ts_config first', async () => {
    fakeDatabase([RUSSIA, SECOND]);

    await searchDocuments('income tax', 10, undefined, 'GB');

    const texts = issued().map(({ text }) => text);
    const firstSearch = texts.findIndex((text) => text.includes('FROM documents'));
    expect(texts.slice(0, firstSearch)).toEqual([
      'SELECT id FROM countries WHERE code = $1',
      'SELECT fts_config::text AS fts_config FROM countries WHERE id = $1',
      'SELECT 1 FROM pg_ts_config WHERE cfgname = $1 AND pg_ts_config_is_visible(oid)',
    ]);
    expect(issued()[2].params).toEqual(['english']);
  });

  it.each([
    "russian'",
    'public.russian',
    'Russian',
    "russian') @@ to_tsquery('x",
    'russian;',
    'russian ',
    '',
    '1russian',
    '16384', // a regconfig whose configuration was dropped prints as its OID
    'русский',
    null, // RegExp.test(null) tests the string "null", which the pattern accepts
    undefined, // likewise "undefined"
  ])('refuses the configuration %j before any search SQL, without asking pg_ts_config', async (bad) => {
    fakeDatabase([{ ...RUSSIA, fts_config: bad }]);

    const search = searchDocuments('налог', 10, undefined, 'RU');

    await expect(search).rejects.toBeInstanceOf(InvalidFtsConfigError);
    await expect(searchDocuments('налог', 10, undefined, 'RU')).rejects.toThrow(
      'does not match ^[a-z][a-z0-9_]*$'
    );
    expect(issued().filter(({ text }) => text.includes('pg_ts_config'))).toEqual([]);
    expect(documentQueries()).toEqual([]);
  });

  it.each(['russian', 'english', 'simple', 'russian_2', 'r'])(
    'lets the well-formed configuration %j pass the pattern',
    async (good) => {
      fakeDatabase([{ ...RUSSIA, fts_config: good }], [good]);

      await searchDocuments('налог', 10, undefined, 'RU');

      expect(documentQueries()[0].text).toContain(`to_tsvector('${good}', dc.full_text)`);
    }
  );

  it('refuses a country_id that countries does not hold, before any search SQL', async () => {
    fakeDatabase([RUSSIA, SECOND]);

    const search = searchDocuments('налог', 10, 999);

    await expect(search).rejects.toBeInstanceOf(UnknownCountryIdError);
    await expect(searchDocuments('налог', 10, 999)).rejects.toThrow(
      'Unknown country_id 999: law7 holds no such country'
    );
    expect(issued().filter(({ text }) => text.includes('pg_ts_config'))).toEqual([]);
    expect(documentQueries()).toEqual([]);
  });

  it('refuses a well-formed configuration that pg_ts_config does not list', async () => {
    fakeDatabase([{ ...RUSSIA, fts_config: 'klingon' }]);

    await expect(searchDocuments('налог', 10, undefined, 'RU')).rejects.toThrow(
      'The text search configuration "klingon" of country RU is refused: PostgreSQL lists no such ' +
        'text search configuration (pg_ts_config) on the search path; no document search was run'
    );
    expect(documentQueries()).toEqual([]);
  });
});

describe('searchDocuments with no country (ADR 0004 D6 (i))', () => {
  it('uses the configuration of the only country held, with no country filter', async () => {
    fakeDatabase([SECOND]);

    await searchDocuments('income tax', 10);

    const [search] = documentQueries();
    expect(search.text).toContain("to_tsvector('english', dc.full_text)");
    expect(search.text).not.toContain('country_id');
    expect(search.params).toEqual(['income tax', 10]);
  });

  it('refuses when two countries are held, names them, and runs no search', async () => {
    fakeDatabase([SECOND, RUSSIA]);

    const search = searchDocuments('tax', 10);

    await expect(search).rejects.toBeInstanceOf(CountryRequiredError);
    await expect(searchDocuments('tax', 10)).rejects.toThrow(
      'A search without country_code is refused: law7 holds 2 countries (GB, RU) and searches ' +
        'each in its own language; pass one of them. No document search was run'
    );
    expect(issued().filter(({ text }) => text.includes('pg_ts_config'))).toEqual([]);
    expect(documentQueries()).toEqual([]);
  });

  it('refuses when no country is held', async () => {
    fakeDatabase([]);

    await expect(searchDocuments('tax', 10)).rejects.toThrow('law7 holds no country');
    expect(documentQueries()).toEqual([]);
  });

  it('still searches one country of several when it is named', async () => {
    fakeDatabase([SECOND, RUSSIA]);

    await searchDocuments('налог', 10, undefined, 'RU');

    expect(documentQueries()[0].text).toContain("to_tsvector('russian', dc.full_text)");
  });
});

/** The directory `src/`, whose sources the next block reads. */
const SRC = fileURLToPath(new URL('../../', import.meta.url));

/** Every TypeScript source of `src/` outside the tests. */
function sourceFiles(dir: string = SRC): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) {
      return entry.name === 'test' ? [] : sourceFiles(path);
    }
    return entry.name.endsWith('.ts') ? [path] : [];
  });
}

/**
 * The string and template literals of a TypeScript source, comments skipped.
 * A template literal is returned with its `${...}` expressions cut out; the
 * literals inside those expressions are returned on their own.
 */
function stringLiterals(source: string): string[] {
  const literals: string[] = [];
  let i = 0;

  function readQuoted(quote: string): string {
    let value = '';
    i += 1;
    while (i < source.length && source[i] !== quote) {
      if (source[i] === '\\') {
        value += source[i + 1];
        i += 2;
      } else {
        value += source[i];
        i += 1;
      }
    }
    i += 1;
    return value;
  }

  function readTemplate(): string {
    let value = '';
    i += 1;
    while (i < source.length && source[i] !== '`') {
      if (source[i] === '\\') {
        value += source[i + 1];
        i += 2;
      } else if (source[i] === '$' && source[i + 1] === '{') {
        i += 2;
        readCode('}');
        value += '${}';
      } else {
        value += source[i];
        i += 1;
      }
    }
    i += 1;
    return value;
  }

  // Reads code up to the closing character at depth 0 (or the end), collecting literals.
  function readCode(closing: string | null): void {
    let depth = 0;
    while (i < source.length) {
      const c = source[i];
      if (c === '/' && source[i + 1] === '/') {
        i = source.indexOf('\n', i);
        if (i === -1) i = source.length;
      } else if (c === '/' && source[i + 1] === '*') {
        i = source.indexOf('*/', i + 2) + 2;
      } else if (c === "'" || c === '"') {
        literals.push(readQuoted(c));
      } else if (c === '`') {
        literals.push(readTemplate());
      } else if (c === '{') {
        depth += 1;
        i += 1;
      } else if (c === '}') {
        if (depth === 0 && closing === '}') {
          i += 1;
          return;
        }
        depth -= 1;
        i += 1;
      } else {
        i += 1;
      }
    }
  }

  readCode(null);
  return literals;
}

/** A literal that is (part of) a SQL statement. */
function isSql(literal: string): boolean {
  return /\b(SELECT|INSERT INTO|UPDATE|DELETE FROM)\b[\s\S]*\b(FROM|INTO|SET|WHERE|VALUES)\b|\bWHERE\b|\bAND\b.*[=<>]/.test(
    literal
  );
}

/** A quoted SQL literal that names a text search configuration or a country. */
const FORBIDDEN_IN_SQL = /'russian'|'english'|'simple'|'[A-Za-z]{2}'|'[A-Z]{3}'/i;

describe('no SQL string in src/ hardcodes a text search configuration or a country code (ADR 0004)', () => {
  it('the scanner finds the SQL literals it is meant to judge', () => {
    const literals = stringLiterals(
      "const a = `SELECT id FROM countries WHERE code = 'RU'`; // 'russian'\n" +
        "const b = 'SELECT 1 FROM x WHERE y = $1'; /* `SELECT 'english'` */\n" +
        "const c = `SELECT ${flag ? 'AND d.country_id = $2' : ''} FROM t WHERE to_tsvector('russian', x)`;"
    );
    const sql = literals.filter(isSql);

    expect(sql).toEqual([
      "SELECT id FROM countries WHERE code = 'RU'",
      'SELECT 1 FROM x WHERE y = $1',
      'AND d.country_id = $2',
      "SELECT ${} FROM t WHERE to_tsvector('russian', x)",
    ]);
    expect(sql.filter((literal) => FORBIDDEN_IN_SQL.test(literal))).toHaveLength(2);
  });

  it('finds none in the sources', () => {
    const files = sourceFiles();
    expect(files.map((file) => relative(SRC, file).replace(/\\/g, '/'))).toContain('db/postgres.ts');
    // The scanner reaches the search SQL itself, with the configuration cut out.
    const postgresSql = stringLiterals(readFileSync(join(SRC, 'db', 'postgres.ts'), 'utf8')).filter(isSql);
    expect(postgresSql.some((literal) => literal.includes("WHERE to_tsvector('${}', dc.full_text) @@"))).toBe(
      true
    );

    const offending = files.flatMap((file) =>
      stringLiterals(readFileSync(file, 'utf8'))
        .filter((literal) => isSql(literal) && FORBIDDEN_IN_SQL.test(literal))
        .map((literal) => `${relative(SRC, file)}: ${literal.trim().slice(0, 120)}`)
    );

    expect(offending).toEqual([]);
  });
});
