# Architecture Decision Records

An architecture decision record (ADR) states how one design question was settled: the problem, the options considered, the choice, and how we would notice that the choice was wrong. An ADR comes after an issue has stated the question and the maintainer has chosen among its options, and before the code that implements the choice (see [How the Project Thinks](../../CONTRIBUTING.md#how-the-project-thinks)).

## Index

| Number | Title | Status |
|---|---|---|
| [0001](0001-provenance-storage.md) | Store provenance as source artifacts, retrievals and signature checks | accepted |
| [0002](0002-source-adapter-contract-v0.md) | Source adapter contract v0 | accepted |
| [0003](0003-manifest-v0-and-signing.md) | Manifest v0 and how it is signed | accepted |
| [0004](0004-schema-generalisation.md) | Schema generalisation for a second country | accepted |

## Process

1. **Discuss in an issue first.** Open an [issue](https://github.com/mikhashev/law7/issues) that states the question and the options you see. Write the ADR once the discussion has settled what the options are.
2. **Open a pull request with the proposal.** Copy [TEMPLATE.md](TEMPLATE.md) to `docs/adr/NNNN-short-title.md`, keeping the placeholder `NNNN` both in the file name and in the title, and set `status: proposed`. The short title is lowercase words joined by hyphens, for example `NNNN-manifest-signing.md`. Link the issue from the *Context* section.
3. **The maintainer assigns the number at merge.** When the pull request is accepted, the maintainer replaces `NNNN` with the next free number (the highest number on `main` plus one, four digits, starting at `0001`), sets `status: accepted`, `date` and `deciders`, and adds the row to the index above. Because the number is given only at merge, two proposals open at the same time never claim the same number. A proposal that is not accepted is closed without merging and gets no number.

## Rules

- **One decision per file.** A proposal that settles two independent questions is split into two ADRs.
- **An accepted ADR is not edited.** To change a decision, write a new ADR that links back to the old one in its *Context* section. When the new one is accepted, the old one gets `status: superseded` and `superseded_by:` with the new file name, and its row in the index changes to *superseded*; those two front-matter fields are the only change made to the old file.
- **Public sources only.** *References* holds public links only; a measurement from a non-public note is cited by its date and its numbers. No session ids, internal role names, or names of the tools or assistants that helped draft the text.

## Prior art

The format follows Michael Nygard's original proposal, [Documenting Architecture Decisions](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions) (2011), and borrows the *Decision drivers* and *Confirmation* sections from [MADR](https://adr.github.io/madr/). More templates and tools are listed at [adr.github.io](https://adr.github.io/).
