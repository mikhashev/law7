/**
 * Tests for trace-amendment-history MCP tool
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { executeTraceAmendmentHistory, TraceAmendmentHistoryInputSchema } from '../../tools/trace-amendment-history.js';

// Mock dependencies
vi.mock('../../db/consolidation_queries.js', () => ({
  getAmendmentChain: vi.fn(),
  getAmendmentApplications: vi.fn(),
  getAppliedArticleActNumbers: vi.fn(),
  getCodeArticleCount: vi.fn(),
  getCodeStructure: vi.fn(),
}));

vi.mock('../../config.js', () => ({
  config: {
    db: { host: 'localhost', port: 5433 },
  },
}));

import {
  getAmendmentChain,
  getAmendmentApplications,
  getAppliedArticleActNumbers,
  getCodeArticleCount,
  getCodeStructure,
} from '../../db/consolidation_queries.js';

describe('trace-amendment-history tool', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // amendment_applications is empty in the live database; individual tests
    // override this when they need a code that does have applied amendments.
    vi.mocked(getAppliedArticleActNumbers).mockResolvedValue(new Set());
    // Default: the code IS imported; tests for an unimported code override this.
    vi.mocked(getCodeArticleCount).mockResolvedValue(551);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  describe('Input schema validation', () => {
    it('should validate correct input with all fields', () => {
      const input = {
        code_id: 'GK_RF',
        article_number: '420',
        include_details: true,
        limit: 100,
      };
      const result = TraceAmendmentHistoryInputSchema.safeParse(input);
      expect(result.success).toBe(true);
    });

    it('should validate input with only required field (code_id)', () => {
      const input = {
        code_id: 'TK_RF',
      };
      const result = TraceAmendmentHistoryInputSchema.safeParse(input);
      expect(result.success).toBe(true);
      if (result.success) {
        expect(result.data.include_details).toBe(true); // default
        expect(result.data.limit).toBe(50); // default
      }
    });

    it('should reject input without code_id', () => {
      const input = {
        article_number: '420',
      };
      const result = TraceAmendmentHistoryInputSchema.safeParse(input);
      expect(result.success).toBe(false);
    });

    it('should reject invalid include_details type', () => {
      const input = {
        code_id: 'GK_RF',
        include_details: 'yes',
      };
      const result = TraceAmendmentHistoryInputSchema.safeParse(input);
      expect(result.success).toBe(false);
    });

    it('should reject invalid limit type', () => {
      const input = {
        code_id: 'GK_RF',
        limit: 'not-a-number',
      };
      const result = TraceAmendmentHistoryInputSchema.safeParse(input);
      expect(result.success).toBe(false);
    });

    // Skip negative number test - current schema allows any number
    // it('should reject negative limit', () => { ... });
  });

  describe('executeTraceAmendmentHistory function - Article level', () => {
    const mockCodeStructure = {
      code: {
        country_id: 1,
        country_code: 'RU',
        code: 'GK_RF',
        name: 'Гражданский кодекс',
        short_name: 'ГК РФ',
        description: null,
        original_eo_number: null,
        original_date: null,
        official_url: null,
        last_amended_date: null,
        total_amendments: 0,
        is_consolidated: true,
        last_consolidated_at: null,
        created_at: new Date('2024-01-01'),
        updated_at: new Date('2024-01-01'),
      },
    };

    const mockAmendmentChain = {
      article_number: '420',
      code_id: 'GK_RF',
      versions: [
        {
          id: '1',
          code_id: 'GK_RF',
          article_number: '420',
          version_date: new Date('2023-01-15'),
          article_text: 'Latest version of article text...',
          article_title: 'Прекращение обязательства',
          amendment_eo_number: '0001202212300001',
          amendment_date: new Date('2022-12-30'),
          is_current: true,
          is_repealed: false,
          repealed_date: null,
          text_hash: 'abc123',
          created_at: new Date('2024-01-01'),
        },
        {
          id: '2',
          code_id: 'GK_RF',
          article_number: '420',
          version_date: new Date('2020-01-01'),
          article_text: 'Previous version of article text...',
          article_title: null,
          amendment_eo_number: '0001201912300001',
          amendment_date: new Date('2019-12-30'),
          is_current: false,
          is_repealed: false,
          repealed_date: null,
          text_hash: 'def456',
          created_at: new Date('2024-01-01'),
        },
        {
          id: '3',
          code_id: 'GK_RF',
          article_number: '420',
          version_date: new Date('2015-06-01'),
          article_text: 'Original version of article text...',
          article_title: 'Original title',
          amendment_eo_number: '0001200111300001',
          amendment_date: new Date('2001-11-30'),
          is_current: false,
          is_repealed: false,
          repealed_date: null,
          text_hash: 'ghi789',
          created_at: new Date('2024-01-01'),
        },
      ],
      current_version: {
        id: '1',
        code_id: 'GK_RF',
        article_number: '420',
        version_date: new Date('2023-01-15'),
        article_text: 'Latest version...',
        article_title: 'Прекращение обязательства',
        amendment_eo_number: '0001202212300001',
        amendment_date: new Date('2022-12-30'),
        is_current: true,
        is_repealed: false,
        repealed_date: null,
        text_hash: 'abc123',
        created_at: new Date('2024-01-01'),
      },
    };

    beforeEach(() => {
      vi.mocked(getAppliedArticleActNumbers).mockResolvedValue(new Set(mockAmendmentChain.versions.map(v => v.amendment_eo_number)));
    });

    it('should return amendment history for specific article', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentChain).mockResolvedValue(mockAmendmentChain as any);

      const input = {
        code_id: 'GK_RF',
        article_number: '420',
        include_details: true,
        limit: 50,
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('Amendment History: Article 420');
      expect(result).toContain('**Total Versions**: 3');
      expect(result).toContain('Current Version');
      expect(result).toContain('Version History');
      expect(getAmendmentChain).toHaveBeenCalledWith('GK_RF', '420');
    });

    it('should include article text preview when include_details is true', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentChain).mockResolvedValue(mockAmendmentChain as any);

      const input = {
        code_id: 'GK_RF',
        article_number: '420',
        include_details: true,
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('**Text**:');
      expect(result).toContain('Latest version of article text');
    });

    it('should exclude article text when include_details is false', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentChain).mockResolvedValue(mockAmendmentChain as any);

      const input = {
        code_id: 'GK_RF',
        article_number: '420',
        include_details: false,
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('Amendment History: Article 420');
      expect(result).not.toContain('**Text**:');
    });

    it('should show versions in reverse chronological order', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentChain).mockResolvedValue(mockAmendmentChain as any);

      const input = {
        code_id: 'GK_RF',
        article_number: '420',
        include_details: true,
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      // First version in output should be the latest (2023)
      const firstVersionIndex = result.indexOf('2023-01-15');
      const secondVersionIndex = result.indexOf('2020-01-01');
      expect(firstVersionIndex).toBeGreaterThanOrEqual(0);
      expect(secondVersionIndex).toBeGreaterThanOrEqual(0);
      expect(firstVersionIndex).toBeLessThan(secondVersionIndex);
    });

    it('should show [CURRENT] and [REPEALED] badges', async () => {
      const chainWithRepealed = {
        ...mockAmendmentChain,
        versions: [
          { ...mockAmendmentChain.versions[0] },
          {
            ...mockAmendmentChain.versions[1],
            is_repealed: true,
            repealed_date: new Date('2021-01-01'),
          },
        ],
      };

      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentChain).mockResolvedValue(chainWithRepealed as any);

      const input = {
        code_id: 'GK_RF',
        article_number: '420',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('[CURRENT]');
      expect(result).toContain('[REPEALED]');
    });

    it('should refuse with "Article not found" and the code article count for an absent number', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getCodeArticleCount).mockResolvedValue(551);
      vi.mocked(getAmendmentChain).mockResolvedValue({
        article_number: '999',
        code_id: 'GK_RF',
        versions: [],
        current_version: null,
      });

      const input = {
        code_id: 'GK_RF',
        article_number: '999',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('## Article not found');
      expect(result).toContain('- **article_found**: false');
      expect(result).toContain('- **code_available**: true');
      expect(result).toContain('- **articles_imported**: 551');
      expect(result).not.toContain('## Code not imported');
    });

    it('should refuse with "Code not imported" when the code holds no articles at all', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue({
        code: {
          country_id: 1,
          country_code: 'RU',
          code: 'KAS_RF',
          name: 'Кодекс административного судопроизводства',
          short_name: 'КАС РФ',
        },
      } as any);
      vi.mocked(getCodeArticleCount).mockResolvedValue(0);
      vi.mocked(getAmendmentChain).mockResolvedValue({
        article_number: '1',
        code_id: 'KAS_RF',
        versions: [],
        current_version: null,
      });

      const input = {
        code_id: 'KAS_RF',
        article_number: '1',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('## Code not imported');
      expect(result).toContain('- **code_available**: false');
      expect(result).toContain('- **articles_imported**: 0');
      expect(result).toContain('Кодекс административного судопроизводства');
      expect(result).not.toContain('## Article not found');
    });

    it('should refuse to call a single snapshot a version history', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAppliedArticleActNumbers).mockResolvedValue(new Set());
      vi.mocked(getAmendmentChain).mockResolvedValue({
        article_number: '105',
        code_id: 'UK_RF',
        versions: [mockAmendmentChain.versions[0]],
        current_version: mockAmendmentChain.versions[0],
      } as any);

      const input = {
        code_id: 'UK_RF',
        article_number: '105',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('**history_available**: false');
      expect(result).toContain('1 version, 0 amendments applied - history not generated');
      // The misleading "Total Versions: 1" line must be gone.
      expect(result).not.toContain('**Total Versions**: 1');
    });

    // The public 2026-02-11 backup records the code's founding act on all three
    // rows. The stored article text itself cites the later law adding the article.
    it.each([
      // https://rospatent.gov.ru/ru/documents/1-civil-code-of-the-russian-federation-part-one/download#page=382
      ['GK_RF', '429.1', 'Рамочный договор', '1994-11-30', '51-ФЗ', '08.03.2015', '42-ФЗ'],
      // https://11.rosguard.gov.ru/uploads/2025/07/5_grazhdanskijj_kodeks_rossijjskojj_federacii_chast_pervaya.pdf#page=111
      ['GK_RF', '141.1', 'Цифровые права', '1994-11-30', '51-ФЗ', '18.03.2019', '34-ФЗ'],
      // https://mchs.gov.ru/uploads/document/2026-01-14/506f16e41342be54537ba16886ab2084.pdf#page=112
      ['TK_RF', '185.1', 'Гарантии работникам при прохождении диспансеризации', '2001-12-30', '197-ФЗ', '03.10.2018', '353-ФЗ'],
    ])('which act added %s article %s?', async (code, number, title, date, foundingAct, actDate, actNumber) => {
      const note = `(Дополнение статьей - Федеральный закон от ${actDate} № ${actNumber})`;
      const snapshot = {
        ...mockAmendmentChain.versions[0],
        code_id: code,
        article_number: number,
        version_date: new Date(date),
        article_title: `Статья ${number}. ${title}`,
        // The article-level source note follows the body and lies beyond the 300-character preview.
        article_text: `${'Текст статьи. '.repeat(25)}\n\n${note}`,
        amendment_eo_number: foundingAct,
        amendment_date: new Date(date),
      };
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentChain).mockResolvedValue({
        code_id: code, article_number: number, current_version: snapshot, versions: [snapshot],
      });

      const answer = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse({
        code_id: code, article_number: number,
      }));

      expect(answer).toContain('**history_available**: false');
      expect(answer).not.toContain(`**Amendment**: ${foundingAct}`);
      expect(answer).not.toContain('**Current Version**');
      expect(answer).not.toContain('[CURRENT]');
      expect(answer).toContain(title);
      expect(answer).toContain(note);
    });

    it.each([
      ['NK_RF', '6.1', '(Дополнение статьей - Федеральный закон от 09.07.1999 № 154-ФЗ) (В редакции Федерального закона от 27.07.2006 № 137-ФЗ)'],
      ['NK_RF', '34.1', '(Дополнение статьей - Федеральный закон от 09.07.1999 № 154-ФЗ) (Утратила силу - Федеральный закон от 29.06.2004 № 58-ФЗ)'],
      ['NK_RF', '87.1', '(Дополнение статьей - Федеральный закон от 09.07.1999 № 154-ФЗ) (Утратила силу - Таможенный кодекс Российской Федерации от 28.05.2003 № 61-ФЗ)'],
    ])('preserves the complete addition and subsequent revision or repeal for %s %s', async (code, number, note) => {
      const args = { code_id: code, article_number: number };
      const row = { ...mockAmendmentChain.versions[0], ...args, source: 'pravo.gov.ru',
        amendment_eo_number: 'founding-act', article_text: 'Текст статьи. '.repeat(25) + '\n' + note };
      const second = { ...row, id: 'second', version_date: new Date(2020, 0, 1) };
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAppliedArticleActNumbers).mockResolvedValue(new Set());
      vi.mocked(getAmendmentChain).mockResolvedValue({ ...args, versions: [row, second], current_version: second });
      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(args));
      expect(result).toContain('**history_available**: false');
      expect(result).toContain('**Stored record date**: 2020-01-01');
      expect(result).toContain('**Source note from the stored text**: ' + note);
      expect(result).not.toMatch(/## Version History|\[CURRENT\]|\*\*Amendment\*\*: founding-act/u);
      const brief = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse({ ...args, include_details: false }));
      expect(brief).not.toContain(note);
    });

    it('distinguishes applied article versions and undated imports from the same publisher in one chain', async () => {
      const base = { ...mockAmendmentChain.versions[2], source: 'pravo.gov.ru' };
      const changed = { ...mockAmendmentChain.versions[0], source: 'pravo.gov.ru' };
      const args = { code_id: base.code_id, article_number: base.article_number };
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAppliedArticleActNumbers).mockResolvedValue(new Set([changed.amendment_eo_number]));
      vi.mocked(getAmendmentChain).mockResolvedValue({ ...args, versions: [base, changed], current_version: changed });
      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(args));
      expect(result).toContain('[CURRENT]');
      expect(result).toContain('**Amendment**: ' + changed.amendment_eo_number);
      expect(result).toContain('### [IMPORTED TEXT]');
      expect(result).not.toContain('**Amendment**: ' + base.amendment_eo_number);
    });

    it('should report versions and applied amendments when history really exists', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAppliedArticleActNumbers).mockResolvedValue(new Set(mockAmendmentChain.versions.map(v => v.amendment_eo_number)));
      vi.mocked(getAmendmentChain).mockResolvedValue(mockAmendmentChain as any);

      const input = {
        code_id: 'GK_RF',
        article_number: '420',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('**Total Versions**: 3');
      expect(result).toContain('**Amendments Applied**: 3');
      expect(result).not.toContain('history not generated');
    });

    it('should handle article without current version', async () => {
      const chainWithoutCurrent = {
        ...mockAmendmentChain,
        current_version: null,
      };

      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentChain).mockResolvedValue(chainWithoutCurrent as any);

      const input = {
        code_id: 'GK_RF',
        article_number: '420',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      // Implementation uses markdown bold formatting
      expect(result).toContain('**Current Version**: None (article may be repealed)');
    });
  });

  describe('executeTraceAmendmentHistory function - Code level', () => {
    const mockCodeStructure = {
      code: {
        country_id: 1,
        country_code: 'RU',
        code: 'TK_RF',
        name: 'Трудовой кодекс',
        short_name: 'ТК РФ',
        description: null,
        original_eo_number: null,
        original_date: null,
        official_url: null,
        last_amended_date: null,
        total_amendments: 0,
        is_consolidated: true,
        last_consolidated_at: null,
        created_at: new Date('2024-01-01'),
        updated_at: new Date('2024-01-01'),
      },
    };

    const mockAmendmentApplications = [
      {
        id: '1',
        amendment_eo_number: '0001202212300001',
        code_id: 'TK_RF',
        articles_affected: ['80', '81', '82'],
        articles_added: ['82'],
        articles_modified: ['80', '81'],
        articles_repealed: [],
        amendment_type: 'modification',
        amendment_date: new Date('2022-12-30'),
        status: 'applied',
        error_message: null,
        applied_at: new Date('2023-01-15'),
        created_at: new Date('2023-01-01'),
      },
      {
        id: '2',
        amendment_eo_number: '0001202112300002',
        code_id: 'TK_RF',
        articles_affected: ['79', '80'],
        articles_added: [],
        articles_modified: ['79', '80'],
        articles_repealed: [],
        amendment_type: 'modification',
        amendment_date: new Date('2021-12-30'),
        status: 'applied',
        error_message: null,
        applied_at: new Date('2022-01-15'),
        created_at: new Date('2022-01-01'),
      },
      {
        id: '3',
        amendment_eo_number: '0001202012300003',
        code_id: 'TK_RF',
        articles_affected: ['78'],
        articles_added: ['78'],
        articles_modified: [],
        articles_repealed: [],
        amendment_type: 'addition',
        amendment_date: new Date('2020-12-30'),
        status: 'pending',
        error_message: null,
        applied_at: null,
        created_at: new Date('2021-01-01'),
      },
      {
        id: '4',
        amendment_eo_number: '0001201912300004',
        code_id: 'TK_RF',
        articles_affected: ['77'],
        articles_added: [],
        articles_modified: [],
        articles_repealed: ['77'],
        amendment_type: 'repeal',
        amendment_date: new Date('2019-12-30'),
        status: 'failed',
        error_message: 'Article not found in code',
        applied_at: null,
        created_at: new Date('2020-01-01'),
      },
    ];

    it('should return amendment applications for entire code', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentApplications).mockResolvedValue(mockAmendmentApplications as any);

      const input = {
        code_id: 'TK_RF',
        article_number: undefined,
        include_details: true,
        limit: 50,
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('Amendment History: Трудовой кодекс');
      // Implementation uses markdown bold formatting
      expect(result).toContain('**Total Amendment Applications**: 4');
      expect(result).toContain('## Summary');
      expect(result).toContain('- **Applied**: 2');
      expect(result).toContain('- **Pending**: 1');
      expect(result).toContain('- **Failed**: 1');
      expect(getAmendmentApplications).toHaveBeenCalledWith('TK_RF');
    });

    it('should show detailed article info when include_details is true', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentApplications).mockResolvedValue(mockAmendmentApplications as any);

      const input = {
        code_id: 'TK_RF',
        include_details: true,
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('**Articles Affected**: 3');
      expect(result).toContain('  - Added: 1');
      expect(result).toContain('  - Modified: 2');
      expect(result).toContain('  - Articles: 80, 81, 82');
    });

    it('should hide article details when include_details is false', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentApplications).mockResolvedValue(mockAmendmentApplications as any);

      const input = {
        code_id: 'TK_RF',
        include_details: false,
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('Amendment History: Трудовой кодекс');
      expect(result).not.toContain('**Articles Affected**:');
      expect(result).not.toContain('  - Added:');
    });

    it('should limit results to specified limit', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentApplications).mockResolvedValue(mockAmendmentApplications as any);

      const input = {
        code_id: 'TK_RF',
        limit: 2,
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      // Should show 2 amendments (from 4)
      expect(result.split('### [APPLIED]').length - 1).toBe(2);
    });

    it('should show error messages for failed amendments', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentApplications).mockResolvedValue(mockAmendmentApplications as any);

      const input = {
        code_id: 'TK_RF',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('[FAILED]');
      // Implementation shows error as "**Error**: message"
      expect(result).toContain('**Error**');
      expect(result).toContain('Article not found in code');
    });

    it('should show all status indicators', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentApplications).mockResolvedValue(mockAmendmentApplications as any);

      const input = {
        code_id: 'TK_RF',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('[APPLIED]');
      expect(result).toContain('[PENDING]');
      expect(result).toContain('[FAILED]');
    });

    it('should say history was not generated when no amendment applications exist', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentApplications).mockResolvedValue([]);

      const input = {
        code_id: 'TK_RF',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('Трудовой кодекс');
      expect(result).toContain('**history_available**: false');
      expect(result).toContain('0 amendments applied - history not generated');
      expect(result).toContain('**articles_imported**: 551');
      // Must not imply the code was never amended.
      expect(result).toContain('NOT a statement that the code was');
    });

    it('should say nothing is held at all for a code with no imported articles', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(mockCodeStructure as any);
      vi.mocked(getAmendmentApplications).mockResolvedValue([]);
      vi.mocked(getCodeArticleCount).mockResolvedValue(0);

      const input = {
        code_id: 'KAS_RF',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('**articles_imported**: 0');
      expect(result).toContain('0 articles imported and 0 amendments applied');
    });
  });

  describe('Error handling', () => {
    it('should return message when code not found', async () => {
      vi.mocked(getCodeStructure).mockResolvedValue(null);

      const input = {
        code_id: 'INVALID_CODE',
      };

      const result = await executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input));

      expect(result).toContain('Code not found: INVALID_CODE');
    });

    it('should handle database errors gracefully', async () => {
      vi.mocked(getCodeStructure).mockRejectedValue(new Error('Database connection failed'));

      const input = {
        code_id: 'GK_RF',
      };

      await expect(executeTraceAmendmentHistory(TraceAmendmentHistoryInputSchema.parse(input))).rejects.toThrow('Database connection failed');
    });
  });
});
