/**
 * Errors raised when a requested country cannot be resolved.
 *
 * Kept apart from postgres.ts so that tools can recognise them without importing
 * the database client (and tests can mock the client without losing them).
 */

/**
 * Two ASCII letters, either case: the shape of an ISO 3166-1 alpha-2 code, as
 * a pattern string (for a JSON inputSchema and zod) that the database lookup
 * also compiles, so the two checks cannot drift apart. Kept here because this
 * module has no imports, so both the tools and postgres.ts can use it.
 */
export const COUNTRY_CODE_PATTERN = '^[A-Za-z]{2}$';

/**
 * A country_code was requested that is not in the `countries` table.
 *
 * Searching without the country filter instead would answer for every country
 * and look like an answer for the requested one (issue #172).
 */
export class UnknownCountryCodeError extends Error {
  readonly countryCode: string;
  readonly availableCodes: string[];

  constructor(countryCode: string, availableCodes: string[]) {
    const available = availableCodes.length > 0 ? availableCodes.join(', ') : 'none';
    super(`Unknown country_code '${countryCode}'; available: ${available}`);
    this.name = 'UnknownCountryCodeError';
    this.countryCode = countryCode;
    this.availableCodes = availableCodes;
  }
}

/** Both a country_id and a country_code were given, and they name different countries. */
export class CountryMismatchError extends Error {
  readonly countryId: number;
  readonly countryCode: string;
  readonly resolvedId: number;

  constructor(countryId: number, countryCode: string, resolvedId: number) {
    super(
      `country_id ${countryId} and country_code '${countryCode}' (id ${resolvedId}) ` +
        'name different countries; pass one of them'
    );
    this.name = 'CountryMismatchError';
    this.countryId = countryId;
    this.countryCode = countryCode;
    this.resolvedId = resolvedId;
  }
}

/**
 * A country code reached the database layer in a shape that is not two ASCII
 * letters (for example the alpha-3 `RUS`, an empty string or `R1`).
 *
 * Refused before any query: `countries.code` holds two upper-case letters only,
 * and the lookup compares exactly, so such an input is never folded into a
 * match (ADR 0004 D1).
 */
export class InvalidCountryCodeError extends Error {
  readonly countryCode: string;

  constructor(countryCode: string) {
    super(
      `country_code ${JSON.stringify(countryCode)} is not two ASCII letters ` +
        '(ISO 3166-1 alpha-2); no query was run'
    );
    this.name = 'InvalidCountryCodeError';
    this.countryCode = countryCode;
  }
}

/** A country_id was requested that is not in the `countries` table. */
export class UnknownCountryIdError extends Error {
  readonly countryId: number;

  constructor(countryId: number) {
    super(
      `Unknown country_id ${countryId}: law7 holds no such country, so it has no text ` +
        'search configuration to search it with; no document search was run'
    );
    this.name = 'UnknownCountryIdError';
    this.countryId = countryId;
  }
}

/**
 * A search named no country while `countries` holds several (or none).
 *
 * Each country is searched with its own text search configuration, and results
 * ranked by different configurations are not comparable, so a search without a
 * country is answered only when law7 holds exactly one (ADR 0004 D6 (i)).
 */
export class CountryRequiredError extends Error {
  readonly availableCodes: string[];

  constructor(availableCodes: string[]) {
    super(
      availableCodes.length === 0
        ? 'A search without country_code is refused: law7 holds no country, so there is no ' +
            'text search configuration to search with; no document search was run'
        : `A search without country_code is refused: law7 holds ${availableCodes.length} ` +
            `countries (${availableCodes.join(', ')}) and searches each in its own language; ` +
            'pass one of them. No document search was run'
    );
    this.name = 'CountryRequiredError';
    this.availableCodes = availableCodes;
  }
}

/**
 * The text search configuration stored for a country cannot be written into
 * SQL text: it does not match `^[a-z][a-z0-9_]*$`, or PostgreSQL does not list
 * it (visible on the search path) in `pg_ts_config`.
 *
 * The configuration enters the search SQL as a literal, so that the expression
 * index of its language matches (ADR 0004 D6); anything else is refused rather
 * than quoted or guessed.
 */
export class InvalidFtsConfigError extends Error {
  readonly ftsConfig: string;
  readonly reason: 'pattern' | 'unknown';

  constructor(country: string, ftsConfig: string, reason: 'pattern' | 'unknown') {
    const why = reason === 'pattern'
      ? 'it does not match ^[a-z][a-z0-9_]*$'
      : 'PostgreSQL lists no such text search configuration (pg_ts_config) on the search path';
    super(
      `The text search configuration ${JSON.stringify(ftsConfig)} of ${country} is refused: ` +
        `${why}; no document search was run`
    );
    this.name = 'InvalidFtsConfigError';
    this.ftsConfig = ftsConfig;
    this.reason = reason;
  }
}
