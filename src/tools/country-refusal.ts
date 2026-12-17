/**
 * The refusal returned when a requested country_code is not in `countries`.
 *
 * It is ordinary tool output, like `## Code not imported`: the arguments were
 * well-formed, law7 simply holds no data for that country. Answering for every
 * country instead would be a plausible-looking wrong answer (issue #172).
 */

import type { UnknownCountryCodeError } from '../db/country-errors.js';

/**
 * @param error the resolution failure
 * @param notDone what the tool did not do, e.g. "no document search was run"
 */
export function formatUnknownCountryCode(error: UnknownCountryCodeError, notDone: string): string {
  const available = error.availableCodes.length > 0 ? error.availableCodes.join(', ') : 'none';

  return [
    '## Unknown country_code',
    '',
    `**REFUSED**: ${error.message}. law7 holds no country with this code, so ${notDone}. ` +
      `This is NOT a statement about the law of ${error.countryCode} - law7 has no data for it.`,
    '',
    '- **country_available**: false',
    `- **country_code**: ${error.countryCode}`,
    `- **available_country_codes**: ${available}`,
    '',
    '### What you can do instead',
    '',
    '- Call `list-countries` to see the countries law7 holds.',
    '- Repeat the call with one of the available codes.',
    `- For the law of ${error.countryCode}, consult that country's official publication source directly.`,
    '',
  ].join('\n');
}
