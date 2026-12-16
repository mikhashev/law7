/** Replay the dated reference questions through the MCP server. See article-audit.md. */
import { readFile, readdir, writeFile } from 'node:fs/promises';
import { parseArgs } from 'node:util';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import { createServer } from '../../dist/server.js';
import { closePool } from '../../dist/db/postgres.js';

const { values } = parseArgs({
  options: {
    report: { type: 'string' },
    'check-backup': { type: 'string' },
  },
});
if (values['check-backup'] && !['data-only', 'with-output-fix'].includes(values['check-backup'])) {
  throw new Error('--check-backup accepts data-only or with-output-fix');
}
const fixtures = new URL('../test/fixtures/article_audit/', import.meta.url);
const baseline = new URL('../test/article_audit_backup_gaps.json', import.meta.url);
const client = new Client({ name: 'law7-article-audit', version: '1.0' }, { capabilities: {} });

function normalize(text) {
  return text.replace(/№/gu, 'N').normalize('NFKC').toLowerCase()
    .replace(/ё/gu, 'е').replace(/[‐‑–—]/gu, '-').replace(/\s+/gu, ' ').trim();
}

async function call(name, args) {
  const result = await client.callTool({ name, arguments: args });
  const output = result.content.filter(block => block.type === 'text').map(block => block.text).join('\n');
  if (result.isError || !output || output.startsWith('Error:')) {
    throw new Error(`${name} ${JSON.stringify(args)}: ${output}`);
  }
  return output;
}

function lookupGap(text) {
  if (text.startsWith('## Article not found\n')) return 'article_missing';
  if (text.startsWith('## Code not imported\n')) return 'code_missing';
}

function assess(text, entry) {
  const gap = lookupGap(text);
  if (gap) return gap;
  if (entry.tool === 'trace-amendment-history') {
    if (!text.startsWith(`# Amendment History: Article ${entry.article}\n`)) {
      throw new Error(`Unexpected history response for article ${entry.article}`);
    }
    if (text.includes('**history_available**: false') && /^- \*\*Amendment\*\*:/mu.test(text)) {
      return 'unverified_amendment_attribution';
    }
    // A founding-act field or a paragraph-level note cannot establish which law added the article.
    const note = normalize(`Дополнение статьей - Федеральный закон от ${entry.act_date} N ${entry.act}`);
    return normalize(text).includes(note) ? 'supported' : 'addition_note_missing';
  }
  if (!text.split('\n').includes(`# Article ${entry.article}`)) {
    throw new Error(`Unexpected article heading for ${entry.article}`);
  }
  const body = text.split(/\n## (?:Full Text|Stored article text)\n/u)[1] ?? '';
  if (entry.status === 'repealed') {
    if (!text.split('\n').some(line => line.startsWith('[REPEALED]'))) return 'repeal_unmarked';
    const act = normalize(entry.evidence).match(/\d{2}\.\d{2}\.\d{4}\s+n\s*\d+-фз/u);
    if (!act) throw new Error(`Missing repeal citation for article ${entry.article}`);
    const notice = text.split('\n## Repeal notice\n')[1] ?? body;
    return normalize(notice).includes(act[0]) ? 'supported' : 'evidence_missing';
  }
  if (text.includes('**text_available**: false')) return 'body_unavailable';
  return normalize(body).includes(normalize(entry.evidence)) ? 'supported' : 'evidence_missing';
}

function historicalOutcome(text, date, entry) {
  if (text.split('\n').includes(`# Article ${entry.article}`)) {
    if (text.includes('[IMPORTED TEXT]') || text.includes('[IMPORTED SNAPSHOT]') ||
        text.includes('Effective date of this wording: unverified')) {
      return 'unverified_snapshot_returned';
    }
    return assess(text, entry);
  }
  if (!text.includes(`**requested_date**: ${date}`)) return 'unexpected_response';
  if (lookupGap(text)) return lookupGap(text);
  if (text.startsWith('## No historical version available\n') && text.includes('**history_available**: false')) {
    return 'no_historical_version';
  }
  return 'unexpected_response';
}

async function datedLookup(code_id, entry, date) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error(`Invalid probe date for ${code_id}/${entry.article}`);
  const args = { code_id, article_number: entry.article, as_of_date: date };
  const response = await call('get-article-version', args);
  return { date, status: historicalOutcome(response, date, entry), response };
}

async function replay() {
  const results = [];
  const keys = new Set();
  const files = (await readdir(fixtures)).filter(name => name.endsWith('.json')).sort();
  for (const file of files) {
    const { code_id, sources, cases } = JSON.parse(await readFile(new URL(file, fixtures), 'utf8'));
    for (const entry of cases) {
      const tool = entry.tool ?? 'get-article-version';
      const key = [code_id, tool, entry.article].join('/');
      const source = sources[entry.source];
      if (!['get-article-version', 'trace-amendment-history'].includes(tool) || keys.has(key) ||
          !source?.url || !source.edition || !entry.locator || !entry.evidence || !entry.question || !entry.answer) {
        throw new Error(`Duplicate or incomplete control: ${key}`);
      }
      keys.add(key);
      const args = { code_id, article_number: entry.article };
      const response = await call(tool, args);
      const row = {
        key, status: assess(response, entry), question: entry.question, answer: entry.answer,
        evidence: entry.evidence, locator: entry.locator, source: source.url, edition: source.edition,
        corroboration: entry.corroboration, response,
      };
      if (tool === 'get-article-version') {
        row.historical = await datedLookup(code_id, entry, source.historical_probe_date);
      }
      results.push(row);
    }
  }
  return results;
}

async function replayEditionChanges() {
  const file = new URL('../constitution_editions.json', fixtures);
  const { code_id, sources, cases } = JSON.parse(await readFile(file, 'utf8'));
  const rows = [];
  const seen = new Set();
  for (const { article, question, versions } of cases) {
    const key = [code_id, 'get-article-version', article].join('/');
    if (!question || seen.has(key) || versions.length !== 2 ||
        versions[0].answer === versions[1].answer || versions[0].evidence === versions[1].evidence) {
      throw new Error(`Invalid edition pair: ${key}`);
    }
    seen.add(key);
    const dates = new Set();
    for (const version of versions) {
      const source = sources[version.source];
      if (!source?.url || !source.edition || !version.locator || !version.answer || !version.evidence ||
          dates.has(source.historical_probe_date)) throw new Error(`Incomplete edition pair: ${key}`);
      dates.add(source.historical_probe_date);
      const result = await datedLookup(code_id, { article, ...version }, source.historical_probe_date);
      rows.push({
        key, question, answer: version.answer, evidence: version.evidence, locator: version.locator,
        source: source.url, edition: source.edition, ...result,
      });
    }
  }
  return rows;
}

function countStatuses(rows) {
  const counts = {};
  for (const { status } of rows) counts[status] = (counts[status] ?? 0) + 1;
  return counts;
}

const server = createServer();
const [clientTransport, serverTransport] = InMemoryTransport.createLinkedPair();
try {
  await Promise.all([client.connect(clientTransport), server.connect(serverTransport)]);
  const results = await replay();
  const historical = results.filter(row => row.historical).map(row => row.historical);
  const editionChanges = await replayEditionChanges();
  const summary = {
    questions: results.length, counts: countStatuses(results), historical: countStatuses(historical),
    editionQuestions: editionChanges.length / 2, editionOutcomes: countStatuses(editionChanges),
  };
  console.log(JSON.stringify(summary));
  if (values.report) await writeFile(values.report, JSON.stringify({ ...summary, results, editionChanges }, null, 2) + '\n');

  const gaps = Object.fromEntries(results.filter(row => row.status !== 'supported').map(row => [row.key, row.status]));
  if (values['check-backup']) {
    const expected = JSON.parse(await readFile(baseline, 'utf8'));
    const expectedGaps = values['check-backup'] === 'data-only'
      ? { ...expected.gaps, ...expected.dataOnlyOverrides } : expected.gaps;
    if (results.length !== expected.questions || summary.editionQuestions !== expected.editionQuestions) {
      throw new Error('Public-backup control count changed');
    }
    for (const key of new Set([...Object.keys(expectedGaps), ...Object.keys(gaps)])) {
      if (gaps[key] !== expectedGaps[key]) {
        console.error(`${key}: expected ${expectedGaps[key] ?? 'supported'}, got ${gaps[key] ?? 'supported'}`);
        process.exitCode = 1;
      }
    }
    const dated = results.filter(row => row.historical).map(row => ({ key: row.key, ...row.historical }));
    for (const { key, date, status } of [...dated, ...editionChanges]) {
      const expectedHistory = expectedGaps[key] === 'article_missing' ? 'article_missing' : 'no_historical_version';
      if (status !== expectedHistory) {
        console.error(`${key} on ${date}: expected ${expectedHistory}, got ${status}`);
        process.exitCode = 1;
      }
    }
  } else if (Object.keys(gaps).length || [...historical, ...editionChanges].some(row => row.status !== 'supported')) {
    console.error('Unresolved controls. Use --report FILE for individual answers.');
    process.exitCode = 1;
  }
} finally {
  await client.close();
  await server.close();
  await closePool();
}
