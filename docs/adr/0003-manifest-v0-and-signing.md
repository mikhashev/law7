---
status: accepted  # proposed | accepted | superseded
date: 2026-12-19  # the date the decision was accepted (kept when it is later superseded)
deciders: mikhashev  # the maintainer who accepts it; left empty while proposed
superseded_by:  # NNNN-short-title.md of the replacing ADR, when superseded
---

# 0003. Manifest v0 and how it is signed

## Context

[Issue #105](https://github.com/mikhashev/law7/issues/105) (Stage 3 item 4, `docs/ROADMAP.md:50`) asks for three things: an ADR choosing between TUF-style signed metadata and a transparency log, manifest v0 as a versioned schema, and a signed sample manifest attached to a tagged release. The manifest is what [issue #106](https://github.com/mikhashev/law7/issues/106) (`verify.py`, run by someone without our database; `docs/ROADMAP.md:51`) and [issue #107](https://github.com/mikhashev/law7/issues/107) (provenance in `get-law`) read, and gate (a) of [issue #120](https://github.com/mikhashev/law7/issues/120) waits for it (`docs/ROADMAP.md:117`).

ADR [0002](0002-source-adapter-contract-v0.md) left five points to this ADR: the definitions of record field groups 5, 7 and 8 (`version_key` and `version_key_source`, `supersession`, `coverage`), the exact split of who fills which field (its D7), and the column for the final URI and the redirect chain (`docs/adr/0002-source-adapter-contract-v0.md:273`). `docs/GLOSSARY.md` §4 kept *verification coverage* and `version_key` / `version_key_source` / `supersession` without an owner until this ADR, which defines them; they are now in §2 (`docs/GLOSSARY.md:100`, `docs/GLOSSARY.md:101`).

The proposal laid out thirteen open points (D1-D13), each with options and a recommendation, and three sub-decisions the review left to the maintainer (D2.1, D3.1, D6.1). On 2026-12-19 the maintainer accepted the recommended option of every point and option A of each sub-decision, with the refinements of review that are written into the *Decision* section. Points that were never decided here stay open (*Still open, and out of scope*).

**Frame of the line references.** Code, schema and documentation lines are cited at `24db3c1` (`main`, 2026-12-19), except `docs/GLOSSARY.md`, which this ADR changes and which is cited as changed here. The previous frame was `8096ffc`; `24db3c1` differs from it in `CHANGELOG.md`, tests, `docs/SCOPE.md` (one table row edited in place and a paragraph appended at the end of §3.1, neither cited here) and `scripts/tools/provenance/capture_sample.py` (PR 201), whose cited lines were moved to the lines holding the same text at `24db3c1` (`git diff 8096ffc 24db3c1`); every other reference is unchanged. External documents carry the date they were read.

**What exists today** (read at `24db3c1`):

- **No manifest, no release, no signed tag.** The only public data artifact was a database backup with a SHA256 in the docs; it was withdrawn on 2026-12-18 until a new archive passes the backup checks (`docs/SCOPE.md:21`, `docs/SCOPE.md:29`). Git tags `v0.1.0`, `v0.1.1` and `v0.1.2` are annotated tags without a signature block (`git cat-file -p <tag>`, observed 2026-12-19), and `gh release list` returned no release on the same day.
- **The provenance tables exist and were empty when last measured.** `source_artifacts`, `source_retrievals` and `signature_checks` held 0 rows on 2026-12-17 (`docs/SCOPE.md:20`); at `24db3c1`, `docs/SCOPE.md:180` still records that the signature sample of issue #104 has not been run. The manifest reads these tables ([ADR 0001](0001-provenance-storage.md)); its first real records need captured rows.
- **What a record could be built from**: `source_artifacts` (`docker/postgres/migrations/013_source_provenance.sql:37-66`), `source_retrievals` (`:115-131`), `signature_checks` (`:162-200`) with `reason` (`docker/postgres/migrations/014_signature_check_reason.sql:31`, `:44-45`), and the provenance columns of `document_content` (`013_source_provenance.sql:235-244`). `code_article_versions` has no provenance column, only the legacy `text_hash` (`docker/postgres/init.sql:746`, `:764`; `docs/SCOPE.md:73`).
- **The capture tool computes a Streebog-256 digest of the PDF and does not store it.** `law7.capture_sample@0.1.2` (`scripts/tools/provenance/capture_sample.py:83-84`) hashes the PDF with Streebog-256 while streaming (`:519`, `:559`) to check the signature, but the row it writes carries only the sha256 (`:583-595`), and no column holds another digest.
- **Redirects are followed and not recorded.** The fetch call passes no `allow_redirects` (`scripts/tools/provenance/capture_sample.py:505-510`); `requests` follows redirects for every method but HEAD by default and exposes them as `Response.history` and `Response.url` (requests documentation, *Redirection and History*, read 2026-12-19). Neither is read, and no column could hold them (`docs/adr/0002-source-adapter-contract-v0.md:254`).
- **Native signatures exist for part of the source.** publication.pravo.gov.ru serves a detached CAdES-BES signature (GOST R 34.10-2012, Streebog-256) for some documents and answers 404 for others, so the status is recorded per document (`docs/SCOPE.md:20`, `docs/SCOPE.md:68`). Such a signature is the publisher's statement about one PDF. It is a fact a record reports; it is not, and cannot be, the signature of our manifest.
- **A signer certificate carries personal data.** `signer_observed` keeps an allowlist of certificate fields and never names, SNILS, a personal INN or e-mail (`docs/SCOPE.md:94-103`; `scripts/tools/provenance/verify_sig.py:253-291`); signature bytes are not stored in the database (`docs/SCOPE.md:105`).
- **One precedent.** The DC Code is authenticated with TUF metadata over git through Open Law Library's TAF (`docs/RESEARCH_SIMILAR_PROJECTS.md:49`); for applications of Sigstore/Rekor or other transparency logs to law, the research notes found that "nothing of significance exists" (`docs/RESEARCH_SIMILAR_PROJECTS.md:272`).

**Numbering.** On 2026-12-19 the ADRs on `main` were 0001 and 0002, so this one is 0003.

Constraints that are not measurements but bind the choice: one maintainer holds every role today; the project has no monetization or paid tiers, ever (`docs/ROADMAP.md:121`), and no document states a rule about paid services, so "free tools only" in driver 3 is set here, not inherited; distribution stays transport-neutral (`docs/ROADMAP.md:115`, `docs/VISION.md:45`); the repository is public and CI runs on GitHub Actions; in `Phase 2` several people maintain country adapters (issue #120).

**Threats the signing scheme has to answer**:

1. **A tampered mirror** serves a manifest or record files we did not publish.
2. **Rollback or freeze.** A mirror serves an older manifest we did sign (one in which a since-replaced PDF still looks current), or never shows a newer one.
3. **A stolen maintainer key** signs a manifest we did not publish, possibly back-dated.
4. **A compromised CI** (a changed workflow, a stolen token, a poisoned action) signs on our behalf.
5. **Key loss or rotation.** Readers must learn which key to trust next without trusting a web page.
6. **A reader with only the manifest and the official source**, without our database or our server, must be able to check the manifest's signature and each record against the source.

## Decision drivers

1. **A stranger verifies with standard tools, offline.** Given the manifest files and a public key obtained once, checking the signature needs no account, no network and no software from us; re-checking records needs only the network and the official source (`docs/GLOSSARY.md:72`).
2. **Every threat above has a stated answer, or a stated gap with the trigger that closes it.**
3. **No money and little ceremony.** Free tools and services only; a routine release is a few commands for one person; nothing breaks because the maintainer is away for months.
4. **Checking a published manifest does not depend on a third party being up.** Signing may.
5. **Every claim keeps its frame** (`docs/SCOPE.md:121`): a record carries the URI, time and hash of the anchored claim (`docs/SCOPE.md:58`) and the identity and version of whatever produced it; "not measured" stays distinct from "not served" and "failed" (`docs/adr/0001-provenance-storage.md:32`).
6. **No personal data leaves the database through the manifest** (`CONTRIBUTING.md:134`).
7. **The manifest outlives the tool**: plain files, a documented schema, one canonical hash, reproducible bytes.

## Prior art

External pages read 2026-12-19, except TAF, cited from the repository's research notes, and RFC 7089, cited through ADR 0002.

- **TUF**, The Update Framework specification 1.0.37 (<https://theupdateframework.github.io/specification/latest/>): roles root, targets, snapshot and timestamp; a signature threshold per role; an expiry on every metadata file ("Clients MUST NOT trust an expired file", against freeze); version numbers a client never lets go backwards (against rollback); root rotation by signing the new root with both the old and the new keys. We take the version-number and root-chaining rules now and the full model later (D2).
- **TAF and the DC Code** (`docs/RESEARCH_SIMILAR_PROJECTS.md:49`, `docs/RESEARCH_SIMILAR_PROJECTS.md:65`): TUF metadata kept in git, with targets that are commit SHAs. It shows the model works for a statute book; it authenticates git commits, while our corpus is a database snapshot.
- **Sigstore** (<https://docs.sigstore.dev/logging/overview/>, <https://docs.sigstore.dev/cosign/signing/overview/>): keyless signing binds an ephemeral key to an OpenID Connect identity through a short-lived Fulcio certificate and records the signing event in Rekor, an append-only log whose entries "are never mutated or removed"; the public instance targets 99.5% availability; the logging overview says that "Verifiers can also monitor the log for their identities", so watching for a rogue signing under our identity is something anyone can do, not a service we receive. Fulcio puts either an e-mail address or a URI in the certificate's subject alternative name (<https://github.com/sigstore/fulcio/blob/main/docs/certificate-specification.md>). Rekor v2 (generally available 2025-10-10, <https://blog.sigstore.dev/rekor-v2-ga/>) removed the search index, rotates its log instances, moves signed time to a separate timestamp authority, and Rekor v1 will be frozen after a year's notice.
- **GitHub artifact attestations** (<https://docs.github.com/en/actions/concepts/security/artifact-attestations>): signed claims "that establish your build's provenance", signed through the Sigstore public instance for public repositories and written to its public log; SLSA v1.0 Build Level 2 on their own. **Immutable releases** (<https://docs.github.com/en/code-security/supply-chain-security/understanding-your-software-supply-chain/immutable-releases>): opt-in per repository; "Only the assets and tag are locked": the tag and the assets of a published release cannot be changed, while its title and notes stay editable; a release attestation is generated. **Deployment environments** (<https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments>): "required reviewers" must approve a job that references the environment, "a job cannot access environment secrets until one of the required reviewers approves it", one approval is enough, deployment can be limited to tag name patterns, and on the Free plan required reviewers are available for public repositories only; "Prevent self-review" stops the user who started a deployment from approving it. **Release limits** (<https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases>): each file under 2 GiB, up to 1000 assets per release.
- **OpenSSH signatures** (<https://man.openbsd.org/ssh-keygen>, <https://raw.githubusercontent.com/openssh/openssh-portable/master/PROTOCOL.sshsig>): `ssh-keygen -Y sign` and `-Y verify` make and check detached signatures bound to a non-empty namespace; an `allowed_signers` file carries `namespaces=`, `valid-after=` and `valid-before=` per key; `-O verify-time=` checks a signature at a given time instead of now, and the man page accepts that time only as `YYYYMMDD[Z]` or `YYYYMMDDHHMM[SS][Z]`. Validity intervals in allowed-signers files and the `verify-time` check both arrived in OpenSSH 8.7, released 2021-08-20 (<https://www.openssh.org/txt/release-8.7>); the 8.9 notes list a fix, "make sshsig verify-time argument parsing optional" (<https://www.openssh.org/txt/release-8.9>). Measured by review on 2026-12-19 with `OpenSSH_for_Windows_9.5p2` (`ssh-keygen -Y sign`, then `-Y verify -O verify-time=`): `20261219000000Z` verified; `20270101000000Z`, after the key's `valid-before`, was refused with "key has expired"; the RFC 3339 form `2026-12-19T00:00:00Z` was refused as an invalid `verify-time` option.
- **minisign** (<https://jedisct1.github.io/minisign/>): detached signatures with Ed25519 (and SLH-DSA), a signed "trusted comment", and a key ID in every signature; no rotation mechanism of its own.
- **JSON Schema 2020-12** (<https://json-schema.org/draft/2020-12>), **JSON Lines** (<https://jsonlines.org/>) and **RFC 8785**, JSON Canonicalization Scheme (<https://www.rfc-editor.org/rfc/rfc8785>): a schema language; one JSON value per line, UTF-8, where "a byte order mark (U+FEFF) must NOT be included" (the rule is JSON Lines'; RFC 8785 says nothing about a BOM); and one deterministic byte form per JSON value, with object keys sorted by UTF-16 code units (§3.2.3), numbers serialised as ECMAScript does, characters outside the ASCII control range written as they are, except `"` and `\` (§3.2.2.2), and lone surrogates a mandatory error (§3.2.2.2).
- **Memento, RFC 7089**, already used by ADR 0002 (`docs/adr/0002-source-adapter-contract-v0.md:45`): the date asked for and the date of the state returned are separate values. It is the model for `version_key` (D9).

## Already decided elsewhere

These are inputs. This ADR does not reopen them.

| Rule the manifest follows | Decided by |
|---|---|
| Official bytes are hashed with sha256 exactly as received, lowercase hex, never normalised; derived text is hashed after `lf-utf8-nobom-v1`, with the rule's identifier next to the hash. | `docs/SCOPE.md:47-48`; `docker/postgres/migrations/013_source_provenance.sql:49-50`, `:242-255` |
| An anchored claim is the hash together with `retrieved_at` and the exact request URI. | `docs/SCOPE.md:58` |
| Three artifact states (anchored as available or signed, reproducible, heuristic); the weakest link decides; nothing is relabelled in place. | `docs/SCOPE.md:52-62` |
| The pipeline derives the state from the recorded chain; an adapter only declares step kinds. | ADR 0002, D8 (`docs/adr/0002-source-adapter-contract-v0.md:256`) |
| A signature check records four properties and a reason, never one verdict; their values are owned by SCOPE §1.4. `signature_served = false` only after a 404. | `docs/SCOPE.md:78-90`, `docs/SCOPE.md:107`; ADR 0001 |
| "Not measured", "not served" and "failed" are three answers. | `docs/adr/0001-provenance-storage.md:32` |
| `signer_observed` keeps an allowlist; signature bytes stay out of the database; no real signature or certificate is committed. | `docs/SCOPE.md:94-105`; `CONTRIBUTING.md:134` |
| The key of a record of one official source is (country, `source_id`, `source_doc_id`); the country is ISO 3166-1 alpha-2 uppercase; a source without identifiers uses the exact request URI, never a synthesised identifier. | ADR 0002, D2-D4 (`docs/adr/0002-source-adapter-contract-v0.md:231-235`) |
| `official_pit` records the version the source served, never the date requested. | `docs/adr/0002-source-adapter-contract-v0.md:164` |
| The fetch layer returns whether a redirect happened, the final URI and the redirect chain. | `docs/adr/0002-source-adapter-contract-v0.md:254` |
| `superseded_by` of a source artifact (the source replaced the bytes) and `supersession` (a newer legal version exists) are different events and never share a field. | `docs/adr/0002-source-adapter-contract-v0.md:144` |
| A source with no declared count reports `coverage: not_measured`; a second, declared method is allowed and never presented as the source's own count. | ADR 0002, D11 (`docs/adr/0002-source-adapter-contract-v0.md:262`) |
| A program's identity is written `id@version`. | `docs/adr/0002-source-adapter-contract-v0.md:69` |
| Legal data comes from official sources only. | `CONTRIBUTING.md:47` |

## Options

Each point of issue #105 is taken in turn. The options are kept here with their pros and cons and the reason given for the recommendation, as the record of what was considered. The chosen option of each point and sub-decision is marked **(chosen)**; the others are marked *(not chosen)*. The *Decision* section states each choice and its refinements.

### D1. One file or two

`docs/adr/README.md` asks for one decision per file. Issue #105 asks for one ADR covering both the signing scheme and the record schema.

- **A (chosen). One file, with the sub-decisions numbered.** Pro: issue #105 is done only when a *signed* manifest of *these* records is published, and three points cut across both halves (D4 release, D8 redirects in the schema, D12 personal data in signed public files). Con: bends the one-decision rule; a later change to the signing half supersedes the whole file.
- *B (not chosen).* **Two ADRs**: signing (D2-D5) and records (D6-D13). Pro: follows the rule; the signing scheme can be revisited (D2's triggers) without touching the schema. Con: two reviews, and the cross-cutting points must be split or duplicated.

*Why A:* the precedent of ADR 0002 D1; the split line is given here in case a later revision prefers B.

### D2. Signing mechanism

Options, with what a stranger runs:

- *A (not chosen for v0; deferred to its triggers).* **TUF metadata** (TAF, or tuf-on-ci), the manifest files as targets. A stranger runs a TUF client from a root obtained out of band.
  - Pro: the only option that answers rollback *and* freeze by design (versions, an expiring timestamp role), and the only one with thresholds and delegations, so an adapter maintainer could later sign only their own records.
  - Pro: rotation and compromise recovery are part of the standard; works from static files on any mirror.
  - Con: with one maintainer, thresholds are cosmetic. Freshness needs an online key re-signing the timestamp role, which lives in CI (threat 4). Expiry turns maintainer absence into metadata a client refuses. TAF authenticates git commits; our corpus is a database snapshot.
  - Con: every reader needs a TUF client. Effort is high at the start and recurring.
- *B (not chosen alone; part of E).* **Sigstore keyless signing from CI, with a Rekor entry.** A release workflow signs with its GitHub Actions identity; the bundle holds the certificate, the signature and the log proof. A stranger runs `cosign verify-blob` or `sigstore verify` with the expected workflow identity.
  - Pro: no long-lived key to lose or rotate; every signature is in a public append-only log with an independent time, so a rogue signing is visible to anyone who monitors the identity.
  - Con: CI is the signer, so threat 4 is the whole threat; the log shows it after the fact, it does not prevent it. The manifest is generated from a database CI does not have, so CI signs what it is given.
  - Con: no answer to rollback or freeze (an old bundle stays valid; Rekor v2 has no search index from which a reader learns the newest entry). Signing needs Fulcio and Rekor up; offline checking needs a Sigstore trusted root obtained beforehand; reading needs cosign or sigstore-python.
- *C (not chosen alone; part of E).* **A detached signature with a long-lived maintainer key**, kept offline (D3 for the format). A stranger runs one `ssh-keygen -Y verify` (or `minisign -V`) and `sha256sum`.
  - Pro: the simplest check, fully offline, no third party in signing or checking; minutes per release.
  - Con: one key signs everything (threat 3), and a stolen key can back-date a signature into its own validity window. Rollback is answered only by a sequence number the reader remembers; freeze not at all. Key loss without a backup key breaks the chain.
- *D (not chosen).* **GitHub artifact attestations and immutable releases.** A stranger runs `gh attestation verify` and `gh release verify-asset`.
  - Pro: almost no work; immutable releases lock the tag and assets.
  - Con: everything against B, plus dependence on GitHub's API and client. The claim is *build* provenance, and the manifest is not built in CI, so the claim would overstate. Binds trust to one host, while `Phase 2` wants mirrors that depend on neither us nor our host.
- **E (chosen). C and B together, both required by the reader; A adopted by a later ADR when a trigger fires.** The maintainer signs offline (C). A release workflow first checks that signature and the hash in the signed tag, refuses on any mismatch, then adds a keyless Sigstore signature over the same file (B), with the workflow identity, never a personal account (D12).
  - Pro: for a reader who checks both signatures, a stolen maintainer key (3) is not enough without the workflow's signature, and a compromised workflow (4) is not enough without the maintainer's, provided the two are separated as stated below. The signed time in the Sigstore bundle, converted to the compact form `YYYYMMDDHHMMSSZ` that `ssh-keygen` accepts (RFC 3339 is refused, *Prior art*), is passed to `ssh-keygen -Y verify -O verify-time=`, so a key closed with `valid-before` cannot sign "into the past".
  - Pro: the minimal check (C) still runs offline with OpenSSH alone; free; a few minutes more per release than C.
  - Con: the minimal check alone gives exactly the guarantees of C, no more (D2.1). Still no freeze protection and no thresholds; two signing paths to keep working; a Sigstore outage delays a release.

| | A TUF | B Sigstore | C key | D attestations | E C + B |
|---|---|---|---|---|---|
| Tampered mirror (1) | yes | yes | yes | yes | yes |
| Rollback (2) | yes | no | sequence number | no | sequence number |
| Freeze (2) | yes | no | no | no | no |
| Stolen maintainer key (3) | threshold, root rotation | not applicable | full compromise | not applicable | needs CI too, for a reader who checks both and if the two are separated; full compromise for the minimal check |
| Compromised CI (4) | timestamp and snapshot only | full compromise | not applicable | full compromise | needs the key too |
| Key loss or rotation (5) | standard | nothing to rotate | backup key needed | nothing to rotate | keys file signed by both paths (D3.1), backup key |
| Third party needed to check | no | Sigstore trusted root | no | GitHub online, or trusted root | no for C; trusted root for B |
| Several signers, thresholds | yes | no | no | no | no |
| Effort for one maintainer | high, recurring | low | lowest | lowest | low |

**Rollback and freeze under E.** The signed header carries `sequence` (one more than the previous published manifest) and `previous_manifest_sha256` (null only for the first), so published manifests form a hash chain. `verify.py` remembers the highest `sequence` it accepted and refuses a lower one; online, it warns when a newer signed tag exists. Freeze is **not covered** for an offline reader who has never seen a newer manifest; the procedure says so.

**The signing policy lives in the verifier, not in the manifest.** Which signatures are required (C only while the workflow does not exist, then C and B) is fixed in `verify.py` and the documented procedure. A field in the manifest cannot vouch for the rules by which the manifest is checked: a forged manifest would state a weaker policy.

**Separation of the two signers (a condition of E).** E's claim about threats 3 and 4 holds only if the maintainer's signing key and the power to make the workflow sign cannot be reached from one compromised place. If the workflow signs whatever arrives on a pushed tag with a valid maintainer signature, one compromised laptop holding both the signing key and a session with the right to push tags gets both signatures with no further step. Two arrangements give the separation, and the procedure uses both:

- The release workflow's signing job references a GitHub deployment environment limited to the release tag pattern and with a required reviewer, so the job waits for an approval (*Prior art*). With one maintainer the reviewer is the maintainer, so "Prevent self-review" stays off and the separation is between devices, not people: the approval comes from the GitHub account, protected by a second factor that is not kept on the device holding the signing key.
- The signing key lives where no GitHub credential lives (offline, or on a hardware token), so stealing the key gives no right to push or approve, and taking over the account gives no maintainer signature.

Neither arrangement is visible to a reader, who cannot check it; it is a property of the procedure. A second person as reviewer would turn it into a separation of people; a second person with the right to sign is one of the triggers for A below.

#### Sub-decision D2.1: what the minimal offline check promises

The minimal check (C: OpenSSH alone, offline) takes no time from an independent source. After a rotation a legitimate old manifest passes only with `-O verify-time=`, and in that check the time can come only from the manifest or from the reader's guess; a forger with a stolen key writes the manifest's time too, so a back-dated forgery passes. The keys-file chain accepts a successor signed by a stolen key as well (D3.1). The minimal check therefore gives exactly the guarantees of C: for a reader who stops there, a stolen maintainer key is a full compromise.

- **A (chosen). Two named levels, stated in the procedure and printed by `verify.py`.** *Maintainer signature*: C's guarantees (a tampered mirror is caught, rollback is caught against a remembered `sequence`, threat 3 is not answered, and the time used is the signer's own claim). *Both signatures*: E's guarantees, with the time for `verify-time` taken only from the Sigstore bundle. Pro: keeps driver 1's offline check and says exactly what it proves. Con: two levels to explain; a reader may stop at the weaker one.
- *B (not chosen).* **Only the check of both signatures counts as verification.** The OpenSSH-only check is documented as an integrity check that does not establish who published. Pro: one guarantee, nothing weaker to misread. Con: no verification offline without a Sigstore trusted root obtained beforehand, which weakens driver 1.
- *C (not chosen).* **Keep the claim of E without a level.** Pro: simplest text. Con: overstates what the minimal check proves, as shown above.

*Why A:* it keeps the cheapest check available and makes its weaker promise visible in its output (drivers 1 and 5); B is the same scheme with the first level removed, and can be chosen later without changing any file format.

**Triggers for A** (each reopens D2): a second person gets the right to sign, or the first country adapter is accepted under gate (b) of issue #120; a regular sync runs again, so that a frozen manifest hides real supersessions; the independent run of issue #106 cannot verify the signatures with the documented commands alone; a published Sigstore bundle stops verifying; any loss or suspected compromise of a key.

*Why E:* it is the only option that needs two independent failures for a forged manifest to pass a reader who checks both signatures, while the minimal check stays as simple and offline as C (drivers 1, 2, 4). A is not rejected but deferred: its strengths need a second signer and a live sync to mean anything, while its costs fall on one maintainer and on every reader now (driver 3).

### D3. Maintainer signature format, key custody and rotation

Applies to C in D2.

- **A (chosen). OpenSSH signatures** (`ssh-keygen -Y sign -n <namespace>`), with a committed, itself signed `allowed_signers` file carrying `namespaces=`, `valid-after=` and `valid-before=` (UTC, `Z` suffix) per key.
  - Pro: no extra install where OpenSSH is present; the namespace stops a manifest signature from being replayed as any other signature; rotation is one closed line and one new line; the same key signs the git tag.
  - Con: validity intervals and `-O verify-time` need OpenSSH 8.7 or later (released 2021-08-20, *Prior art*), which the procedure names as its minimum; `verify-time` takes only the compact form (`YYYYMMDDHHMMSSZ` here), so the procedure converts every time it passes; OpenSSH has no thresholds.
- *B (not chosen).* **minisign.** Pro: small, Ed25519, a signed trusted comment that can carry `sequence`. Con: a separate install for every reader; no rotation mechanism, so a keys file and its chain would be our own convention.
- *C (not chosen).* **OpenPGP.** Pro: widely known. Con: a large tool and format for one detached signature; key servers and web-of-trust add nothing a stranger can check offline.

**Custody and rotation, with A.**

- The signing key and a **backup key** are generated together and kept offline and apart; both are listed in `allowed_signers`.
- **The keys file is a chain.** A new version is accepted only if it is signed by a key valid in the previous version: TUF's root-chaining rule applied to one file. A reader pins the first keys file it trusts, obtained out of band, never from the mirror being checked. How a new version is signed, and what a reader does with two competing successors, is sub-decision D3.1.
- The first key's fingerprint is published through several channels: the signed keys file in the repository, `README.md`, `SECURITY.md`, the release notes (a convenience copy only, since notes stay editable, D4), and the GitHub account's published SSH signing keys.
- **Rotation** closes the old line with `valid-before` and adds the new one with `valid-after`; **compromise** closes the old line at the date of compromise.

*Why A:* readers already have the tool, and validity windows plus `verify-time` are what makes E's back-dating argument work.

#### Sub-decision D3.1: the keys-file chain after a compromise

Signed by the maintainer key alone, the chain accepts a successor signed by a stolen key: the thief can close the legitimate key and add their own. After a compromise two successors can then both be "legitimate" by the chaining rule, one from the thief and one from the maintainer's backup key, and a reader has no rule for choosing.

- **A (chosen). The keys file is signed like a manifest, with its own sequence.** Each version carries its own `sequence` (one more than the previous) and the sha256 of the previous version; the maintainer key (or the backup key) signs it, and the release workflow adds a Sigstore signature after checking the maintainer's, as in D2 E. The reader remembers the highest keys-file `sequence` it accepted and refuses a lower one; two different validly signed versions with the same `sequence` are a fork, which the reader refuses and reports. Recovery from a fork, or from the loss of both keys, is a new pin obtained out of band through the channels above, never through the mirror. Pro: a stolen maintainer key alone cannot rotate the keys for a reader who checks both signatures; a fork is detected instead of resolved by chance. Con: a keys-file change needs the workflow and Sigstore; a reader at the first level of D2.1 still gets C's guarantees only.
- *B (not chosen).* **Maintainer key only, as first drafted, with recovery by re-pinning.** Pro: offline, no third party. Con: a stolen key rotates the legitimate key out, and two successors cannot be told apart.
- *C (not chosen).* **Both offline keys required for a keys-file change** (the signing key and the backup key, two of two). Pro: offline; one stolen key cannot rotate. Con: losing either key blocks every rotation until an out-of-band re-pin; the two keys are kept by one person, so the protection depends on keeping them apart.

*Why A:* it gives the keys file the same two-failure property E gives the manifest and the same rollback rule, and it turns the ambiguous case into a refusal (drivers 2 and 5). C can be added on top later without a format change.

### D4. How the manifest attaches to a tagged release

- **A (chosen). Release assets of a signed tag.** The files (D11) are uploaded to the GitHub release of an SSH-signed tag whose message carries `sequence` and the sha256 of the signed header; the release notes repeat both for convenience only: under immutable releases "only the assets and tag are locked" and the notes stay editable (*Prior art*), so the notes are never a source of either value. Immutable releases are turned on for the repository, as a convenience that is not part of the trust policy.
  - Pro: one place a stranger already knows; the tag names the generator's commit; mirrors copy static files and need nothing else (transport-neutral).
  - Con: each file must stay under 2 GiB and a release holds at most 1000 assets (*Prior art*), so records are split into several files from the start; trust still never rests on GitHub, only on the signatures.
- *B (not chosen).* **Commit the manifest into this repository.** Pro: history and diff for free. Con: the corpus manifest grows with the corpus and would bloat every clone; the commit hooks and `.gitattributes` would touch files whose bytes must not change; a generated artifact in the source tree.
- *C (not chosen).* **A separate host or data repository, named from the tag.** Pro: no size limits. Con: one more place to trust and keep alive; the link from the tag can rot.

**What the manifest names.** The header names the snapshot it describes (the backup file name and sha256 when a backup is published, otherwise `not_published`, with the measurement date) and the generator's `id@version` and commit. Its records are checkable against the official source whether or not a backup is public.

*Why A:* the simplest attachment that keeps the signed object and its release together, with no new host.

### D5. Canonical hash and native signatures

- **A (chosen). sha256 is the one hash; a native signature is carried by reference.** Every hash in the manifest is sha256, lowercase hex: of official bytes as received, of derived text after the canonical bytes rule, of every records file, of the header and of the keys file. A detached `.sig` is its own `source_artifact` record (its sha256, exact request URI, `retrieved_at`), and the content record carries the signature checks made against it (D6, D7). The manifest itself is never signed with GOST algorithms.
  - Pro: no schema change; one algorithm a stranger can compute anywhere; the native signature can be fetched and re-checked from its own record.
  - Con: a reader who wants to compare the PDF with its native digest must parse the CMS signature (as `verify.py` must anyway to check it).
- *B (not chosen for v0).* **A plus `native_digests`** (the Streebog-256 of the content bytes as computed at capture, with its algorithm OID). Pro: a reader with a GOST hash tool can compare without parsing CMS; the publisher's own algorithm sits next to ours. Con: needs a new column, because the capture tool computes this digest and discards it (*Context*); it adds nothing the signature check does not already establish.
- *C (not chosen).* **Algorithm-agile hashes with none canonical** (several digests, the reader picks). Pro: future-proof. Con: two readers can check different things and both say "match"; the canonical bytes rule and ADR 0001 already fix sha256.

*Why A:* sha256 is already fixed by the schema; B is an additive minor version (D11) once a reader needs it.

### D6. Record granularity and identity

- **A (chosen). One record per stored object, two kinds.** `source_artifact`: one per `source_artifacts` row, with the signature checks made over it embedded as a list (one per verifier version). `derived_text`: one per derived output with provenance (today a `document_content` row), pointing at its input `source_artifact` record.
  - Pro: maps one-to-one onto ADR 0001's tables; a replaced file is simply a second record; `verify.py` samples records and fetches each `source_uri` directly; the state is per object, as SCOPE defines it.
  - Con: a document's PDF, signature and text are three records joined by reference.
- *B (not chosen).* **One record per document, everything nested.** Pro: one read per document. Con: a document with replaced files or several sources nests lists of lists; the record key of ADR 0002 is per source, not per act (`docs/adr/0002-source-adapter-contract-v0.md:233`); an artifact not yet linked to a document has no place.
- *C (not chosen).* **Fully normalised: artifact, signature check and derived text as three kinds.** Pro: exactly the database. Con: a check is meaningless without its content artifact, so a third kind adds joins without adding a claim.

**Identity, with A.** Each record carries the record key of ADR 0002 (country, `source_id`, `source_doc_id`) and a `record_id` computed from its natural key, never a database UUID, which means nothing outside our database:

- for a source artifact, the unique key of ADR 0001: `source_uri`, `artifact_type`, `source_sha256`;
- for derived text, the record key of ADR 0002 (country, `source_id`, `source_doc_id`), the identifier of the unit for a text of one unit (an article, for example; null for a whole-document text), the input record (null when there is none), `extractor_id@version` and `derived_sha256`. Without the record key and the unit, two different repealed articles with no input artifact (heuristic) and the same `derived_sha256` would get the same `record_id`.

Every reference between records in the manifest (the input of a derived text, `superseded_by`, the signature artifact of a check, D7) is a `record_id`; the generator translates the database UUIDs.

Retrieval attempts are not exported as records in v0; a 404 for a signature is visible as a check with `signature_served = false`. What the manifest says about failed retrievals is sub-decision D6.1.

*Why A:* it is the shape the claims already have, and the one `verify.py` samples.

#### Sub-decision D6.1: failed retrievals in v0

A source artifact exists only for a complete download (`docker/postgres/migrations/013_source_provenance.sql:80`); an attempt that failed is a `source_retrievals` row only, with `http_status` or `error` and no `artifact_id` (`:115-131`). A document whose PDF never downloaded completely is therefore absent from a v0 manifest built from records alone: "failed" looks the same as "never tried", while driver 5 keeps them apart.

- **A (chosen). Counters in the signed header.** Per `artifact_type`: the number of documents attempted, the number with a complete artifact, and the number with attempts but no complete artifact, split by the outcome of the last attempt (an HTTP status, or an error); the header states that per-document failures are not exported in v0. Pro: "failed" is distinct from "not tried" at corpus level; no per-document data, no new record kind; cheap to generate. Con: a reader cannot tell which documents failed or re-try them from the manifest; the counts are ours and cannot be re-checked against the source.
- *B (not chosen for v0).* **A third record kind for a document with failed attempts and no complete artifact** (record key, `artifact_type`, the exact request URI, the last `attempted_at` and outcome). Pro: per document, and a reader can re-try the URI. Con: a new record kind and schema; failures change from run to run, which makes manifests noisier; more to keep reproducible.
- *C (not chosen).* **Only an explicit statement in the header and the procedure that v0 does not cover failed retrievals.** Pro: no work, and honest. Con: the three answers of driver 5 collapse into two at manifest level.

*Why A:* it keeps "failed" visible at the level where SCOPE reports shares, at the cost of a few header fields, and leaves B as an additive schema version (D11) when `verify.py` or `get-law` (issues #106, #107) needs a per-document answer.

### D7. Record fields, explicit "not measured", and who fills them

- **A (chosen). Every key is present in every record; a value not measured is `null`, or the enum value `not_measured` for a status; the schema forbids any key it does not list.** Pro: "not measured" is visible in every record, as issue #107 asks for `get-law`; the closed key list is also the personal-data allowlist (D12). Con: records are longer, and adding a field needs a schema version (D11).
- *B (not chosen).* **Optional fields, omitted when unknown.** Pro: shorter. Con: an absent key reads as "not applicable" or "forgotten" as easily as "not measured".

The fields, with where today's schema holds each value and who fills it. "Fetch", "pipeline" and "adapter" are the layers of ADR 0002 D7 (`docs/adr/0002-source-adapter-contract-v0.md:252`); "generator" is the manifest generator (D13).

| # | Field (issue #105 group) | Record | Held today | Filled by |
|---|---|---|---|---|
| 1 | `source_uri` (exact request form), `artifact_type` | source | `013_source_provenance.sql:43`, `:40-42` | fetch; adapter chooses the URI form and type |
| 1a | `final_uri`, `redirect_chain` (D8), from the retrieval that produced the artifact | source | nowhere; `source_artifacts` columns after F1 | fetch |
| 2 | `retrieved_at`, `http_status`, `content_type`, `content_length` | source | `013_source_provenance.sql:44-48` | fetch |
| 3 | `source_sha256`, `source_bytes_len` | source | `013_source_provenance.sql:49-52` | fetch |
| 3 | `derived_sha256` (separate from 3 above) | derived | `013_source_provenance.sql:242-244` | pipeline |
| 4 | `extractor` (`extractor_id@version`), `normalization_profile` | derived | `013_source_provenance.sql:235-236`, `:238` | pipeline |
| 5 | `version_key`, `version_key_source` (D9) | both | nowhere | adapter |
| 6 | `canonical_bytes_rule` | derived | `013_source_provenance.sql:237` | pipeline |
| 7 | `supersession` (D9) | both | nowhere | adapter |
| 7a | `superseded_by` (the source replaced the bytes): the `record_id` of the replacing source artifact record, never a database UUID; null when none | source | `013_source_provenance.sql:55-57` | fetch; the generator translates the UUID |
| 8 | `coverage` (D10) | derived | nowhere | units extracted: pipeline; units declared and the method: adapter |
| | `artifact_state` (anchored available or signed, reproducible, heuristic with its reason) | both | nowhere; derived | generator, by the rule of ADR 0002 D8 |
| | signature checks: `signature_served`, `content_bound`, `reason`, `chain_validation`, `signer_authority`, verifier `id@version`, `verified_at` | source | `013_source_provenance.sql:162-200`; `014_signature_check_reason.sql:31` | verifier |
| | per check, `signature_artifact_record_id`: the `record_id` of the `.sig` record the check read, so that a check stays attached to the right `.sig` when the `.sig` is replaced; null when no signature was served | source | `signature_artifact_id` (`013_source_provenance.sql:166-167`), a UUID the generator translates | verifier |
| | per check, `digest_algorithm`, `signature_algorithm` (OIDs read from the `SignerInfo` of the signature, not from the certificate) | source | no column of their own: two top-level keys of the JSONB `signer_observed` (`docker/postgres/init.sql:557-595`, column `:573`; written by `scripts/tools/provenance/verify_sig.py:403-404`). The generator reads only these two keys, never `certificate` or any other key, and writes null for both when `signer_observed` is NULL | verifier |
| | `stability`: `as_published` (the source does not re-serialise these bytes) or `snapshot_at_retrieval` | source | nowhere | adapter, per source and artifact type |
| | record key (country, `source_id`, `source_doc_id`) | both | `source_doc_id` as `documents.eo_number` (`docker/postgres/init.sql:86`) through `document_id` (`013_source_provenance.sql:39`); country and `source_id` nowhere (issue #110) | adapter |
| | unit identifier (D6), for a derived text of one unit; null for a whole-document text | derived | nowhere: `document_content` holds one text per document (`docker/postgres/init.sql:124-132`) | pipeline |

`text_hash` is never exported (`docs/GLOSSARY.md:69`). `raw_bytes` and `bytes_uri` are never exported (D12). `stability` is what issue #106 needs to count only bytes that should be immutable against its match rate. `artifact_state` is carried so a reader sees it, and `verify.py` re-derives it from the other fields; a difference is a discrepancy.

**The split of ADR 0002 D7 is confirmed** with two additions: the fetch layer also fills `final_uri` and `redirect_chain` (D8), and coverage is filled in two halves (the pipeline counts what it extracted; the adapter states what the source declares and how it was read). The generator fills no field of its own except `record_id`, the derived `artifact_state`, and the references between records (`superseded_by`, `signature_artifact_record_id`, the input of a derived text), which it translates from database UUIDs into `record_id`s.

*Why A:* it is the "never omit the line" rule of issue #107 applied to the file format, and it makes D12 a schema property.

### D8. Final URI and redirect chain

- **A (chosen). Follow redirects and record them.** The fetch layer reads the redirect history and the final URL of each response; `source_retrievals` gets nullable `final_uri` and `redirect_chain` (each hop: status and `Location` as sent) for every attempt, and `source_artifacts` gets both too, written once, with `retrieved_at`, from the retrieval that produced the artifact. `source_uri` stays the exact request form, as the anchored claim requires. With no redirect, `final_uri` equals `source_uri` and the chain is empty. Rows captured before the migration keep NULL: *not measured*, because the existing capture followed redirects without recording them.
  - Pro: one migration of nullable columns; `requests` already exposes `history` and `url`; C9 of ADR 0002 becomes checkable (`docs/adr/0002-source-adapter-contract-v0.md:289`).
  - Con: the chain is stored as a list, not as rows.
- *B (not chosen).* **Do not follow; each hop is its own retrieval** (`allow_redirects=False`), with the `Location` recorded and a link to the hop that caused it. Pro: every hop is an attempt in its own right. Con: a self-referencing link column, and an adapter re-implements redirect handling.
- *C (not chosen).* **Refuse every redirect** (a redirect is a failed attempt). Pro: no new column. Con: blocks legislation.gov.uk's dated requests, which redirect by design (`docs/adr/0002-source-adapter-contract-v0.md:44`).

**Where the record's chain comes from.** The manifest record of a source artifact reads `final_uri` and `redirect_chain` from the `source_artifacts` row, as it reads every other field (D6 A maps one record to one row), not from `source_retrievals`. The alternative, a generator rule reading the first retrieval of the artifact (`WHERE artifact_id = … ORDER BY attempted_at ASC LIMIT 1`), was considered and not chosen: it assumes that the earliest attempt linked to the artifact is the one whose time is `retrieved_at`, which no constraint enforces, while the schema already keeps the anchored claim on the artifact row and never changes it after a later identical retrieval (`docker/postgres/migrations/013_source_provenance.sql:89-90`). The cost is that the first retrieval's values are stored twice.

*Why A:* the least machinery that makes a substituted version visible; the migration belongs with issue #110 or the first writer that needs it (F1).

### D9. `version_key`, `version_key_source` and `supersession`

With this ADR these definitions leave `docs/GLOSSARY.md` §4 for §2, owned by this ADR.

**`version_key` and `version_key_source`.**

- **A (chosen). A typed value read from the source, and where it was read.** `version_key` is `{kind, value}` with `kind` in `date`, `datetime` or `identifier`, the value exactly as the source states it; `version_key_source` names where: a response header (by name), the final URI (D8), or the body (with a locator). Two more values: `not_applicable` for an artifact type the source does not version (an as-published PDF and its `.sig`: the publication is the version), and `not_measured`.
  - Pro: catches both UK failures of issue #105 (a different version date served; two conflicting date fields in one file) because the key and its place are recorded; Russia, which declares no `official_pit` (`docs/adr/0002-source-adapter-contract-v0.md:311`), gets `not_applicable` honestly.
  - Con: a locator format per source.
- *B (not chosen).* **A date only.** Pro: simple. Con: sources that version by identifier, and the place the date was read, are lost.
- *C (not chosen, and forbidden).* **The requested date as a fallback.** Contradicts ADR 0002 (`docs/adr/0002-source-adapter-contract-v0.md:164`); listed so it is not reinvented.

**`supersession`.**

- **A (chosen). A status with its evidence**: `current`, `superseded` or `not_measured`; for `superseded`, the newer version's `version_key`, the URI it was observed at and `observed_at`. Pro: a reader sees a superseded record as superseded; the UK test of issue #105 found 8 of 50 records already superseded but looking current, because those records had no field to say so (issue #105, table row 7); the observation is dated, like every claim. Con: "current" is only true as of `observed_at`.
- *B (not chosen).* **A boolean.** Con: cannot say "not measured", and carries no evidence.
- *C (not chosen).* **Leave it out of v0.** Con: issue #105 field 7 stays unmet, and `verify.py` cannot report `superseded` (issue #106).

*Why A for both:* they keep the served version and the requested one apart, which is ADR 0002's rule, and every value carries its frame.

### D10. *Verification coverage*, for SCOPE

The definition is decided here: with this ADR *verification coverage* leaves `docs/GLOSSARY.md` §4 for §2, owned by this ADR. The corpus-level report it defines lands in `docs/SCOPE.md` in the implementation pull request (F7).

- **A (chosen). Per derived-text record: `unit`, `units_extracted`, `units_declared`, `declared_by`.** `declared_by` is `source` (with the locator of the count in the official artifact), a second method (`method_id@version`, never presented as the source's count), or `not_measured`, in which case `units_declared` is null. Coverage is reported as the two numbers, never as a ratio alone, and more units extracted than declared is reported, not capped. At corpus level, SCOPE reports the number of records in each `declared_by` class and, among measured records, the distribution of the two numbers; a mean over measured records never stands without the count of unmeasured ones. A derived text that is not the text of the act at all, such as the annotation and heading layer that today's `document_content` rows hold (`docs/SCOPE.md:16`, `:70`), gets `units_extracted: null`, never `0`, `units_declared: null` and `declared_by: not_applicable`, and SCOPE counts these records as their own class; whether a text extracts units is declared by its extractor (`extractor_id@version`), never guessed from the length of the text.
  - Pro: catches the UK loss (front-matter counts that look right, text that does not); re-measurable from the manifest alone; follows ADR 0002 D11.
  - Con: the unit is national (article, section, paragraph), so cross-country totals are not comparable.
- *B (not chosen).* **One ratio per record.** Con: hides whether the denominator came from the source or from us; a ratio of 1.0 over a wrong denominator looks perfect.
- *C (not chosen).* **Corpus level only.** Con: a single lost act disappears in the total.

*Why A:* it is the only form that keeps its frame (driver 5). It also keeps the word for this one meaning: the share of the corpus that is anchored is a different measurement and is not called coverage.

### D11. File format, schema and versioning

- **A (chosen). JSON Schema 2020-12; a small signed header (`manifest.json`) and records in JSON Lines files.** The header lists every records file with its sha256, length and record count, so one signature covers all of them. Each line is the RFC 8785 form of one record, UTF-8 without BOM, LF after every line, sorted by record key, then kind, `artifact_type`, `retrieved_at` and hash, with `record_id` as the last tie-breaker (a derived text has no `artifact_type` and no `retrieved_at`, and the order must never depend on the database's). The schema allows ASCII keys only and integers only (absolute value below 2^53, no floats), so that Python's `json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`, encoded as strict UTF-8, is expected to equal the RFC 8785 form of these records. `ensure_ascii=False` is required: the default `True` writes Cyrillic as `\uXXXX` escapes, which RFC 8785 §3.2.2.2 forbids. An equivalence test pins this rather than assuming it, including the error case of §3.2.2.2: a string with a lone surrogate must make the generator refuse. `json.dumps` does not refuse it by itself; the strict UTF-8 encoding does (`UnicodeEncodeError`, observed with Python 3.12.10 on 2026-12-19), so the test checks that the refusal happens and is not lost. The same snapshot and generator version give the same bytes. The header names its schema as `law7-manifest` with a version: a minor version adds a field, a major version removes or redefines one; every published version's schema files stay in the repository, and a reader refuses an unknown major version.
  - Pro: streams; validates line by line; a stranger reads it with any JSON tool; reproducible bytes.
  - Con: two schemas (header and record) to keep.
- *B (not chosen).* **One JSON document.** Pro: one file. Con: must be loaded whole; one file runs into the release file size limit as the corpus grows.
- *C (not chosen).* **A binary format (CBOR, Protocol Buffers).** Pro: compact. Con: a stranger needs a decoder; canonical forms differ by library.
- *D (not chosen).* **A Frictionless data package with CSV.** Pro: tabular tooling. Con: nested signature checks and chains flatten badly; CSV has no single canonical byte form.

The signature covers the bytes as published, so canonical JSON is needed for reproducibility, not for the signature.

**Reader rule for schema versions** (a refinement the maintainer decided on 2026-12-19; it replaces the last clause of A). A reader validates a manifest against the schema of the exact version named in its header. If the reader does not have that version, a newer minor version included, it refuses with a named error (for example `schema_version_unknown: 0.1, have 0.0`) and never skips unknown keys silently: D7 forbids keys the schema does not list, and D12 relies on that to keep certificate fields out. This closes the gap between D6.1 (a new failure class is a minor version), D7 and D11. The consequence: an older verifier cannot read a newer manifest until it is updated.

*Why A:* driver 7, and it is what issue #105 step 2 suggests.

### D12. Personal data in the manifest

The manifest is a public, signed, mirrored file: once released, it cannot be recalled.

- **A (chosen). No certificate field at all.** A signature check in the manifest carries its statuses, its reason, the verifier `id@version`, `verified_at`, and the digest and signature algorithm identifiers read from the signature's `SignerInfo`, not from the certificate (the two top-level keys of `signer_observed`, D7). Nothing else of `signer_observed` is exported, not its `certificate` object, its other allowlisted fields or `cert_sha256`.
  - Pro: nothing about a signer can leak; the manifest does not become a public index of officials; a reader who needs the signer reads it from the official `.sig`, fetched from its own record.
  - Con: a reader cannot see from the manifest alone which body signed a document.
- *B (not chosen).* **The allowlisted `signer_observed`, as stored.** Pro: organisation and issuer visible without fetching. Con: subject fields (organisation, unit, region, a legal-entity number) still describe the signer's post; the allowlist was written for a database that is not published in full, not for a mirrored file.
- *C (not chosen).* **Issuer fields and the certificate's serial number and `cert_sha256` only.** Pro: shows the certification authority. Con: a serial number or certificate hash is a stable identifier of a certificate that names a person.

**Guards, with A.** The record schema lists every allowed key (D7), so an extra key fails validation; `raw_bytes` and `bytes_uri` are never exported; the release procedure runs `scripts/tools/git-hooks/checks.py text` over the files before signing (`CONTRIBUTING.md:159`); schema tests use synthetic records only. The Sigstore signature of D2 is made with the workflow identity only, because a personal account would put an e-mail address into a log whose entries are never removed (*Prior art*).

*Why A:* driver 6, with no loss a reader cannot recover from the official source.

### D13. Generator and the signed sample manifest

**Generator.** A script with its own `id@version` that reads a database snapshot and writes the files of D11. It reads only: the database comes only from `--database`, as for the capture tool (`docs/SCOPE.md:163`); it writes nothing to it. It validates every record against the schema and refuses to write on any failure; a determinism test runs it twice on the same fixtures and compares bytes.

**Sample.** Issue #105 asks for a small signed sample built from documents captured by issue #104.

- *A (not chosen).* **Wait for the full 10,000-document sample.** Pro: the sample is the measured one. Con: blocks issue #106 for as long as the capture runs.
- **B (chosen). A sample manifest from documents already captured, built from a scratch copy**, its header marked `scope: sample` and the selection rule stated (for example the first documents of the capture order of `docs/SCOPE.md:175`). Pro: unblocks issue #106 and tests the whole procedure early; its records are real and checkable against the portal. Con: a sample is not a measurement of shares; SCOPE must not cite it as one.
- *C (not chosen).* **Synthetic records only.** Pro: no data needed. Con: nothing to check against the official source; fit for tests, never for the release.

*Why B:* it exercises signing, release and `verify.py` end to end on real, re-checkable records; C stays the fixture set of the schema tests.

## Decision

The maintainer accepted, on 2026-12-19, the option marked *chosen* for every point D1-D13 and option A of each sub-decision D2.1, D3.1 and D6.1, with the refinements below. Together they are manifest v0 and its signing scheme.

| Decision | Chosen option |
|---|---|
| D1 One file or two | A, one file |
| D2 Signing mechanism | E, a maintainer key and a Sigstore CI signature, both required, with the two signers separated; TUF later on its triggers |
| D2.1 What the minimal check promises | A, two named levels: maintainer signature only (C's guarantees) and both signatures (E's); the level on every result line |
| D3 Signature format, custody | A, OpenSSH 8.7 or later, a signed `allowed_signers` chain, an offline backup key |
| D3.1 Keys-file chain after a compromise | A, keys file signed by both paths, with its own `sequence`, checked against the previous version; a fork is refused |
| D4 Release attachment | A, assets of a signed tag, sha256 and `sequence` in the tag; the notes repeat them, unprotected |
| D5 Canonical hash, native signatures | A, sha256 only; the native `.sig` by reference |
| D6 Granularity | A, `source_artifact` (checks embedded) and `derived_text`; references are `record_id`s |
| D6.1 Failed retrievals in v0 | A, per-type counters in the signed header, by a closed set of failure classes |
| D7 Fields | A, every key present, `not_measured` explicit; ADR 0002 D7 split confirmed with two additions |
| D8 Redirects | A, record `final_uri` and `redirect_chain`, on the artifact row too |
| D9 Version key, supersession | A and A |
| D10 Verification coverage | A, two numbers and their source, per record |
| D11 Format, schema | A, JSON Schema 2020-12, header plus JSON Lines; a reader validates against the exact schema version named in the header and refuses one it does not have, a newer minor version included |
| D12 Personal data | A, no certificate field |
| D13 Sample | B, from captured documents, marked as a sample |

**D1. One file.** Manifest v0 and its signing are one ADR. A later change to either half supersedes this file as a whole; if a split is ever wanted, the line is signing (D2-D5) and records (D6-D13).

**D2. A maintainer key and a Sigstore signature from CI, both required; TUF later.** The maintainer signs the manifest offline with an OpenSSH key (D3). A release workflow then checks that signature and the hash in the signed tag (D4), refuses on any mismatch, and adds a keyless Sigstore signature over the same file with its workflow identity, never a personal account (D12). The two signers are separated as stated under D2: the signing job references a deployment environment limited to the release tag pattern and with a required reviewer, approved from the GitHub account under a second factor that is not kept on the device holding the signing key, and the signing key lives where no GitHub credential lives. Which signatures are required is fixed in `verify.py` and the documented procedure, never in the manifest. The signed header carries `sequence` and `previous_manifest_sha256` (null only for the first manifest); `verify.py` remembers the highest `sequence` it accepted and refuses a lower one, and online it warns when a newer signed tag exists. Freeze is not covered for an offline reader, and the procedure says so. TUF (option A) is not rejected but deferred: any trigger listed under D2 reopens this point, and a later ADR adopts TUF.

**D2.1. Two named levels, printed on every result line.** The procedure and `verify.py` name two levels. *Maintainer signature* gives the guarantees of C: a tampered mirror is caught, rollback is caught against a remembered `sequence`, a stolen maintainer key is not answered, and the time used is the signer's own claim. *Both signatures* gives the guarantees of E, with the time for `-O verify-time=` taken only from the Sigstore bundle and converted to `YYYYMMDDHHMMSSZ`. `verify.py` prints the level on every result line, not once per run, so that no line read on its own can pass for the stronger claim. Option B can still be chosen later without changing any file format.

**D3. OpenSSH signatures, a signed `allowed_signers` chain, an offline backup key.** Signatures are made with `ssh-keygen -Y sign -n <namespace>`; the procedure names OpenSSH 8.7 as its minimum and converts every time it passes to `YYYYMMDDHHMMSSZ`. A signing key and a backup key are generated together, kept offline and apart, and both listed in `allowed_signers`, each with `namespaces=`, `valid-after=` and `valid-before=` in UTC with the `Z` suffix. Rotation closes the old line with `valid-before` and adds the new one with `valid-after`; a compromise closes the old line at the date of compromise. The first key's fingerprint is published through the channels listed under D3, the release notes being a convenience copy only. Whether `-O verify-time` behaves correctly on OpenSSH 8.7 and 8.8, before the 8.9 fix to its argument parsing (*Prior art*), is not measured (*Still open*); F3 checks it before the procedure is published.

**D3.1. The keys file is signed like a manifest, with its own `sequence`.** Each version of the keys file carries its own `sequence` (one more than the previous) and the sha256 of the previous version. The maintainer key or the backup key signs it, and the release workflow adds a Sigstore signature after checking the maintainer's. **The workflow checks that maintainer signature against the previous version of the keys file, never against the version being signed**: a version that adds a key and is signed by that key would otherwise vouch for itself, and the check would be circular. A reader applies the same rule: a new version is accepted only when it is signed by a key valid in the previous version it already trusts. The reader remembers the highest keys-file `sequence` it accepted and refuses a lower one; two different validly signed versions with the same `sequence` are a fork, which the reader refuses and reports. Recovery from a fork, or from the loss of both keys, is a new pin obtained out of band through the channels of D3, never through the mirror. Option C (both offline keys for a change) can be added on top later without a format change.

**D4. Release assets of a signed tag.** The manifest files are uploaded to the GitHub release of an SSH-signed tag whose message carries `sequence` and the sha256 of the signed header. The release notes repeat both for convenience and are never a source of either; immutable releases are turned on as a convenience outside the trust policy. Records are split into several files from the start, to stay within the release limits (*Prior art*). The header names the snapshot it describes (the backup file name and sha256 when a backup is published, otherwise `not_published`, with the measurement date) and the generator's `id@version` and commit.

**D5. sha256 only; a native signature by reference.** Every hash in the manifest is sha256, lowercase hex. A detached `.sig` is its own `source_artifact` record, and the content record carries the signature checks made against it. The manifest itself is never signed with GOST algorithms. `native_digests` (option B) can come later as an additive minor version (D11).

**D6. Two record kinds; references are `record_id`s.** `source_artifact`: one record per `source_artifacts` row, with the signature checks made over it embedded, one per verifier version. `derived_text`: one record per derived output with provenance, pointing at its input `source_artifact` record. Each record carries the record key of ADR 0002 and a `record_id` computed from its natural key as listed under D6, never a database UUID; every reference between records is a `record_id`, translated by the generator. Retrieval attempts are not exported as records in v0.

**D6.1. Failure counters in the signed header, by a closed set of classes.** Per `artifact_type`, the header counts the documents attempted, those with a complete artifact, and those with attempts but no complete artifact, the last split by the failure class of the last attempt. The classes are a closed set; the counters never key on the free text of `source_retrievals.error`, which holds messages such as `not_a_pdf: content-type …`, `truncated: received … of … bytes`, `timeout after … bytes: …`, or an exception name with its message (`scripts/tools/provenance/capture_sample.py:548`, `:552`, `:568`, `:570`). The failure paths of `law7.capture_sample@0.1.2` give the set; its `--refetch-not-bound` mode fetches through the same `capture_document` (`scripts/tools/provenance/capture_sample.py:1495-1497`) and writes no `error` of its own, so it adds no class:

- `http_status`: an answer other than HTTP 200, with no error (`scripts/tools/provenance/capture_sample.py:512-514`), counted per status code; a 404 is "not served";
- `not_a_pdf`: a 200 whose body is not the artifact asked for (`:548`);
- `truncated`: fewer bytes than the declared length (`:552`);
- `timeout` (`:568`);
- `request_error`: any other exception of the HTTP client (`:570`), whose name and message are not exported;
- `content_changed`: a re-fetched PDF whose sha256 is not the recorded one (`:1389`).

A failed attempt that fits no class makes the generator refuse, not count it under a catch-all; a new class is a minor schema version (D11). The header states that per-document failures are not exported in v0. The names of the counters, and whether the class is stored in its own column or read from the fixed prefix of `error`, are fixed in the implementation (*Still open*). Rows of the `request_error` path have no fixed prefix: their text starts with the exception's class name (`f"{type(exc).__name__} after …"`, `scripts/tools/provenance/capture_sample.py:570`), so a generator that reads the class from `source_retrievals.error` without a column of its own needs an explicit list of the `requests.RequestException` subclass names, or real rows of the sample would make it refuse.

**D7. Every key present, "not measured" explicit.** Every key is present in every record; a value not measured is `null`, or `not_measured` for a status; the schema forbids any key it does not list. The fields are those of the table under D7. The split of ADR 0002 D7 is confirmed, with two additions: the fetch layer also fills `final_uri` and `redirect_chain` (D8), and coverage is filled in two halves, the units extracted by the pipeline and the units declared, with the method, by the adapter. The generator fills only `record_id`, the derived `artifact_state` and the references between records. `text_hash`, `raw_bytes` and `bytes_uri` are never exported.

**D8. Redirects are followed and recorded.** The fetch layer reads the redirect history and the final URL of each response. `source_retrievals` gets nullable `final_uri` and `redirect_chain` (each hop: status and `Location` as sent) for every attempt; `source_artifacts` gets both too, written once, with `retrieved_at`, from the retrieval that produced the artifact, and the manifest record reads them from the artifact row. `source_uri` stays the exact request form. Rows captured before the migration keep NULL, which reads as *not measured*. This is the column ADR 0002 left open (`docs/adr/0002-source-adapter-contract-v0.md:273`).

**D9. A typed `version_key` with its source; `supersession` with its evidence.** `version_key` is `{kind, value}`, `kind` being `date`, `datetime` or `identifier`, with the value exactly as the source states it; `version_key_source` names where it was read: a response header (by name), the final URI, or the body (with a locator). `version_key` is `not_applicable` for an artifact type the source does not version (an as-published PDF and its `.sig`) and `not_measured` when it was not read; the requested date is never a fallback. `supersession` is `current`, `superseded` or `not_measured`; `superseded` carries the newer version's `version_key`, the URI it was observed at and `observed_at`, and `current` holds only as of its observation.

**D10. Two numbers and their source, per record.** Each derived-text record carries `unit`, `units_extracted`, `units_declared` and `declared_by` (`source` with the locator of the count, a declared second method `method_id@version`, `not_measured`, or `not_applicable` for a text that is not the text of the act), as written under D10. Coverage is reported as the two numbers, never as a ratio alone. The corpus-level report, in the classes of `declared_by`, lands in `docs/SCOPE.md` with the implementation (F7).

**D11. JSON Schema 2020-12; a signed header and JSON Lines records.** `manifest.json` lists every records file with its sha256, length and record count; each line of a records file is the RFC 8785 form of one record, in the order given under D11. The schema allows ASCII keys and integers only, so that the Python serialisation given under D11 is expected to equal the RFC 8785 form, and an equivalence test pins it, lone surrogate included. The header names its schema `law7-manifest` with a version: a minor version adds a field, and a major version removes or redefines one. A reader validates a manifest against the schema of the exact version named in its header; if it does not have that version, a newer minor version included, it refuses with a named error (for example `schema_version_unknown: 0.1, have 0.0`) and never skips unknown keys silently, because D7 forbids unknown keys and D12 relies on that to keep certificate fields out. So an older verifier cannot read a newer manifest until it is updated.

**D12. No certificate field.** A signature check in the manifest carries its statuses, its reason, the verifier `id@version`, `verified_at`, and the two algorithm identifiers read from the signature's `SignerInfo`; nothing else of `signer_observed` is exported. The guards listed under D12 apply to every release.

**D13. A read-only generator; a sample from captured documents.** The generator has its own `id@version`, reads a snapshot only through `--database`, writes nothing to it, refuses to write on any schema failure, and is tested for determinism. The first signed manifest is a sample built from documents already captured, on a scratch copy, its header marked `scope: sample` with its selection rule; SCOPE never cites it as a measurement of shares. Synthetic records stay the fixtures of the schema tests.

### Still open, and out of scope

- **Not decided here:** the file, workflow and namespace names; how the keys file carries its `sequence` (D3.1); the names of the header counters, and where the failure class of D6.1 is stored; whether `-O verify-time` works correctly on OpenSSH 8.7 and 8.8 (D3); whether `verify.py` checks the Sigstore bundle with sigstore-python or cosign (issue #106); the locator format of `version_key_source` per source; the name of the refusal reason before the horizon (issues #107 and #111).
- **Out of scope:** the data pack format ([issue #112](https://github.com/mikhashev/law7/issues/112)); the `get-law` provenance block (issue #107); consolidated versions (`consolidator_id@version` records wait for Stage 4); chain validation and the signer's authority, which stay `not_performed` and unjudged (`docs/SCOPE.md:87-89`); freeze protection and thresholds (D2, TUF triggers); the schema columns for country and `source_id` ([issue #110](https://github.com/mikhashev/law7/issues/110)).

### Follow-up tasks

Work that implements the decision, read at commit `24db3c1`.

| # | Task | Where |
|---|---|---|
| F1 | Migration: `final_uri` and `redirect_chain` on `source_retrievals` and on `source_artifacts` (D8), with the next free migration number. | `docker/postgres/migrations/`; issue #110 |
| F2 | The capture tool reads the redirect history and final URL instead of discarding them. | `scripts/tools/provenance/capture_sample.py:505-510` |
| F3 | Signing key, backup key, signed `allowed_signers` with its own `sequence` (D3.1), fingerprint in `README.md` and `SECURITY.md`; a procedure naming OpenSSH 8.7 or later and converting every time to `YYYYMMDDHHMMSSZ`. Before the procedure is published, `-O verify-time` is checked on OpenSSH 8.7 and 8.8, and what that shows for the minimum is recorded (*Still open*). | repository root |
| F4 | Header and record JSON Schemas, with tests: each required key missing fails, and a derived record without an extractor version fails (the two cases of issue #105 step 5); an extra key (a certificate field) fails (added by D12). | new |
| F5 | The generator (D13), its determinism test, the RFC 8785 equivalence test of D11, lone surrogate included, and the failure counters of D6.1 by their closed classes, with a test that an attempt fitting no class makes the generator refuse. | new |
| F6 | The release workflow of D2 E, refusing to sign unless the maintainer signature and the tag's hash check, its signing job behind a deployment environment with a required reviewer (D2, separation). It also signs each new keys file (D3.1), after checking the maintainer signature against the previous version of the keys file, never against the version being signed. | `.github/workflows/` |
| F7 | `docs/SCOPE.md`: the corpus-level coverage report of D10 and the three-command check procedure. | `docs/SCOPE.md` |
| F8 | The §2 row *manifest* says "text hash", which the manifest never exports; it should say derived hash. The same wording is in Stage 3 item 4. | `docs/GLOSSARY.md:71`; `docs/ROADMAP.md:50` |
| F9 | Conformance check C7 of ADR 0002 is activated against the schema. | `docs/adr/0002-source-adapter-contract-v0.md:287` |
| F10 | The signed sample manifest (D13 B) on a release, after enough captured rows exist. | issue #104 data |

## Consequences

- Easier: a stranger checks the maintainer's signature with OpenSSH alone, offline, and each records file with `sha256sum`; nothing from us is installed. That check gives the guarantees of C only (D2.1).
- Easier: for a reader who checks both signatures, neither a stolen maintainer key nor a compromised workflow alone publishes a manifest or a keys file that passes, as long as the two signers stay separated.
- Easier: mirrors need only static files; GitHub, a backup host and any mirror are interchangeable transports.
- Easier: issues #106 and #107 get fixed field names, and ADR 0002's open points are closed.
- Harder: each release needs the offline key, a signed tag, a workflow run and an approval; a Sigstore outage delays a release.
- Harder: the second check needs cosign or sigstore-python and a Sigstore trusted root obtained beforehand.
- Harder: adding a field to a record needs a schema version, and an older verifier refuses a manifest of a newer version, minor included, until it is updated (D11).
- Given up for now: freeze protection and thresholds; signer details in the manifest (D12); an SLSA build-provenance claim, since the manifest is not built in CI.

## Confirmation

Reopen this decision if any of the following is observed:

- **A D2 trigger fires** (second signer, live sync with supersessions between manifests, a failed independent run caused by the procedure, a broken Sigstore bundle, a key incident).
- **Manifest bytes are not reproducible.** Two runs of the same generator version on the same snapshot give different bytes.
- **A field the schema lacks.** `verify.py` (issue #106) or the UK pilot (issue #113) needs a field to classify a record. One case is enough.
- **Personal data in a release.** Any certificate field, signature byte or personal identifier is found in a published manifest file. One case is enough; the release is withdrawn and the guards of D12 reviewed.

## References

- [Issue #105](https://github.com/mikhashev/law7/issues/105): this ADR. [Issue #104](https://github.com/mikhashev/law7/issues/104), [issue #106](https://github.com/mikhashev/law7/issues/106), [issue #107](https://github.com/mikhashev/law7/issues/107), [issue #110](https://github.com/mikhashev/law7/issues/110), [issue #112](https://github.com/mikhashev/law7/issues/112), [issue #113](https://github.com/mikhashev/law7/issues/113), [issue #120](https://github.com/mikhashev/law7/issues/120).
- ADR [0001](0001-provenance-storage.md); ADR [0002](0002-source-adapter-contract-v0.md).
- `docs/SCOPE.md` sections 1, 1.2-1.4, 2.1 and 3.1; `docs/GLOSSARY.md`; `docs/ROADMAP.md` Stage 3; `docs/RESEARCH_SIMILAR_PROJECTS.md`.
- TUF specification 1.0.37: <https://theupdateframework.github.io/specification/latest/>
- TAF: <https://github.com/openlawlibrary/taf>; tuf-on-ci: <https://github.com/theupdateframework/tuf-on-ci>
- Sigstore: <https://docs.sigstore.dev/logging/overview/>, <https://docs.sigstore.dev/cosign/signing/overview/>; Fulcio certificate specification: <https://github.com/sigstore/fulcio/blob/main/docs/certificate-specification.md>; Rekor v2: <https://blog.sigstore.dev/rekor-v2-ga/>
- GitHub artifact attestations: <https://docs.github.com/en/actions/concepts/security/artifact-attestations>; immutable releases: <https://docs.github.com/en/code-security/supply-chain-security/understanding-your-software-supply-chain/immutable-releases>; release limits: <https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases>; deployment environments: <https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments>
- OpenSSH `ssh-keygen`: <https://man.openbsd.org/ssh-keygen>; SSH signature format: <https://raw.githubusercontent.com/openssh/openssh-portable/master/PROTOCOL.sshsig>; release notes 8.7 and 8.9: <https://www.openssh.org/txt/release-8.7>, <https://www.openssh.org/txt/release-8.9>
- minisign: <https://jedisct1.github.io/minisign/>
- requests, *Redirection and History*: <https://requests.readthedocs.io/en/latest/user/quickstart/>
- JSON Schema 2020-12: <https://json-schema.org/draft/2020-12>; JSON Lines: <https://jsonlines.org/>; RFC 8785: <https://www.rfc-editor.org/rfc/rfc8785>; RFC 7089: <https://www.rfc-editor.org/rfc/rfc7089>
