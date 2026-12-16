/**
 * Trace Amendment History Tool
 * Track the amendment history for a specific article or code
 */

import { z } from 'zod';
import { numericString } from './schema-utils.js';
import type { Tool } from '@modelcontextprotocol/sdk/types.js';
import type { AmendmentChain } from '../models/ConsolidatedCode.js';
import {
  getAmendmentChain,
  getAmendmentApplications,
  getAmendmentApplicationCount,
  getCodeArticleCount,
  getCodeStructure,
} from '../db/consolidation_queries.js';

// Input schema for trace-amendment-history tool
export const TraceAmendmentHistoryInputSchema = z.object({
  code_id: z.string().describe('Code ID (e.g., "GK_RF", "TK_RF")'),
  article_number: numericString('Article number (e.g., "123"). If not provided, shows amendment history for entire code.').optional(),
  include_details: z.boolean().optional().default(true).describe('Include detailed change information'),
  limit: z.number().optional().default(50).describe('Maximum number of amendments to show'),
});

export type TraceAmendmentHistoryInput = z.infer<typeof TraceAmendmentHistoryInputSchema>;

/**
 * Format date for display
 */
function formatDate(date: Date | string | null): string {
  if (!date) return 'N/A';
  const d = typeof date === 'string' ? new Date(date) : date;
  return d.toLocaleDateString('ru-RU');
}

function previewText(text: string): string {
  return text.length > 300 ? text.slice(0, 300) + '...' : text;
}

/**
 * Format article amendment chain
 */
function formatArticleAmendmentChain(
  chain: AmendmentChain,
  includeDetails: boolean,
  amendmentsApplied: number
): string {
  const parts: string[] = [];

  parts.push(`# Amendment History: Article ${chain.article_number}`);
  parts.push('');
  parts.push(`**Code ID**: ${chain.code_id}`);

  // A single stored snapshot with no applied amendments is NOT a version history.
  // Printing "Total Versions: 1" invites the reader to believe the article was
  // never amended; say plainly that history was never generated instead.
  const hasRealHistory = chain.versions.length > 1 || amendmentsApplied > 0;
  if (!hasRealHistory) {
    parts.push('**history_available**: false');
    parts.push('');
    parts.push(
      `**${chain.versions.length} version, ${amendmentsApplied} amendments applied - history not generated.**`
    );
    parts.push('');
    parts.push(
      'law7 holds a single imported snapshot of this article and has applied no amendments ' +
        '(no rows in `amendment_applications` for this code). This is NOT evidence that the ' +
        'article was never amended - it means the amendment history has never been built. ' +
        'Do not present the snapshot below as a complete version history.'
    );
    const snapshot = chain.versions[0];
    parts.push('', '## Stored Snapshot (not a version history)', '');
    if (snapshot.article_title) parts.push(`- **Title**: ${snapshot.article_title}`);
    if (snapshot.is_repealed) {
      parts.push(`- **Repealed**: Yes${snapshot.repealed_date ? ` (${formatDate(snapshot.repealed_date)})` : ''}`);
    }
    if (includeDetails && snapshot.article_text) {
      const preview = previewText(snapshot.article_text);
      parts.push('', '**Text**:', preview);
      // The base importer stamps rows with the code's founding act. An editorial
      // note in the text may identify a later law that introduced the article.
      // Quote only standalone article-addition notes, preserving their wording.
      const lines = snapshot.article_text.split(/\r?\n/).map(line => line.trim());
      const additionNote = /^\(Дополнение стать[её]й\s*[-–—]\s*Федеральный\s+закон\s+от\s+\d{2}\.\d{2}\.\d{4}\s*№\s*\d+-ФЗ\)$/u;
      for (const note of new Set(lines)) {
        if (additionNote.test(note) && !preview.includes(note)) {
          parts.push('', `**Source note from the stored text**: ${note}`);
        }
      }
    }
    return parts.join('\n');
  }

  parts.push(`**Total Versions**: ${chain.versions.length}`);
  parts.push(`**Amendments Applied**: ${amendmentsApplied}`);
  parts.push('');

  if (chain.current_version) {
    parts.push(`**Current Version**: ${formatDate(chain.current_version.version_date)}`);
  } else {
    parts.push(`**Current Version**: None (article may be repealed)`);
  }

  parts.push('');
  parts.push('## Version History');
  parts.push('');

  // Show versions in reverse chronological order
  const sortedVersions = [...chain.versions].sort((a, b) =>
    new Date(b.version_date).getTime() - new Date(a.version_date).getTime()
  );

  for (const version of sortedVersions) {
    const isCurrent = version.is_current ? ' [CURRENT]' : '';
    const isRepealed = version.is_repealed ? ' [REPEALED]' : '';

    parts.push(`### ${formatDate(version.version_date)}${isCurrent}${isRepealed}`);
    parts.push('');

    if (version.amendment_eo_number) {
      parts.push(`- **Amendment**: ${version.amendment_eo_number}`);
      if (version.amendment_date) {
        parts.push(`- **Amendment Date**: ${formatDate(version.amendment_date)}`);
      }
    }

    if (version.article_title) {
      parts.push(`- **Title**: ${version.article_title}`);
    }

    parts.push(`- **Status**: ${version.is_current ? 'Current' : 'Historical'}`);

    if (version.is_repealed) {
      parts.push(`- **Repealed**: Yes${version.repealed_date ? ` (${formatDate(version.repealed_date)})` : ''}`);
    }

    // Show text diff if details requested
    if (includeDetails && version.article_text) {
      parts.push('');
      parts.push('**Text**:');
      parts.push(previewText(version.article_text));
    }

    parts.push('');
  }

  return parts.join('\n');
}

/**
 * Format code amendment applications
 */
function formatCodeAmendmentHistory(
  applications: any[],
  codeName: string,
  includeDetails: boolean
): string {
  const parts: string[] = [];

  parts.push(`# Amendment History: ${codeName}`);
  parts.push('');
  parts.push(`**Total Amendment Applications**: ${applications.length}`);
  parts.push('');

  // Group by status
  const applied = applications.filter(a => a.status === 'applied');
  const pending = applications.filter(a => a.status === 'pending');
  const failed = applications.filter(a => a.status === 'failed');
  const conflict = applications.filter(a => a.status === 'conflict');

  parts.push('## Summary');
  parts.push(`- **Applied**: ${applied.length}`);
  parts.push(`- **Pending**: ${pending.length}`);
  parts.push(`- **Failed**: ${failed.length}`);
  parts.push(`- **Conflict**: ${conflict.length}`);
  parts.push('');

  parts.push('## Amendment Applications');
  parts.push('');

  for (const app of applications) {
    const statusIndicators: Record<string, string> = {
      applied: '[APPLIED]',
      pending: '[PENDING]',
      failed: '[FAILED]',
      conflict: '[CONFLICT]',
    };
    const statusIndicator = statusIndicators[app.status] || '[UNKNOWN]';

    parts.push(`### ${statusIndicator} ${app.amendment_eo_number}`);
    parts.push('');

    parts.push(`- **Status**: ${app.status.toUpperCase()}`);
    if (app.amendment_date) {
      parts.push(`- **Amendment Date**: ${formatDate(app.amendment_date)}`);
    }
    if (app.amendment_type) {
      parts.push(`- **Type**: ${app.amendment_type}`);
    }
    if (app.applied_at) {
      parts.push(`- **Applied At**: ${formatDate(app.applied_at)}`);
    }

    // Articles affected
    const affectedCount = app.articles_affected?.length || 0;
    const addedCount = app.articles_added?.length || 0;
    const modifiedCount = app.articles_modified?.length || 0;
    const repealedCount = app.articles_repealed?.length || 0;

    if (includeDetails && affectedCount > 0) {
      parts.push('');
      parts.push(`**Articles Affected**: ${affectedCount}`);
      if (addedCount > 0) parts.push(`  - Added: ${addedCount}`);
      if (modifiedCount > 0) parts.push(`  - Modified: ${modifiedCount}`);
      if (repealedCount > 0) parts.push(`  - Repealed: ${repealedCount}`);

      // List affected articles
      if (app.articles_affected && app.articles_affected.length > 0) {
        parts.push(`  - Articles: ${app.articles_affected.slice(0, 10).join(', ')}${app.articles_affected.length > 10 ? '...' : ''}`);
      }
    }

    if (app.error_message) {
      parts.push('');
      parts.push(`**Error**: ${app.error_message}`);
    }

    parts.push('');
  }

  return parts.join('\n');
}

/**
 * Execute the trace-amendment-history tool
 */
export async function executeTraceAmendmentHistory(input: TraceAmendmentHistoryInput): Promise<string> {
  const { code_id, article_number, include_details, limit } = input;

  // Get code info for context
  const codeStructure = await getCodeStructure(code_id);

  if (!codeStructure) {
    return `Code not found: ${code_id}`;
  }

  if (article_number) {
    // Get amendment chain for specific article
    const chain = await getAmendmentChain(code_id, article_number);

    if (chain.versions.length === 0) {
      // "No amendment history found for this article" is a claim about the article.
      // When the code holds no articles at all it is false: law7 never imported the
      // code, so no article of it could have a history here.
      const articlesImported = await getCodeArticleCount(code_id);
      const codeName = codeStructure.code?.name ?? null;

      if (articlesImported === 0) {
        return [
          '## Code not imported',
          '',
          `**REFUSED**: law7 holds 0 articles for ${code_id}` +
            (codeName ? ` (${codeName})` : '') +
            `, so it has no amendment history - and no article text - for Article ${article_number}. ` +
            'This is NOT a statement that the article was never amended, nor that it does not exist.',
          '',
          '- **code_available**: false',
          `- **code_id**: ${code_id}`,
          `- **code_name**: ${codeName ?? 'unknown (not registered in `consolidated_codes`)'}`,
          '- **articles_imported**: 0',
          `- **article_number**: ${article_number}`,
          '',
          '### What you can do instead',
          '',
          `- Call \`get-code-structure\` with \`code_id: "${code_id}"\` to see the import status ` +
            'law7 reports for this code (0 articles / In Progress).',
          '- Consult pravo.gov.ru for the real amendment record of this code.',
          '',
        ].join('\n');
      }

      return [
        '## Article not found',
        '',
        `**REFUSED**: law7 holds ${articlesImported} article rows for ${code_id}` +
          (codeName ? ` (${codeName})` : '') +
          `, and Article ${article_number} is not among them, so there is no stored version of it ` +
          'to trace. The number is absent from law7\'s copy of the code; that does NOT establish ' +
          'that no such article exists in the code itself.',
        '',
        '- **article_found**: false',
        '- **code_available**: true',
        `- **code_id**: ${code_id}`,
        `- **article_number**: ${article_number}`,
        `- **articles_imported**: ${articlesImported}`,
        '',
        '### What you can do instead',
        '',
        `- Call \`get-code-structure\` with \`code_id: "${code_id}"\` to list the article numbers ` +
          'law7 actually holds for this code.',
        '- Verify the article number against the official source (pravo.gov.ru).',
        '',
      ].join('\n');
    }

    const amendmentsApplied = await getAmendmentApplicationCount(code_id);

    return formatArticleAmendmentChain(chain, include_details, amendmentsApplied);
  } else {
    // Get amendment applications for entire code
    const applications = await getAmendmentApplications(code_id);

    if (applications.length === 0) {
      // "No history found" reads like "this code was never amended". It is not:
      // the consolidation engine has simply never run for this code.
      const articlesImported = await getCodeArticleCount(code_id);

      return [
        `# Amendment History: ${codeStructure.code.name} (${code_id})`,
        '',
        '**history_available**: false',
        `**articles_imported**: ${articlesImported}`,
        '',
        articlesImported === 0
          ? `**0 articles imported and 0 amendments applied - law7 holds nothing for ${code_id}.**`
          : `**0 amendments applied - history not generated for ${code_id}.**`,
        '',
        'The `amendment_applications` table holds no rows for this code, so law7 cannot list, ' +
          'date or attribute any amendment to it. This is NOT a statement that the code was ' +
          'never amended - the amendment history has simply never been built. Consult ' +
          'pravo.gov.ru for the real amendment record.',
        '',
      ].join('\n');
    }

    // Limit results
    const limitedApplications = applications.slice(0, limit);

    return formatCodeAmendmentHistory(
      limitedApplications,
      codeStructure.code.name,
      include_details
    );
  }
}

/**
 * Tool definition for MCP server
 */
export const traceAmendmentHistoryTool: Tool = {
  name: 'trace-amendment-history',
  description: `Track the amendment history for a consolidated legal code or specific article.

⚠️ NO AMENDMENT HISTORY HAS BEEN GENERATED YET. The \`amendment_applications\` table is
empty and every article has exactly one stored snapshot, so for every code this tool
currently answers "N versions, 0 amendments applied - history not generated" with
\`history_available: false\`. An empty result means the history was never built, NOT that
the code or article was never amended - never report it as the latter.

When history does exist, this tool provides:
- Chronological list of amendments
- Status of each amendment (applied, pending, failed, conflict)
- Articles affected by each amendment
- Version history for specific articles

Currently supports Russian legal codes (Phase 1). Multi-country amendment tracking planned for Phase 2.

Args:
  code_id: Code ID (e.g., "GK_RF", "TK_RF")
  article_number: Article number (e.g., "123"). Optional - if not provided, shows history for entire code.
  include_details: Include detailed change information (default: true)
  limit: Maximum number of amendments to show (default: 50)

Available codes (Russia - Phase 1):
  - KONST_RF: Constitution (Конституция Российской Федерации)
  - GK_RF: Civil Code Part 1 (Гражданский кодекс)
  - GK_RF_2: Civil Code Part 2 (Гражданский кодекс ч.2)
  - GK_RF_3: Civil Code Part 3 (Гражданский кодекс ч.3)
  - GK_RF_4: Civil Code Part 4 (Гражданский кодекс ч.4)
  - UK_RF: Criminal Code (Уголовный кодекс)
  - TK_RF: Labor Code (Трудовой кодекс)
  - NK_RF: Tax Code Part 1 (Налоговый кодекс)
  - NK_RF_2: Tax Code Part 2 (Налоговый кодекс ч.2)
  - KoAP_RF: Administrative Code (КоАП РФ)
  - SK_RF: Family Code (Семейный кодекс)
  - ZhK_RF: Housing Code (Жилищный кодекс)
  - ZK_RF: Land Code (Земельный кодекс)
  - APK_RF: Arbitration Procedure Code (Арбитражный процессуальный кодекс)
  - GPK_RF: Civil Procedure Code (Гражданский процессуальный кодекс)
  - UPK_RF: Criminal Procedure Code (Уголовно-процессуальный кодекс)
  - BK_RF: Budget Code (Бюджетный кодекс)
  - GRK_RF: Urban Planning Code (Градостроительный кодекс)
  - UIK_RF: Criminal Executive Code (Уголовно-исполнительный кодекс)
  - VZK_RF: Air Code (Воздушный кодекс)
  - VDK_RF: Water Code (Водный кодекс)
  - LK_RF: Forest Code (Лесной кодекс)
  - KAS_RF: Administrative Procedure Code (Кодекс административного судопроизводства)

Examples:
  Trace history of entire Labor Code:
  { "code_id": "TK_RF" }

  Trace history of specific article:
  { "code_id": "TK_RF", "article_number": "80" }

  Trace with limited results:
  { "code_id": "TK_RF", "limit": 20 }`,
  inputSchema: {
    type: 'object',
    properties: {
      code_id: {
        type: 'string',
        description: 'Code ID (e.g., "GK_RF", "TK_RF")',
      },
      article_number: {
        type: 'string',
        description: 'Article number (e.g., "123"). If not provided, shows amendment history for entire code.',
      },
      include_details: {
        type: 'boolean',
        description: 'Include detailed change information',
        default: true,
      },
      limit: {
        type: 'number',
        description: 'Maximum number of amendments to show',
        default: 50,
      },
    },
    required: ['code_id'],
  },
};
