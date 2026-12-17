---
name: Country proposal
about: Propose a jurisdiction for law7 to cover (research about its official sources, no code yet)
title: '[COUNTRY] '
labels: country-adapters
assignees: ''

---

> **Proposals only, no code yet.** At this stage a country proposal is an issue: research about a
> jurisdiction's official sources, assessed against the questions below. Pull requests that add a
> country's source adapter code are not accepted yet. They open once all three gates in the epic
> https://github.com/mikhashev/law7/issues/120 are met: (a) Stage 3 provenance items 1–5 are done,
> including an independent `verify.py` run by someone without access to our database; (b) the
> adapter kit exists (contract ADR, template, conformance suite, schema generalisation); (c) a UK
> pilot run by the maintainers has passed as a test of the adapter contract.
>
> Russia is the `Phase 1` jurisdiction; further countries attach as source adapters in `Phase 2`
> (see [docs/ROADMAP.md](https://github.com/mikhashev/law7/blob/main/docs/ROADMAP.md)). Project
> terms such as *source adapter*, *anchor horizon* and *available / signed* are listed in
> [docs/GLOSSARY.md](https://github.com/mikhashev/law7/blob/main/docs/GLOSSARY.md). The field and
> profile names `data_license`, `anchor_horizon`, `official_pit` and `signature_served` are
> proposals from the draft adapter contract (issues #108 and #113) and may change when that
> contract is decided.
>
> **Give a frame of reference for every answer:** the URL you checked and the date you checked it.
> "Unknown" is a valid answer; a guess presented as a fact is not.

## Jurisdiction

- Country / jurisdiction:
- Level (national, regional, other):
- Language(s) of the official text:

## Official Source(s)

The outlet(s) where the state publishes law officially, with links. A third-party aggregator or
commercial database does not count, even if it is more convenient; if one is relevant, name it
separately under *Additional Context*.

law7 takes legal data, and anything that decides how it is stored (article numbers, article
boundaries, dates), only from these outlets, never from a commercial or aggregator copy, not even
to resolve an ambiguity: what the official outlets cannot settle is reported, not guessed. A test
may cite a copy made by a commercial system only when a public authority publishes it on its own
site, by that authority's URL. The rule is under *Official Sources* in
[CONTRIBUTING.md](https://github.com/mikhashev/law7/blob/main/CONTRIBUTING.md).

- Official outlet:
- URL(s):
- Act or rule that makes this outlet official (if known):
- Commercial or aggregator copies of this jurisdiction's law that an adapter must never use
  (hosts, so that they can be added to the hook's list):

## Official Point-in-Time Oracle

Does the state itself publish the text in force on a given date (a consolidated version at a date)?

- [ ] Yes
- [ ] No
- [ ] Partly / unknown

- Example URL form of a point-in-time request:
- Earliest date for which point-in-time text is available:
- Is the consolidated text official, or published "for information only"?

## Open API and Machine-Readable Formats

- Endpoints and documentation (links):
- Authentication required:
- Rate limits:
- Bulk download available:
- Formats:
  - [ ] XML
  - [ ] Akoma Ntoso
  - [ ] JSON
  - [ ] HTML
  - [ ] PDF
  - [ ] Other (please specify):

## License of the Texts (`data_license`) — Mandatory

Name the license under which the texts are published and link to the page where the source itself
states it. **A proposal without this cannot be assessed.**

- License:
- Link to where the source states it:

## Terms on the Compilation Itself

Terms that apply to the collection rather than to individual texts: database rights or sui generis
rights, and any restriction on bulk download, mirroring or redistribution (terms of service,
robots rules, API terms).

- Terms found (with links):
- Restrictions on bulk download or redistribution:

## Signatures

- [ ] Detached signatures are served
- [ ] Signatures are embedded in the artifact
- [ ] No signatures found
- [ ] Unknown

- For which documents (all, some types, some eras, a sample you checked):
- Format (for example CAdES, XAdES, PAdES) and how a signature is fetched:

## Personal Data in Artifacts

Official artifacts can embed personal identifiers that the law does not require to be published,
for example a signer's national identity or tax number or e-mail in a certificate, or an author's
name in document metadata. law7 stores official texts as published but keeps such identifiers out
of git, fixtures, manifests, public backups and logs.

- Which official artifacts embed personal identifiers (signatures, certificates, metadata), and which ones:
- What the jurisdiction's law says about republishing them (cite the act):

## Anchor Horizon (`anchor_horizon`)

The earliest date for which the source offers an official machine-readable artifact of an act.
Nothing earlier can be anchored to the source, only assumed.

- Earliest date:
- How you checked (URLs requested, date of the check):

## Stable Artifacts

Which artifacts are immutable once published (for example the as-enacted text or the as-published
PDF), and which are re-served or re-serialised over time, so that they can only be hashed as
"retrieved at time T"?

- Immutable:
- Re-served or re-serialised:

## Adapter Profile (Proposed)

Which of the proposed profiles would apply? An adapter may declare both.

- [ ] `official_pit` — the state publishes versions of the text at a date
- [ ] `signature_served` — detached signatures are available per document
- [ ] Neither (then a request for an article version at a past date would be refused, unless law7
      builds its own consolidation for this jurisdiction)

## Maintenance

- Who would maintain the adapter:
- Can they run `verify.py` (the independent verifier planned in Stage 3) without access to the law7
  database?

## Additional Context

Known third-party corpora for this jurisdiction, earlier verification attempts, language or
encoding issues, anything else that helps assess the source.
