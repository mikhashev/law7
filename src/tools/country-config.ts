import { readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { z } from 'zod';

const configDirectory = fileURLToPath(new URL('../../config/countries/', import.meta.url));

const patternSchema = z.strictObject({
  pattern: z.string().min(1),
  // Unicode is implicit in both engines. Global matching is a caller operation.
  flags: z.string().regex(/^i?m?s?$/),
  mustMatch: z.array(z.string()).min(1),
  mustNotMatch: z.array(z.string()).min(1),
});

export const countryConfigSchema = z.strictObject({
  locale: z.string().min(1),
  patterns: z.strictObject({
    editorialNotes: z.array(patternSchema),
    amendmentNotes: z.array(patternSchema),
    repealNotices: z.array(patternSchema),
    historyNotes: z.array(patternSchema),
  }),
});

export type CountryConfig = z.infer<typeof countryConfigSchema>;
type Pattern = z.infer<typeof patternSchema>;

export function compilePattern(rule: Pattern, global = false): RegExp {
  return new RegExp(rule.pattern, rule.flags + 'u' + (global ? 'g' : ''));
}

/** A missing country file is supported; a broken installation or rule is an error. */
export function loadCountryConfig(country: string, directory = configDirectory): CountryConfig | undefined {
  if (!/^[A-Z]{2}$/.test(country)) throw new Error(`Invalid country code: ${country}`);
  try {
    if (!statSync(directory).isDirectory()) throw new Error('Expected a directory');
  } catch (cause) {
    throw new Error('Cannot read country config directory', { cause });
  }

  let raw: string;
  try {
    raw = readFileSync(join(directory, `${country}.json`), 'utf8');
  } catch (cause) {
    if ((cause as NodeJS.ErrnoException).code === 'ENOENT') return undefined;
    throw new Error(`Cannot read country config for ${country}`, { cause });
  }

  let location = 'JSON syntax';
  try {
    const config = countryConfigSchema.parse(JSON.parse(raw));
    for (const [group, patterns] of Object.entries(config.patterns)) {
      for (const [index, rule] of patterns.entries()) {
        location = `patterns.${group}[${index}].pattern`;
        compilePattern(rule);
      }
    }
    return config;
  } catch (cause) {
    if (cause instanceof z.ZodError) {
      const issue = cause.issues[0];
      location = `${issue.path.join('.') || 'root'} (${issue.code})`;
    }
    throw new Error(`Invalid country config for ${country}: ${location}`, { cause });
  }
}
