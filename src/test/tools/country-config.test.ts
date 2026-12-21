import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { z } from 'zod';
import { countryConfigSchema, loadCountryConfig, compilePattern } from '../../tools/country-config.js';

const config = JSON.parse(readFileSync(new URL('../../../config/countries/RU.json', import.meta.url), 'utf8'));
const configDirectory = new URL('../../../config/countries/', import.meta.url);
const builtModule = new URL('../../../dist/tools/country-config.js', import.meta.url);

describe('country rendering config', () => {
  let directory: string;
  beforeEach(() => { directory = mkdtempSync(join(tmpdir(), 'law7-country-')); });
  afterEach(() => { rmSync(directory, { recursive: true, force: true }); });

  it('publishes the same schema as the runtime validator', () => {
    const schema = JSON.parse(readFileSync(new URL('../../../config/countries/schema.json', import.meta.url), 'utf8'));
    expect(schema).toEqual(z.toJSONSchema(countryConfigSchema, { reused: 'ref' }));
  });

  it.each(readdirSync(configDirectory).filter(file => /^[A-Z]{2}\.json$/.test(file)))('runs every shared positive and negative example in %s', file => {
    const rules = loadCountryConfig(file.slice(0, 2))!;
    for (const patterns of Object.values(rules.patterns)) {
      for (const rule of patterns) {
        const regex = compilePattern(rule);
        for (const sample of rule.mustMatch) expect(regex.test(sample), sample).toBe(true);
        for (const sample of rule.mustNotMatch) expect(regex.test(sample), sample).toBe(false);
      }
    }
  });

  // CI and the contribution guide build before running the tests. A standalone
  // Vitest run on a fresh checkout can still exercise the source module.
  it.runIf(existsSync(builtModule))('loads the compiled country config from another working directory', () => {
    const script = `import { loadCountryConfig } from ${JSON.stringify(builtModule.href)}; console.log(loadCountryConfig('RU').locale);`;
    const output = execFileSync(process.execPath, ['--input-type=module', '-e', script], {
      cwd: directory, encoding: 'utf8',
    });
    expect(output.trim()).toBe('ru-RU');
  });

  it('returns undefined for a country without a config file', () => {
    expect(loadCountryConfig('ZZ', directory)).toBeUndefined();
  });

  it('distinguishes an absent config directory from absent country rules', () => {
    expect(() => loadCountryConfig('ZZ', join(directory, 'missing'))).toThrow(/country config directory/i);
  });

  it.each([
    ['malformed JSON', '{', 'JSON syntax'],
    ['unknown key', JSON.stringify({ ...config, unexpected: true }), 'root (unrecognized_keys)'],
    ['invalid shape', JSON.stringify({ locale: 'en' }), 'patterns'],
    ['invalid regex', JSON.stringify({ ...config, patterns: { ...config.patterns, editorialNotes: [{ pattern: '[', flags: '', mustMatch: ['x'], mustNotMatch: ['y'] }] } }), 'patterns.editorialNotes[0].pattern'],
    ['global flag', JSON.stringify({ ...config, patterns: { ...config.patterns, editorialNotes: [{ pattern: 'x', flags: 'g', mustMatch: ['x'], mustNotMatch: ['y'] }] } }), 'patterns.editorialNotes.0.flags'],
  ])('reports %s as a config error', (_name, contents, location) => {
    writeFileSync(join(directory, 'ZZ.json'), contents);
    expect(() => loadCountryConfig('ZZ', directory)).toThrow(`Invalid country config for ZZ: ${location}`);
  });

  it('loads a synthetic non-Russian country from the same format', () => {
    const synthetic = { locale: 'en', patterns: { editorialNotes: [], amendmentNotes: [], historyNotes: [], repealNotices: [
      { pattern: '^Repealed by act [0-9]+$', flags: 'i', mustMatch: ['REPEALED BY ACT 1'], mustNotMatch: ['The rule stands'] },
    ] } };
    writeFileSync(join(directory, 'ZZ.json'), JSON.stringify(synthetic));
    const loaded = loadCountryConfig('ZZ', directory)!;
    const regex = compilePattern(loaded.patterns.repealNotices[0]);
    expect(regex.test('REPEALED BY ACT 1')).toBe(true);
    expect(regex.test('(Утратила силу - Федеральный закон от 05.05.2014 № 99-ФЗ)')).toBe(false);
  });
});
