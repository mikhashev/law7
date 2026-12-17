## Description

Briefly describe the changes you have made.

## Type of Change

- [ ] Bug fix (non-breaking change which fixes an issue)
- [ ] New feature (non-breaking change which adds functionality)
- [ ] Breaking change (fix or feature that would cause existing functionality to not work as expected)
- [ ] Documentation update

## Related Issue

<!-- Write "Fixes #N" to close an issue on merge, or "issue #N" / "PR #N" for a plain reference. A bare #N is refused in commit messages. -->
Fixes #

## Checklist

- [ ] My code follows the style guidelines in [CONTRIBUTING.md](https://github.com/mikhashev/law7/blob/main/CONTRIBUTING.md)
- [ ] I have performed a self-review of my own code
- [ ] I have updated relevant documentation (and verified `docs/GLOSSARY.md` with `scripts/tools/check_glossary.py` if docs changed)
- [ ] Every new project term this PR introduces has a `docs/GLOSSARY.md` entry in this PR
- [ ] If this PR changes what is true today, `docs/SCOPE.md` is updated from a measurement
- [ ] A user-visible change (tool output or input, data, migrations, setup requirements) adds an entry under *Unreleased* in [CHANGELOG.md](https://github.com/mikhashev/law7/blob/main/CHANGELOG.md), linking this PR
- [ ] Node CI gates pass (`python scripts/tools/ci/check_tsc.py` and `python scripts/tools/ci/check_vitest.py`)
- [ ] Python CI gates pass (`uv run python scripts/tools/ci/check_ruff.py` and `uv run python scripts/tools/ci/check_pytest.py`)
- [ ] Every claim in this PR description (test counts, legal citations, DB row checks) was verified directly
- [ ] I ran `python scripts/tools/text_leakcheck.py` on this PR description before posting it (`-` reads it from stdin)
- [ ] My commits went through the commit hooks (`git config core.hooksPath scripts/tools/git-hooks`), without `--no-verify`; CI runs the same checks

## Testing

Describe the tests you ran and how to reproduce them:

1.
2.
3.

## Screenshots (if applicable)

Attach screenshots to help explain your changes.
