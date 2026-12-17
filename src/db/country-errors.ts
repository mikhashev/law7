/**
 * Errors raised when a requested country cannot be resolved.
 *
 * Kept apart from postgres.ts so that tools can recognise them without importing
 * the database client (and tests can mock the client without losing them).
 */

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
