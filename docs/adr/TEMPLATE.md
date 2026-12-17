---
status: proposed  # proposed | accepted | superseded
date: YYYY-MM-DD  # the date the decision was accepted (kept when it is later superseded)
deciders:  # the maintainer who accepts it; left empty while proposed
superseded_by:  # NNNN-short-title.md of the replacing ADR, when superseded
---

<!--
Copy this file to docs/adr/NNNN-short-title.md and keep NNNN as written:
the maintainer assigns the number when merging (see README.md in this folder).
One decision per file. Write in English. Do not record session ids, internal
role names, or the names of tools or assistants that helped draft the text.
Delete these comments before opening the pull request.
-->

# NNNN. Short title of the decision

## Context

<!--
The problem, and the measurement that shows it. Give each number its frame of
reference (docs/SCOPE.md, section 2.1): what was measured, with which
instrument or query and version, and when. Link the issue where the question
was discussed. Coverage counts are cited from docs/SCOPE.md, not restated
from memory.
-->

## Decision drivers

<!-- What the choice is judged by, most important first. -->

- …

## Prior art

<!--
How other projects or standards solve the same problem, each with a public
link and what we take from it (or why it does not fit).
-->

- …

## Options

<!--
Each option with its pros and cons, judged against the decision drivers.
Include "keep things as they are" when it is a real option. Example:

### Option 1: Store raw signature bytes next to each document

- Pro: anyone can re-verify later without fetching the portal again.
- Pro: a portal outage does not stop verification.
- Con: adds storage for every signed document.
- Con: needs a migration and a backfill.
-->

### Option 1: …

- Pro: …
- Con: …

### Option 2: …

- Pro: …
- Con: …

## Decision

<!-- The option chosen and why, in terms of the decision drivers. -->

## Consequences

<!-- What becomes easier, and what becomes harder or is given up. -->

- Easier: …
- Harder: …

## Confirmation

<!--
The measurement or observation that would show this decision was wrong and
reopen it: what to measure, how, and the threshold that counts as failure.
-->

## References

<!--
Public links only: issues, pull requests, standards, other projects. A
measurement from a non-public note is cited by its date and its numbers,
never by a path to a file that is not in the repository.
-->

- …
