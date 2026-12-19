/**
 * Shared zod helpers for MCP tool input schemas.
 */

import { z } from 'zod';
import { COUNTRY_CODE_PATTERN } from '../db/country-errors.js';

/**
 * A string field that also accepts a number.
 *
 * Article numbers ("105", "5.35") and region codes ("77") are strings in the
 * database and in our JSON schemas, but many MCP clients - the official
 * inspector CLI among them - coerce a bare `105` on the wire into the JSON
 * number `105`. Rejecting that would be a hard failure over a spelling
 * difference, so accept numeric inputs where the identifier permits it.
 *
 * This is deliberately NOT applied to `eo_number`, where leading zeros are
 * significant and a number would lose them.
 */
export function numericString(description: string, numberSchema = z.number()) {
  return z
    .union([z.string(), numberSchema])
    .transform((value) => (typeof value === 'number' ? String(value) : value))
    .describe(description);
}

/**
 * JSON numbers cannot distinguish Article 12.10 from Article 12.1.
 *
 * The integer check is a refine, not `.int()`: since zod 4 a failed `.int()`
 * aborts its union branch, and a union whose branches all abort reports only
 * a generic "Invalid input", hiding this message from the client. A refine
 * leaves the number branch as the only non-aborted one, so its issue is
 * reported as is. `Number.isSafeInteger` also keeps the old `.safe()` bound.
 */
export function articleNumber(description: string) {
  return numericString(
    description,
    z.number().refine(Number.isSafeInteger, 'Send a dotted article number as a string (e.g., "12.10").'),
  );
}

/**
 * Two ASCII letters, either case: the shape of an ISO 3166-1 alpha-2 code.
 * Defined once in db/country-errors.ts, which the database lookup also uses.
 */
export { COUNTRY_CODE_PATTERN };

/**
 * A country code as two ASCII letters (ISO 3166-1 alpha-2), case-insensitive,
 * normalised to upper case.
 *
 * The shape is checked here; whether law7 holds the country is a separate
 * question answered from the `countries` table, and a well-formed code that is
 * not there is refused by the tool rather than silently searched across every
 * country (issue #172). Mirror `COUNTRY_CODE_PATTERN` in the JSON inputSchema.
 */
export function countryCode(description: string) {
  return z
    .string()
    .regex(
      new RegExp(COUNTRY_CODE_PATTERN),
      'country_code must be two ASCII letters (ISO 3166-1 alpha-2), e.g. "RU".',
    )
    .transform((value) => value.toUpperCase())
    .describe(description);
}
