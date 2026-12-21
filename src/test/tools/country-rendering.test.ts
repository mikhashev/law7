import { describe, expect, it, vi } from 'vitest';
import { types } from 'pg';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import * as countryConfig from '../../tools/country-config.js';
import { executeQueryLaws, QueryLawsInputSchema } from '../../tools/query-laws.js';
import { executeGetLaw, GetLawInputSchema } from '../../tools/get-law.js';
import { executeGetSupremeCourtResolution, GetSupremeCourtResolutionInputSchema } from '../../tools/get-supreme-court-resolution.js';
import { executeSearchCourtDecisions, SearchCourtDecisionsInputSchema } from '../../tools/search-court-decisions.js';
import { executeSearchInterpretations, SearchInterpretationsInputSchema } from '../../tools/search-interpretations.js';
import { executeSearchRegionalLaw, SearchRegionalLawInputSchema } from '../../tools/search-regional-law.js';
import { executeGetRegionalKoapArticle, GetRegionalKoapArticleInputSchema } from '../../tools/get-regional-koap-article.js';
import { executeGetArticleVersion, GetArticleVersionInputSchema } from '../../tools/get-article-version.js';
import { executeGetCodeStructure, GetCodeStructureInputSchema } from '../../tools/get-code-structure.js';
import { executeTraceAmendmentHistory, TraceAmendmentHistoryInputSchema } from '../../tools/trace-amendment-history.js';
import { getDocumentByEoNumber, query, searchDocuments } from '../../db/postgres.js';

vi.mock('../../db/postgres.js', () => ({
  query: vi.fn(), searchDocuments: vi.fn(), getDocumentByEoNumber: vi.fn(),
}));

describe('MCP rendering contract', () => {
  const repeal = '(Статья утратила силу - Федеральный закон от 05.05.2014 № 99-ФЗ)';

  function articleRows(country: string, text: string, date = new Date(2024, 0, 5), repealedDate?: Date) {
    const code = { code: 'SYNTHETIC', name: 'Название', country_id: 17, country_code: country,
      original_eo_number: 'act', original_date: date, last_amended_date: date };
    const article = { code_id: code.code, article_number: '1', article_text: text, version_date: date,
      amendment_eo_number: 'act', amendment_date: date, is_current: true, is_repealed: !!repealedDate, repealed_date: repealedDate };
    vi.mocked(query).mockImplementation(async (sql) => {
      if (sql.includes('FROM consolidated_codes')) {
        // Mirror the database join: the code row alone contains only the foreign key.
        const { country_code, ...row } = code;
        return [sql.includes('JOIN countries') ? { ...row, country_code } : row] as any;
      }
      if (sql.includes('FROM code_article_versions')) return [article] as any;
      if (sql.includes('FROM amendment_applications')) {
        return [{ amendment_eo_number: 'act', amendment_date: date, status: 'applied', applied_at: new Date(2024, 0, 5, 23, 59) }] as any;
      }
      throw new Error('Unexpected query');
    });
  }

  it.each([
    ['RU', 'repeal notice', repeal, '## Repeal notice'],
    ['RU', 'repeal notice with a stored no-break space', '(Статья утратила силу — Федеральный закон от 05.05.2014 №\u00a0237-ФЗ)', '## Repeal notice'],
    ['RU', 'editorial note', '(Наименование в редакции Федерального закона от 30.12.2012 № 302-ФЗ)', '## Article text unavailable'],
    ['RU', 'amendment note', '(Дополнение статьёй - Федеральный закон от 08.03.2015 № 42-ФЗ)', '## Article text unavailable'],
    ['RU', 'provision with note', `1. Правило.\n${repeal}`, '## Full Text'],
    ['ZZ', 'Russian repeal notice', repeal, '## Stored article text'],
    ['ZZ', 'provision', '  Synthetic provision\n', '## Stored article text'],
  ])('classifies %s %s according to its stored country', async (country, _name, body, heading) => {
    articleRows(country, body);
    const output = await executeGetArticleVersion(GetArticleVersionInputSchema.parse({ code_id: 'SYNTHETIC', article_number: '1' }));
    expect(output).toContain(heading);
    expect(output).toContain(body);
    if (country === 'ZZ') {
      expect(output).toContain('No text recognition rules configured for ZZ');
      expect(output).not.toContain('## Repeal notice');
      expect(output).not.toContain('[REPEALED]');
      expect(output).not.toContain('## Full Text');
    }
  });

  it('quotes a Russian history note beyond the preview only for the configured country', async () => {
    const note = '(Дополнение статьей - Федеральный закон от 08.03.2015 №\u00a042-ФЗ)';
    const body = `${'Текст статьи. '.repeat(25)}\n${note}`;
    const args = TraceAmendmentHistoryInputSchema.parse({ code_id: 'SYNTHETIC', article_number: '1' });
    articleRows('RU', body);
    expect(await executeTraceAmendmentHistory(args)).toContain('**Source note from the stored text**: ' + note);
    articleRows('ZZ', body);
    expect(await executeTraceAmendmentHistory(args)).not.toContain('**Source note from the stored text**');
  });

  it('uses synthetic rules and distinguishes missing rules from a broken configuration', async () => {
    const directory = mkdtempSync(join(tmpdir(), 'law7-rendering-'));
    const load = countryConfig.loadCountryConfig;
    const spy = vi.spyOn(countryConfig, 'loadCountryConfig').mockImplementation(country => load(country, directory));
    try {
      const args = GetArticleVersionInputSchema.parse({ code_id: 'SYNTHETIC', article_number: '1' });
      const config = { locale: 'en', patterns: { editorialNotes: [], amendmentNotes: [], historyNotes: [], repealNotices: [
        { pattern: '^Repealed by act [0-9]+$', flags: 'i', mustMatch: ['REPEALED BY ACT 1'], mustNotMatch: ['The rule stands'] },
      ] } };
      const path = join(directory, 'ZZ.json');
      writeFileSync(path, JSON.stringify(config));
      articleRows('ZZ', 'REPEALED BY ACT 1');
      expect(await executeGetArticleVersion(args)).toContain('## Repeal notice');
      articleRows('ZZ', repeal);
      const output = await executeGetArticleVersion(args);
      expect(output).toContain('## Full Text\n' + repeal);
      expect(output).not.toContain('## Repeal notice');

      writeFileSync(path, JSON.stringify({ ...config, patterns: { ...config.patterns, repealNotices: [] } }));
      expect(await executeGetArticleVersion(args)).toContain('No text recognition rules configured for ZZ');
      writeFileSync(path, '{');
      await expect(executeGetArticleVersion(args)).rejects.toThrow('Invalid country config for ZZ');
    } finally {
      spy.mockRestore();
      rmSync(directory, { recursive: true, force: true });
    }
  });

  it('keeps other court codes and does not invent a missing resolution title', async () => {
    vi.mocked(query).mockResolvedValueOnce([{ court_type: 'regional', title: 'Название' }]);
    const decisions = await executeSearchCourtDecisions(SearchCourtDecisionsInputSchema.parse({}));
    expect(decisions).toContain('Court Type: regional');
    expect(decisions).toContain('Название');

    const input = GetSupremeCourtResolutionInputSchema.parse({});
    vi.mocked(query).mockResolvedValueOnce([{ title: null }]);
    expect(await executeGetSupremeCourtResolution(input)).toContain('**Untitled**');
    vi.mocked(query).mockResolvedValueOnce([{ title: null }, { title: 'Название' }]);
    const list = await executeGetSupremeCourtResolution(input);
    expect(list).toContain('**Untitled**');
    expect(list).toContain('**Название**');
  });

  it.each([['UTC', 0], ['Asia/Shanghai', -480], ['Asia/Bangkok', -420]] as const)('renders DATE and English labels under %s', async (tz, offset) => {
    const previous = process.env.TZ;
    process.env.TZ = tz;
    try {
      const date = types.getTypeParser(1082)('2024-01-05');
      expect(date.getTimezoneOffset()).toBe(offset);
      if (offset < 0) expect(date.toISOString().slice(0, 10)).toBe('2024-01-04');
      const doc = {
        id: 1, eo_number: 'example', title: 'Название', document_number: '77',
        document_date: date, publish_date: date, decision_date: date,
        full_text: 'Текст закона', content: 'Текст закона', summary: 'Решение суда',
        case_number: 'A-1', agency_name_short: 'Минфин', region_name: 'Москва',
        question: 'Вопрос закона', answer: 'Ответ закона', legal_topic: 'Право',
        legal_issues: ['Вопрос закона'], source_url: 'https://example.org',
        document_type: 'letter', court_type: 'supreme', decision_type: 'plenary_resolution',
        binding_nature: 'mandatory', articles_interpreted: { SYNTHETIC: ['1'] },
        related_laws: { SYNTHETIC: ['1'] }, status: 'historical', chapter_number: '2',
        article_number: '1', article_content: 'Текст закона', version_date: date,
        effective_from: date, effective_until: '2024-01-06', is_current: true,
      };
      vi.mocked(query).mockResolvedValue([doc]);
      vi.mocked(searchDocuments).mockResolvedValue([doc] as any);
      vi.mocked(getDocumentByEoNumber).mockResolvedValue(doc as any);
      const singleResolution = await executeGetSupremeCourtResolution(GetSupremeCourtResolutionInputSchema.parse({ case_number: 'A-1' }));
      vi.mocked(query).mockResolvedValueOnce([doc, doc]);
      const multipleResolutions = await executeGetSupremeCourtResolution(GetSupremeCourtResolutionInputSchema.parse({}));
      vi.mocked(query).mockResolvedValueOnce([{ ...doc, binding_nature: 'official' }]);
      const interpretations = await executeSearchInterpretations(SearchInterpretationsInputSchema.parse({}));
      const cases = [
        [await executeQueryLaws(QueryLawsInputSchema.parse({ query: 'law' })), ['Date: 2024-01-05', 'Number: 77', 'Text:\nТекст закона']],
        [await executeGetLaw(GetLawInputSchema.parse({ eo_number: 'example' })), ['**Document Date**: 2024-01-05', '**Publish Date**: 2024-01-05']],
        [singleResolution, ['Date: 2024-01-05', 'Number: A-1', 'Summary:\nРешение суда', 'Legal Issues:', 'Interpreted Articles:', 'Binding Nature: mandatory', 'Source:']],
        [multipleResolutions, ['Date: 2024-01-05', 'Number: A-1']],
        [await executeSearchCourtDecisions(SearchCourtDecisionsInputSchema.parse({})), ['Date: 2024-01-05', 'Case Number: A-1', 'Court Type: supreme', 'Type: plenary_resolution', 'Binding Nature: mandatory', 'Legal Issues:', 'Summary:\nРешение суда', 'Source:']],
        [interpretations, ['Date: 2024-01-05', 'Agency: Минфин', 'Type: letter', 'Number: 77', 'Topic: Право', 'Binding Nature: official', 'Question:\nВопрос закона', 'Answer:\nОтвет закона', 'Related Provisions:', 'Source:']],
        [await executeSearchRegionalLaw(SearchRegionalLawInputSchema.parse({ query: 'law' })), ['Date: 2024-01-05', 'Region: Москва', 'Type:', 'Number: 77', 'Status:', 'Text:\nТекст закона', 'Source:']],
        [await executeGetRegionalKoapArticle(GetRegionalKoapArticleInputSchema.parse({ region_id: '77', article_number: '1' })), ['Version Date: 2024-01-05', 'Effective From: 2024-01-05', 'Effective Until: 2024-01-06', 'Chapter: 2', 'Article 1', 'Status:', 'Article Text:\nТекст закона', 'Source:']],
      ] as const;
      for (const [output, expected] of cases) {
        for (const fragment of expected) expect(output).toContain(fragment);
        expect(output).not.toContain('05.01.2024');
      }
      articleRows('RU', 'Правило.', date, types.getTypeParser(1082)('2024-02-03'));
      const args = { code_id: 'SYNTHETIC', article_number: '1' };
      const article = await executeGetArticleVersion(GetArticleVersionInputSchema.parse({ ...args, include_amendment_chain: true }));
      expect(article).toContain('repealed on 2024-02-03');
      expect(article).toContain('### 2024-01-05 [CURRENT]');
      expect(article).toContain('**Status**: Repealed (2024-02-03)');
      expect(article).toContain('**Version Date**: 2024-01-05');
      expect(article).toContain('**Amendment Date**: 2024-01-05');
      const structure = await executeGetCodeStructure(GetCodeStructureInputSchema.parse(args));
      expect(structure).toContain('**Last Amended**: 2024-01-05');
      expect(structure).toContain('**Version Date**: 2024-01-05');
      expect(structure).toContain('from 2024-01-05');
      const history = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(args));
      expect(history).toContain('**Repealed**: Yes (2024-02-03)');
      expect(history).toContain('### 2024-01-05 [CURRENT]');
      expect(history).toContain('**Amendment Date**: 2024-01-05');
      const codeHistory = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse({ code_id: args.code_id }));
      expect(codeHistory).toContain('**Applied At**: 2024-01-05');
    } finally {
      if (previous === undefined) delete process.env.TZ;
      else process.env.TZ = previous;
    }
  });
});
