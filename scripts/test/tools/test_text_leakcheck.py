"""Specification of the issue and PR text check (scripts/tools/text_leakcheck.py, issue #119).

Offline: git is used only on a temporary repository (--cite) and on this checkout's
.gitignore. Private samples the commit hook would refuse are assembled at run time.
"""

import ast
import importlib.util
import io
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_checker():
    """By file path, like the hook tests: the module is a script, not an installed one."""
    path = REPO_ROOT / "scripts" / "tools" / "text_leakcheck.py"
    spec = importlib.util.spec_from_file_location("text_leakcheck", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tl = _load_checker()
checks = tl.checks
CONFIG = checks.load_config()
SETTINGS = tl.load_text_settings()
RULES = tl.read_gitignore(REPO_ROOT)
AT = "@"
BS = chr(92)


def ctx(*terms):
    return checks.Context(CONFIG, checks.parse_denylist("\n".join(terms)))


def kinds(text, *terms, rules=RULES):
    return [f.kind for f in tl.scan(text, ctx(*terms), rules, SETTINGS)]


@pytest.fixture(autouse=True)
def no_local_denylist(tmp_path, monkeypatch):
    """The maintainer's own denylist must not change what a test sees."""
    monkeypatch.setenv(CONFIG.denylist_env, str(tmp_path / "absent-denylist.txt"))


# ---------------------------------------------------------------- each finding type

FINDINGS = [
    # The engine's detectors, unchanged.
    ("e-mail address", "write to jane.roe" + AT + "mail.ru"),
    ("GitHub token", "token ghp_" + "a1B2" * 9),
    ("AWS access key", "key AKIA" + "ABCDEFGH" * 2),
    ("API key", "key sk-" + "a1b2" * 6),
    ("private key", "-----BEGIN " + "OPENSSH PRIVATE KEY-----"),
    ("home path with a user name", "C:" + BS + "Users" + BS + "janeroe" + BS + "law7"),
    ("home path with a user name", "cd /home/" + "janeroe/src"),
    ("public IP address", "ssh deploy" + AT + ".".join(["93", "184", "216", "34"])),
    # The two a text adds.
    (tl.ABSOLUTE, "the dump is in D:" + BS + "work" + BS + "law7" + BS + "dump.sql"),
    (tl.ABSOLUTE, "see e:/projects/notes.md"),
    (tl.ABSOLUTE, "open file:///C:/work/notes.html"),
    (tl.ABSOLUTE, "cd /mnt/d/work/law7"),
    # A public prefix covers whole segments only.
    (tl.ABSOLUTE, "C:" + BS + "WindowsBackup" + BS + "secret.sql"),
    (tl.ABSOLUTE, "D:" + BS + "Windows-VM" + BS + "keys.txt"),
    (tl.ABSOLUTE, "C:" + BS + "Program Files_private" + BS + "secret.txt"),
    (tl.ABSOLUTE, "C:" + BS + "Program Files private" + BS + "secret.txt"),
    (tl.ABSOLUTE, "C:/Windows.old/secret.txt"),
    (tl.GITIGNORED, "copied from docker/backups/law7_backup_20261201.tar.gz"),
    (tl.GITIGNORED, "as planned in `.claude/plans/stage-3.md`"),
    (tl.GITIGNORED, "see [the plan](audit/PLAN.md)."),
    (tl.GITIGNORED, "logs in " + "docker" + BS + "backups" + BS + "run.log"),
    # Inside /logo/*: the ignored directory is logo, not a public-looking "dist".
    (tl.GITIGNORED, "see logo/dist/secret.png"),
    # A URL ends at the bracket or parenthesis that closes it.
    (tl.GITIGNORED, "[ok](https://example.com),audit/PLAN.md"),
    (tl.GITIGNORED, "<https://example.com>audit/PLAN.md"),
    # A relative path that climbs out of the repository.
    (tl.OUTSIDE, "notes in ../sidecar-project/plan.md"),
    (tl.OUTSIDE, "notes in .." + BS + "sidecar-project" + BS + "plan.md"),
    (tl.OUTSIDE, "see `../../work/.private/notes.md`"),
    # A user name in any alphabet (the engine's home-path check).
    ("home path with a user name", "C:" + BS + "Users" + BS + "Иван" + BS + "Documents"),
]


@pytest.mark.parametrize("kind,text", FINDINGS)
def test_each_finding_type_is_found(kind, text):
    assert kind in kinds(text)


def test_a_denylist_term_is_found():
    assert kinds("as in the Sidecar Project notes", "sidecar project") == ["denylist entry"]


def _dir_rules():
    """Each directory rule of this checkout's .gitignore, as a path inside it."""
    out = []
    for raw in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "!")) or not line.endswith(("/", "/*")):
            continue
        folder = line.rstrip("*").strip("/").replace("*", "pkg")
        if not any(
            tl.fnmatch.fnmatch(folder.rsplit("/", 1)[-1], d) for d in SETTINGS.public_ignored_dirs
        ):
            out.append(folder + "/notes.md")
    return out


@pytest.mark.parametrize("path", _dir_rules())
def test_every_private_directory_of_the_gitignore_is_found(path):
    assert kinds(f"see `{path}`") == [tl.GITIGNORED]


def test_the_gitignore_is_read_not_listed_in_the_code():
    source = Path(tl.__file__).read_text(encoding="utf-8")
    strings = {
        node.value.strip("/*")
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    entries = {
        line.strip().lstrip("!").strip("/*")
        for line in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    assert not (strings & entries), "a .gitignore entry is hardcoded in the checker"


def test_the_commit_hook_does_not_get_the_text_detectors():
    text = "docker/backups/x.tar.gz and D:/work/law7"
    assert checks.scan_text(text, ctx()) == []
    assert kinds(text) == [tl.GITIGNORED, tl.ABSOLUTE]


# ------------------------------------------------------------------ gitignore rules

RULES_TEXT = """
# comment
private/
/rooted/
nested/deep/
*.log
/logo/*
!logo/keep.png
generated/
"""


@pytest.mark.parametrize(
    "path,folder",
    [
        ("private/a.md", "private"),
        ("src/private/a.md", "src/private"),  # no slash in the rule: at any depth
        ("rooted/a.md", "rooted"),
        ("nested/deep/a/b.md", "nested/deep"),
        ("logo/draft.png", "logo"),  # dir/*: what is inside is ignored
        ("logo/generated/a.png", "logo"),  # ... at any depth, named by dir itself
        ("x.log/a", "x.log"),
    ],
)
def test_a_path_inside_an_ignored_directory(path, folder):
    assert tl.ignored_ancestor(path, tl.parse_gitignore(RULES_TEXT)) == folder


@pytest.mark.parametrize(
    "path",
    [
        "private/",  # the directory itself is named by the public .gitignore
        "src/rooted/a.md",  # a leading slash anchors the rule at the root
        "deep/a.md",
        "run.log",  # a file pattern names a kind of file, not a place
        "logs/run.log",
        "logo/keep.png",  # re-included
        "public/a.md",
    ],
)
def test_a_path_outside_an_ignored_directory(path):
    assert tl.ignored_ancestor(path, tl.parse_gitignore(RULES_TEXT)) is None


def test_generated_directories_in_the_settings_pass():
    rules = tl.parse_gitignore(RULES_TEXT)
    settings = tl.TextSettings(public_ignored_dirs=frozenset({"generated"}))
    detect = tl.gitignored_detector(rules, settings)
    assert list(detect("generated/a.js and private/a.md", ctx())) == [
        (tl.GITIGNORED, "private/a.md")
    ]
    # A public name inside a dir/* directory does not make the path public.
    assert list(detect("logo/generated/a.png", ctx())) == [(tl.GITIGNORED, "logo/generated/a.png")]
    # Names are compared case-sensitively on every platform, as checks.py does.
    upper = tl.gitignored_detector(tl.parse_gitignore("Generated/\n"), settings)
    assert list(upper("Generated/a.js", ctx())) == [(tl.GITIGNORED, "Generated/a.js")]


# --------------------------------------------------------------------- what passes

PASSES = [
    # Generated or standard contents of ignored directories, and tool settings files.
    "run .venv/Scripts/python.exe -m pytest, then node dist/index.js",
    "node_modules/zod/package.json and scripts/__pycache__/x.pyc",
    "copy your MCP entry to `.claude/settings.local.json`",
    # Ignored directories named themselves, and file patterns.
    "backups go to `docker/backups/`; secrets stay in .env and server.log",
    # Paths that belong to a URL or a container, not to this repository.
    "https://github.com/owner/repo/tree/main/data/x and http://example.org/backups/a",
    "volume postgres_data:/var/lib/postgresql/data/pgdata",
    # System locations and placeholders.
    "Program: `C:" + BS + "Program Files" + BS + "Git" + BS + "bin" + BS + "bash.exe`",
    "C:" + BS + "Program Files (x86)" + BS + "Git" + BS + "bin" + BS + "bash.exe",
    "C:" + BS + "Windows is the system folder; so is C:/Windows.",
    "on Windows pass the full path, e.g. C:/path/to/law7/dist/index.js",
    "Windows: `C:" + BS + "Users" + BS + "<user>" + BS + "AppData" + BS + "Roaming`",
    "the forms (`/c/Users/…`, `/mnt/c/Users/…`, `/cygdrive/c/Users/…`) are refused",
    "C:" + BS + "<path>" + BS + "law7 and drive D:" + BS,
    # Words, ports, versions and times are not paths.
    "localhost:5433, postgres:16-alpine, python:3.11, at 10:30, and/or, CI/CD",
    # Ellipses, a bare ../ and a URL's ../ do not leave the repository.
    "and so on... /x, wait.../then, `.../foo`, a bare `../`, https://x.org/a/../b",
]


@pytest.mark.parametrize("text", PASSES)
def test_references_that_name_nothing_private_pass(text):
    assert kinds(text) == []


CLEAN = """\
## What happens

`get-law` returns `Статья 20.3.1.2. Возбуждение ненависти либо вражды` for КоАП РФ,
and `ст. 159 УК РФ «Мошенничество»` is quoted as published: `Федеральный закон от
27.07.2006 № 152-ФЗ "О персональных данных"`.

Sources: http://publication.pravo.gov.ru/document/0001202412280001,
https://publication.pravo.gov.ru/file/pdf?eoNumber=0001202412280001,
http://www.kremlin.ru/acts/bank/24426 and http://pravo.gov.ru/proxy/ips/?docbody=&nd=102110364.

The fix is in `src/tools/get-law.ts:42` and `scripts/tools/git-hooks/checks.py`,
tested with `.venv/Scripts/python.exe -m pytest scripts/test` (Python 3.11+),
on PostgreSQL at localhost:5433. Contact: someone@example.com.

Fixes #119
"""


def test_a_clean_text_with_russian_legal_text_and_official_urls_passes():
    assert tl.scan(CLEAN, ctx(), RULES, SETTINGS) == []


# ---------------------------------------------------------------------------- --cite


def _git_repo(path):
    def git(*args):
        found = subprocess.run(
            ["git", "-C", str(path), *args], capture_output=True, text=True, encoding="utf-8"
        )
        assert found.returncode == 0, found.stderr
        return found.stdout.strip()

    git("init", "-q")
    git("config", "user.name", "Test Person")
    git("config", "user.email", "test" + AT + "example.com")
    git("config", "core.autocrlf", "false")
    git("config", "commit.gpgsign", "false")
    git("config", "core.hooksPath", str(path / "no-hooks"))
    return git


@pytest.fixture
def repo(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    root = tmp_path / "repo"
    root.mkdir()
    git = _git_repo(root)
    (root / "src").mkdir()
    (root / "src" / "a.py").write_text("".join(f"line {n}\n" for n in range(1, 6)))
    (root / "README.md").write_text("one\ntwo\n")
    for path in ("same.md", "docs/same.md", "docs/twin.md", "lib/twin.md", "lib/unique.md"):
        (root / path).parent.mkdir(exist_ok=True)
        (root / path).write_text("x\n")
    git("add", ".")
    git("commit", "-q", "-m", "chore: first")
    return root, git("rev-parse", "HEAD")


def test_citations_are_found_outside_urls():
    text = "see `src/a.py:3`, src/a.py:2-5 and README.md:1.\nhttps://x.org/a.py:9 localhost:5433"
    found = [(c.where, c.path, c.first, c.last) for c in tl.citations(text)]
    assert found == [
        ("line 1", "src/a.py", 3, 3),
        ("line 1", "src/a.py", 2, 5),
        ("line 1", "README.md", 1, 1),
    ]
    dashes = "README.md:10\u20139999 and src/a.py:2\u20145"
    found = [(c.path, c.first, c.last) for c in tl.citations(dashes)]
    assert found == [("README.md", 10, 9999), ("src/a.py", 2, 5)]


def test_citations_that_hold_pass(repo):
    root, head = repo
    text = "`src/a.py:5`, ./src/a.py:1-5, README.md:2 and a.py:4"
    assert tl.check_citations(tl.citations(text), head, root) == []


@pytest.mark.parametrize(
    "reference,problem",
    [
        ("src/a.py:6", "past the end (5 lines"),
        ("src/a.py:4-9", "past the end (5 lines"),
        ("src/a.py:4\u20139", "past the end (5 lines"),  # an en dash range
        ("src/a.py:2\u20135", None),
        ("src/a.py:4\u20132", "is not a line range"),
        ("src/a.py:4-2", "is not a line range"),
        ("src/a.py:0", "is not a line range"),
        ("src/missing.py:1", "names no file"),
        ("lib/unique.md:2", "past the end (1 lines"),
        ("same.md:1", None),  # a root file is found by its path first
        ("unique.md:1", None),  # a bare name stands for the one file of that name
        ("twin.md:1", "fits 2 files"),
        ("other.md:1", "names no file"),
    ],
)
def test_citations_that_do_not_hold(repo, reference, problem):
    root, head = repo
    found = tl.check_citations(tl.citations(f"see {reference}"), head, root)
    if problem is None:
        assert found == []
    else:
        assert len(found) == 1 and problem in found[0] and reference in found[0]


def test_a_path_outside_is_not_also_read_as_a_repository_path():
    assert kinds("see ../audit/PLAN.md") == [tl.OUTSIDE]


def test_the_commit_hook_does_not_get_the_outside_detector():
    assert checks.scan_text("[scope](../SCOPE.md)", ctx()) == []


def test_citations_outside_the_repository_are_counted_not_shown(repo):
    root, head = repo
    text = (
        "see ../sidecar-project/plan.md:3, ..\\sidecar-project\\b.md:2, /etc/sidecar.conf:2,"
        " C:/sidecar/plan.md:4 and src/a.py:2"
    )
    found = tl.check_citations(tl.citations(text), head, root)
    assert found == ["4 citation(s) point outside the repository (not shown)"]


def test_cli_cite(repo, tmp_path):
    root, head = repo
    draft = tmp_path / "draft.md"
    draft.write_text("see src/a.py:2-5\n", encoding="utf-8")
    assert tl.main(["--repo", str(root), "--cite", head, str(draft)]) == 0
    draft.write_text("see src/a.py:2-50\n", encoding="utf-8")
    assert tl.main(["--repo", str(root), "--cite", head, str(draft)]) == 1
    assert tl.main(["--repo", str(root), str(draft)]) == 0, "without --cite, lines are not read"
    assert tl.main(["--repo", str(root), "--cite", "no-such-commit", str(draft)]) == 2


# ------------------------------------------------------------------------------- CLI


def _draft(tmp_path, text):
    draft = tmp_path / "draft.md"
    draft.write_text(text, encoding="utf-8")
    return str(draft)


@pytest.mark.parametrize("kind,text", FINDINGS)
def test_the_cli_exits_1_on_each_finding_type(tmp_path, kind, text):
    assert tl.main([_draft(tmp_path, "intro\n" + text + "\n")]) == 1


def test_the_cli_exits_0_on_a_clean_text(tmp_path):
    assert tl.main([_draft(tmp_path, CLEAN)]) == 0


def test_the_cli_shows_no_outside_citation(repo, tmp_path, capsys):
    root, head = repo
    draft = _draft(tmp_path, "see ../sidecar-project/plan.md:3 and src/a.py:2\n")
    assert tl.main(["--repo", str(root), "--cite", head, draft]) == 1
    err = capsys.readouterr().err
    assert "1 citation(s) point outside the repository (not shown)" in err
    assert "sidecar" not in err


def test_the_cli_names_the_draft_by_its_file_name_only(tmp_path, capsys):
    folder = tmp_path / "private-folder"
    folder.mkdir()
    draft = folder / "draft.md"
    draft.write_text("one\nsee audit/PLAN.md\n", encoding="utf-8")
    assert tl.main([str(draft)]) == 1
    err = capsys.readouterr().err
    assert "  draft.md:2: " + tl.GITIGNORED in err
    assert "private-folder" not in err and str(tmp_path) not in err
    assert tl.main([str(folder / "missing.md")]) == 2
    err = capsys.readouterr().err
    assert "missing.md" in err and "private-folder" not in err


def test_the_cli_names_stdin(monkeypatch, capsys):
    stdin = io.TextIOWrapper(io.BytesIO("see audit/PLAN.md\n".encode("utf-8")))
    monkeypatch.setattr(sys, "stdin", stdin)
    assert tl.main(["-"]) == 1
    assert "  <stdin>:1: " in capsys.readouterr().err


def test_the_cli_reads_stdin(monkeypatch):
    stdin = io.TextIOWrapper(io.BytesIO("see audit/PLAN.md\n".encode("utf-8")))
    monkeypatch.setattr(sys, "stdin", stdin)
    assert tl.main(["-"]) == 1


def test_the_cli_names_the_line_and_masks_the_value(tmp_path, capsys):
    path = "docker/backups/law7_backup_20261201.tar.gz"
    assert tl.main([_draft(tmp_path, "one\ntwo\nfrom " + path + "\n")]) == 1
    err = capsys.readouterr().err
    assert "draft.md:3: " + tl.GITIGNORED in err
    assert path not in err


def test_the_cli_reads_the_denylist_from_the_environment(tmp_path, monkeypatch):
    deny = tmp_path / "deny.txt"
    deny.write_text("sidecar project\n", encoding="utf-8")
    monkeypatch.setenv(CONFIG.denylist_env, str(deny))
    assert tl.main([_draft(tmp_path, "as in the Sidecar Project\n")]) == 1


@pytest.mark.parametrize(
    "argv", [[], ["a.md", "b.md"], ["--no-such-option", "a.md"], ["missing-draft.md"]]
)
def test_usage_errors_exit_2(argv, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    try:
        code = tl.main(argv)
    except SystemExit as stop:
        code = stop.code
    assert code == 2
