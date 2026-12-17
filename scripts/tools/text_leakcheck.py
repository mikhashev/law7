"""Check an issue or pull request text for private references before it is posted.

    python scripts/tools/text_leakcheck.py draft.md
    gh pr view 12 --json body -q .body | python scripts/tools/text_leakcheck.py -
    python scripts/tools/text_leakcheck.py --cite HEAD draft.md

A thin wrapper over the engine of the commit hooks (scripts/tools/git-hooks/checks.py)
and its config.toml: e-mail addresses outside the allowlist, keys and tokens, home
paths with a user name, public IP addresses and the terms of the local denylist are
found by the same detectors, with the same settings, as in a commit. A text adds three
detectors of its own, passed to the engine next to its DETECTORS:

- a path under a directory that .gitignore excludes (read from the repository's
  .gitignore, never listed here), since such a path names something that exists only
  on one machine;
- an absolute path that starts with a drive letter (C:/..., D:\\...) or a mounted
  drive (/mnt/d/...); a home directory with a user name is the engine's own finding;
- a relative path that leaves the repository (../other-project/notes.md).

None is in the engine's DETECTORS, so a commit does not get them: tracked code and
documents name ignored directories as a matter of course (the .gitignore itself, a
backup script writing into its own ignored folder, a virtual environment's python),
system paths such as C:\\Program Files and ../ links between their own files; in a
commit they describe the project, in an issue text they point into someone's machine.

--cite COMMIT also checks that every `path:N` or `path:N-M` reference names a file
that exists at COMMIT and has at least M (or N) lines. A citation that points outside
the repository (../x, /x, C:/x) is counted, not checked or printed.

Findings name the draft by its base name only (or <stdin>), never by its folder.

Settings used only here live in the [text] section of the same config.toml.
Exit status: 0 clean, 1 findings, 2 usage or setup error. Private findings are
printed masked, as by the hooks.
"""

from __future__ import annotations

import argparse
import fnmatch
import importlib.util
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
HOOKS = HERE / "git-hooks"


def _load_engine():
    """checks.py, imported from its directory (a hyphen keeps it out of a package)."""
    name = "git_hook_checks"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HOOKS / "checks.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


checks = _load_engine()


# ------------------------------------------------------------------------- settings


@dataclass(frozen=True)
class TextSettings:
    """The [text] section of config.toml; see there for the meaning of each field."""

    public_ignored_dirs: frozenset[str] = frozenset()
    public_ignored_files: frozenset[str] = frozenset()
    public_absolute_prefixes: tuple[str, ...] = ()


def load_text_settings(path: Path | None = None) -> TextSettings:
    with open(path or checks.DEFAULT_CONFIG, "rb") as handle:
        raw = tomllib.load(handle).get("text", {})
    return TextSettings(
        public_ignored_dirs=frozenset(d.strip("/") for d in raw.get("public_ignored_dirs", [])),
        public_ignored_files=frozenset(_slashes(f) for f in raw.get("public_ignored_files", [])),
        public_absolute_prefixes=tuple(
            _slashes(p).lower() for p in raw.get("public_absolute_prefixes", []) if p
        ),
    )


def _slashes(path: str) -> str:
    return re.sub(r"[\\/]+", "/", path)


# ------------------------------------------------------------------------ gitignore


@dataclass(frozen=True)
class IgnoreRule:
    """One .gitignore line: a pattern, compiled to match a slash-separated path."""

    regex: re.Pattern
    negated: bool
    dir_only: bool
    contents: bool  # `dir/*` or `dir/**`: the rule ignores what is inside a directory


def _glob_to_regex(glob: str) -> str:
    out, i = [], 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        elif glob[i] == "[" and "]" in glob[i + 2 :]:
            end = glob.index("]", i + 2)
            out.append("[" + glob[i + 1 : end].replace("!", "^", 1) + "]")
            i = end + 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return "".join(out)


def parse_gitignore(text: str) -> list[IgnoreRule]:
    """The rules of a .gitignore (the subset of gitignore(5) a text can need)."""
    rules = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        line = line[1:] if negated else line
        if line.startswith("\\"):
            line = line[1:]
        dir_only = line.endswith("/")
        line = line.rstrip("/")
        if not line:
            continue
        anchored = "/" in line
        line = line.lstrip("/")
        body = _glob_to_regex(line)
        pattern = body if anchored else r"(?:.*/)?" + body
        rules.append(
            IgnoreRule(
                regex=re.compile(pattern + r"\Z"),
                negated=negated,
                dir_only=dir_only,
                contents=line.endswith(("/*", "/**")),
            )
        )
    return rules


def _last_rule(path: str, is_dir: bool, rules: Sequence[IgnoreRule]) -> IgnoreRule | None:
    found = None
    for rule in rules:
        if (is_dir or not rule.dir_only) and rule.regex.match(path):
            found = rule
    return found


def ignored_ancestor(path: str, rules: Sequence[IgnoreRule]) -> str | None:
    """The ignored directory `path` lies in (relative, slash-separated), or None.

    Only a path *inside* an ignored directory counts: the directory itself is named
    by the public .gitignore anyway, and a file pattern (*.log, .env) names a kind
    of file, not a place on someone's machine.
    """
    parts = [p for p in path.split("/") if p]
    for k in range(1, len(parts)):
        prefix = "/".join(parts[:k])
        rule = _last_rule(prefix, True, rules)
        if rule is not None and not rule.negated:
            # `dir/*` matches what is inside dir: the ignored directory is dir itself
            # (logo/dist/x under /logo/* is in logo, not in a public "dist"), whatever
            # other rule matches the same prefix.
            inside = any(r.contents and not r.negated and r.regex.match(prefix) for r in rules)
            return "/".join(parts[: k - 1]) or prefix if inside else prefix
    rule = _last_rule("/".join(parts), path.endswith("/"), rules)
    if rule is not None and not rule.negated and rule.contents and len(parts) > 1:
        return "/".join(parts[:-1])
    return None


# ------------------------------------------------------------------------ detectors

GITIGNORED = "path under a gitignored directory"
ABSOLUTE = "absolute path"
OUTSIDE = "path outside the repository"

# A URL's path is a path on its host, not in this repository.
URL = re.compile(r"\b[A-Za-z][\w+.-]*://[^\s)\]>]*")
# A relative path with at least one separator, starting where a word starts: not in
# the middle of another path (lib/x in /var/lib/x), a URL or an `image:tag`.
REL_PATH = re.compile(r"(?<![\w.~:/\\@-])((?:\.\.?[/\\])*[\w.@+-]+(?:[/\\][\w.@+*-]+)+[/\\]?)")
TRAILING = ".,:;!?"


def _without_urls(line: str) -> str:
    return URL.sub(lambda m: " " * len(m.group(0)), line)


def relative_paths(line: str) -> Iterable[str]:
    """Each relative path in a line, slash-separated, `./` and sentence ends dropped.
    A path that climbs out with `../` is not in the repository: see find_outside."""
    for m in REL_PATH.finditer(_without_urls(line)):
        path = _slashes(m.group(1)).rstrip(TRAILING)
        while path.startswith("./"):
            path = path[2:]
        if not path.startswith("../") and "/" in path.rstrip("/"):
            yield path


# ../ (or ..\) once or more, then a real segment: ../other-project/notes.md, not the
# ellipsis of prose (.../x) and not a bare ../ that names nothing.
OUTSIDE_PATH = re.compile(r"(?<![\w.~:/\\@-])(?:\.\.[/\\])+\.?[\w@+-][\w.@+/\\-]*")


def find_outside(line: str, ctx: checks.Context) -> Iterable[tuple[str, str]]:
    """A relative path that leaves the repository names a place on someone's machine."""
    for m in OUTSIDE_PATH.finditer(_without_urls(line)):
        yield OUTSIDE, m.group(0).rstrip(TRAILING)


def gitignored_detector(rules: Sequence[IgnoreRule], settings: TextSettings) -> checks.Detector:
    """A detector for paths inside the directories `rules` ignore, except the generated
    or standard ones the settings name (a virtual environment, build output)."""

    def find_gitignored(line: str, ctx: checks.Context) -> Iterable[tuple[str, str]]:
        for path in relative_paths(line):
            folder = ignored_ancestor(path, rules)
            if not folder or path in settings.public_ignored_files:
                continue
            name = folder.rsplit("/", 1)[-1]
            if not any(fnmatch.fnmatchcase(name, d) for d in settings.public_ignored_dirs):
                yield GITIGNORED, path

    return find_gitignored


# C:\..., d:/..., file:///C:/... and the mounted drives of WSL and Cygwin.
DRIVE_PATH = re.compile(
    r"(?:(?<![\w\\.:/-])|(?<=:///))[A-Za-z]:[\\/]+(?P<rest>[^\s`'\"|)\]]*)"
    r"|(?<![\w.~/-])/(?:mnt|cygdrive)/[A-Za-z]/(?P<mounted>[^\s`'\"|)\]]*)"
)
# A first segment such as <path>, ... or an ellipsis makes the path a placeholder.
PLACEHOLDER = re.compile(r"^(?:<[^<>/]+>|\.\.\.|…)(?:/|$)")
# C:\Users\NAME is the engine's home-path finding, which knows the placeholder names;
# C:\Users\<user> or C:\Users\… is a placeholder.
HOME_DIR = re.compile(r"(?i)users(?:/|$)")


def _starts_with_segment(tail: str, prefix: str) -> bool:
    """True when `tail` (the rest of a line, after a drive) starts with the whole path
    segments of `prefix`: C:/Windows/x and "C:/Windows here" do, C:/WindowsBackup,
    C:/Windows-VM/x and "C:/Program Files private/x" do not."""
    if not tail.startswith(prefix):
        return False
    after = tail[len(prefix) :]
    if not after or after[0] == "/" or after[0] in "`'\"|)],;":
        return True
    if after[0] == ".":
        return len(after) == 1 or after[1].isspace()
    if after[0].isspace():
        word = after.split(None, 1)[0] if after.strip() else ""
        return "/" not in word  # a space inside a path continues it
    return False


def absolute_detector(settings: TextSettings) -> checks.Detector:
    """A detector for drive-letter paths, except system locations and placeholders."""

    def find_absolute(line: str, ctx: checks.Context) -> Iterable[tuple[str, str]]:
        for m in DRIVE_PATH.finditer(line):
            group = "rest" if m.group("rest") is not None else "mounted"
            rest = _slashes(m.group(group))
            if not rest.strip("/") or PLACEHOLDER.match(rest) or HOME_DIR.match(rest):
                continue
            tail = _slashes(line[m.start(group) :]).lower()  # C:\Program Files: a space
            if any(_starts_with_segment(tail, p) for p in settings.public_absolute_prefixes):
                continue
            yield ABSOLUTE, m.group(0)

    return find_absolute


# --------------------------------------------------------------------------- --cite

# path:N or path:N-M (also with an en or em dash), where the path has a separator or
# a file extension (so that localhost:5433 or postgres:16 is not one), and N is not a
# version (x.py:3.11).
CITATION = re.compile(
    r"(?<![\w.~:/\\@-])(?P<path>(?:[A-Za-z]:[\\/])?[\w.@+/\\-]*[\w@+-])"
    r":(?P<first>\d+)(?:[-\u2013\u2014](?P<last>\d+))?(?![\w]|\.\d|[-\u2013\u2014]\d)"
)
EXTENSION = re.compile(r"\.[A-Za-z][A-Za-z0-9]*$")
# A cited path that cannot be in the repository: ../x, /x, C:/x.
NOT_IN_REPO = re.compile(r"^(?:\.\./|/|[A-Za-z]:/)")


@dataclass(frozen=True)
class Citation:
    where: str
    reference: str
    path: str
    first: int
    last: int


def citations(text: str, where: str = "line {n}") -> list[Citation]:
    """Every `path:N` / `path:N-M` reference of a text, URLs left out."""
    found = []
    for n, line in enumerate(text.splitlines(), start=1):
        for m in CITATION.finditer(_without_urls(line)):
            path = _slashes(m.group("path"))
            while path.startswith("./"):
                path = path[2:]
            if "/" not in path and not EXTENSION.search(path):
                continue
            first = int(m.group("first"))
            last = int(m.group("last")) if m.group("last") else first
            found.append(Citation(where.format(n=n), m.group(0), path, first, last))
    return found


def resolve_commit(commit: str, repo: Path) -> str:
    found = checks._git(["rev-parse", "--verify", "--quiet", commit + "^{commit}"], repo)
    if found.returncode != 0:
        raise checks.SetupError(f"--cite: {commit!r} is not a commit in the repository")
    return found.stdout.strip()


def _line_count(commit: str, path: str, repo: Path) -> int | None:
    if checks._git(["cat-file", "-t", f"{commit}:{path}"], repo).stdout.strip() != "blob":
        return None
    return len(checks._git(["cat-file", "-p", f"{commit}:{path}"], repo).stdout.splitlines())


def check_citations(cited: Iterable[Citation], commit: str, repo: Path) -> list[str]:
    """Why each citation does not hold at `commit` (a resolved hash); [] when all do.

    A bare file name (server.ts:12) stands for the one file of that name at `commit`;
    when several have it, the reference is ambiguous."""
    short, lengths, problems, ambiguous = commit[:10], {}, [], {}
    by_name: dict[str, list[str]] | None = None
    cited = list(cited)
    outside = [c for c in cited if NOT_IN_REPO.match(c.path)]
    for c in cited:
        if c in outside:
            continue
        if c.path not in lengths:
            lengths[c.path] = _line_count(commit, c.path, repo)
            if lengths[c.path] is None and "/" not in c.path:
                if by_name is None:
                    listed = checks._git(["ls-tree", "-r", "--name-only", commit], repo)
                    by_name = {}
                    for path in listed.stdout.splitlines():
                        by_name.setdefault(path.rsplit("/", 1)[-1], []).append(path)
                same = by_name.get(c.path, [])
                if len(same) == 1:
                    lengths[c.path] = _line_count(commit, same[0], repo)
                elif same:
                    ambiguous[c.path] = len(same)
        lines = lengths[c.path]
        if c.first < 1 or c.last < c.first:
            problems.append(f"{c.where}: {c.reference} is not a line range")
        elif c.path in ambiguous:
            problems.append(
                f"{c.where}: {c.reference} fits {ambiguous[c.path]} files at {short};"
                " give the path from the repository root"
            )
        elif lines is None:
            problems.append(f"{c.where}: {c.reference} names no file at {short}")
        elif c.last > lines:
            problems.append(f"{c.where}: {c.reference} is past the end ({lines} lines at {short})")
    if outside:
        # Not checked, and not echoed: such a path is itself a place on someone's machine.
        problems.append(f"{len(outside)} citation(s) point outside the repository (not shown)")
    return problems


# ----------------------------------------------------------------------------- scan


def read_gitignore(repo: Path) -> list[IgnoreRule]:
    path = repo / ".gitignore"
    return parse_gitignore(path.read_text(encoding="utf-8")) if path.is_file() else []


def detectors(rules: Sequence[IgnoreRule], settings: TextSettings) -> tuple:
    """The engine's detectors, then the three a text adds."""
    return (
        *checks.DETECTORS,
        gitignored_detector(rules, settings),
        absolute_detector(settings),
        find_outside,
    )


def scan(
    text: str,
    ctx: checks.Context,
    rules: Sequence[IgnoreRule],
    settings: TextSettings,
    where: str = "line {n}",
) -> list:
    """Every private finding of a text, in line order."""
    return checks.scan_text(text, ctx, where, detectors(rules, settings))


# ------------------------------------------------------------------------------ CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source", help="a Markdown file, or - for stdin")
    parser.add_argument(
        "--cite", metavar="COMMIT", help="also check path:N and path:N-M references at COMMIT"
    )
    parser.add_argument("--config", type=Path, help="settings file (default: the hooks' one)")
    parser.add_argument(
        "--repo", type=Path, default=REPO_ROOT, help="repository (default: the one holding this)"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    # Findings name the draft by its base name: its folder is a place on this machine,
    # and the report may be pasted into a public log.
    name = "<stdin>" if args.source == "-" else Path(args.source).name
    try:
        config = checks.load_config(args.config)
        ctx = checks.Context(config, checks.load_denylist(config, args.repo))
        settings = load_text_settings(args.config)
        rules = read_gitignore(args.repo)
        text = checks._read(args.source)
        found = scan(text, ctx, rules, settings, where=name + ":{n}")
        problems = []
        if args.cite:
            commit = resolve_commit(args.cite, args.repo)
            private = {f.value for f in found if f.kind == GITIGNORED}
            cited = [c for c in citations(text, name + ":{n}") if c.path not in private]
            problems = check_citations(cited, commit, args.repo)
    except OSError as error:
        place = Path(error.filename).name if error.filename else name
        print(f"text_leakcheck: {place}: {error.strerror or 'cannot be read'}", file=sys.stderr)
        return 2
    except (checks.SetupError, tomllib.TOMLDecodeError) as error:
        print(f"text_leakcheck: {error}", file=sys.stderr)
        return 2
    if found:
        print("text_leakcheck: the text carries what must not be public:\n", file=sys.stderr)
        for finding in found:
            print(f"  {finding.masked()}", file=sys.stderr)
        print(
            "\n  Use a placeholder (C:\\Users\\<user>\\, someone@example.com), a path in the"
            "\n  repository, or describe the value by its properties.\n",
            file=sys.stderr,
        )
    if problems:
        print(f"text_leakcheck: citations that do not hold at {args.cite}:\n", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        print(file=sys.stderr)
    return 1 if found or problems else 0


if __name__ == "__main__":
    sys.exit(main())
