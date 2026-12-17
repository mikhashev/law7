"""Specification of the private-data check (scripts/tools/git-hooks/checks.py, issue #123).

Every private sample is assembled at run time: written out literally, this file
would be refused by the very hook it tests.
"""

import importlib.util
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
HOOKS = REPO_ROOT / "scripts" / "tools" / "git-hooks"


def _load_checks():
    spec = importlib.util.spec_from_file_location("git_hook_checks", HOOKS / "checks.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checks = _load_checks()
CONFIG = checks.load_config()
AT = "@"
BS = chr(92)


def quad(*octets):
    return ".".join(str(o) for o in octets)


PUBLIC_V4 = quad(93, 184, 216, 34)
PUBLIC_V6 = ":".join(["2606", "4700", "4700", "", "1111"])


def ctx(*terms):
    return checks.Context(CONFIG, checks.parse_denylist("\n".join(terms)))


def kinds(line, *terms):
    return [kind for kind, _ in _findings(line, ctx(*terms))]


def _findings(line, context):
    return [(f.kind, f.value) for f in checks.scan_lines([("x", line)], context)]


# ---------------------------------------------------------------- each finding type

REFUSED = [
    ("public IP address", "url = 'http://" + PUBLIC_V4 + "/api'"),
    ("public IP address", "connect to " + PUBLIC_V4 + ":5433"),
    ("public IP address", "HOST_IP=" + PUBLIC_V4),
    ("public IP address", '"server": "' + PUBLIC_V4 + '"'),
    ("public IP address", "ssh deploy" + AT + PUBLIC_V4),
    ("public IP address", "http://[" + PUBLIC_V6 + "]:8080/"),
    ("public IP address", "peer = " + PUBLIC_V6),
    ("public IP address", "[" + PUBLIC_V6 + "]:8080"),
    ("public IP address", "ssh deploy" + AT + PUBLIC_V6),
    ("public IP address", "peer = [" + PUBLIC_V6 + "]:8080"),
    ("credentials in URL", "postgres://law:s3cret" + AT + "db.mail.ru:5432/x"),
    ("e-mail address", "write to jane.roe" + AT + "mail.ru"),
    ("GitHub token", "token ghp_" + "a1B2" * 9),
    ("GitHub token", "github_pat_" + "x9Y8" * 10),
    ("AWS access key", "AKIA" + "ABCDEFGH" * 2),
    ("Google API key", "AIza" + "b" * 35),
    ("API key", "key sk-" + "a1b2" * 6),
    ("Slack token", "xoxb-" + "1234567890-abc"),
    ("Hugging Face token", "hf_" + "Q" * 34),
    ("private key", "-----BEGIN " + "RSA PRIVATE KEY-----"),
    ("private key", "-----BEGIN " + "OPENSSH PRIVATE KEY-----"),
    ("home path with a user name", "C:" + BS + "Users" + BS + "janeroe" + BS + "law7"),
    ("home path with a user name", "C:/Users/" + "janeroe/Documents"),
    ("home path with a user name", "C:" + BS + "Users" + BS + "Иван" + BS + "Documents"),
    ("home path with a user name", "cd /home/" + "иван/src"),
    ("home path with a user name", '"C:' + BS * 2 + "Users" + BS * 2 + 'janeroe"'),
    ("home path with a user name", "cd /home/" + "janeroe/src"),
    ("home path with a user name", "open /Users/" + "janeroe/Desktop"),
    ("home path with a user name", "cd /c/Users/" + "janeroe/law7"),
    ("home path with a user name", "cd /mnt/c/Users/" + "janeroe/law7"),
    ("home path with a user name", "cd /cygdrive/c/users/" + "janeroe/law7"),
]


@pytest.mark.parametrize("kind,line", REFUSED)
def test_each_finding_type_is_refused(kind, line):
    assert kind in kinds(line)


def test_a_denylist_term_is_refused_in_any_case():
    assert kinds("see the Sidecar Project notes", "sidecar project") == ["denylist entry"]
    assert kinds("nothing private here", "sidecar project") == []


# --------------------------------------------------------------------- what passes

PASSES = [
    # Dotted numbers that are not addresses.
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36",
    'article_number: Article number like "1", "20.3", "20.3.1", "20.3.1.2", "20-1"',
    "NameOID.COMMON_NAME is " + quad(2, 5, 4, 3) + ", and " + PUBLIC_V4 + " is just a number",
    # Non-public, documentation and resolver addresses in a network context.
    "http://" + quad(127, 0, 0, 1) + ":5433 and host: " + quad(0, 0, 0, 0),
    "HOST=" + quad(192, 168, 1, 20) + " peer=" + quad(10, 0, 0, 7),
    "http://" + quad(192, 0, 2, 7) + "/ and dns=" + quad(8, 8, 8, 8),
    "http://[::1]:6333/",
    # References that look like e-mail addresses.
    "      - uses: actions/checkout" + AT + "v7",
    "uses: astral-sh/setup-uv" + AT + "v10.4.2 and owner/repo" + AT + "v1.2.3",
    "npm i zod" + AT + "4.1.0 and " + AT + "types/node",
    # Placeholder and role addresses.
    "write to someone" + AT + "example.com, a" + AT + "b.test or git" + AT + "github.com",
    "Co-Authored-By: Bot <noreply" + AT + "anthropic.com>",
    "<49699333+dependabot[bot]" + AT + "users.noreply.github.com>",
    # Placeholder home paths.
    "C:" + BS + "Users" + BS + "<user>" + BS + "AppData and /home/runner/work and ~/law7",
    "https://example.org/home/news and /users/{id}",
    "https://example.org/c/Users/" + "janeroe and C:" + BS + "Users" + BS + "Public",
    # Words that end in "ip" are not keys.
    "Tip: " + quad(20, 3, 1, 2) + " and Membership: " + quad(2, 5, 4, 3),
    # Reserved domains, subdomains included.
    "mail ops" + AT + "lists.example.org",
]


@pytest.mark.parametrize("line", PASSES)
def test_versions_references_and_placeholders_pass(line):
    assert _findings(line, ctx()) == []


def test_the_configured_allowlist_passes_and_lives_in_the_config():
    assert CONFIG.email_allow, "config.toml lists the project contact address"
    for address in CONFIG.email_allow:
        assert _findings("contact: " + address, ctx()) == []


def test_the_engine_holds_no_project_specific_values():
    source = (HOOKS / "checks.py").read_text(encoding="utf-8").lower()
    with open(REPO_ROOT / "pyproject.toml", "rb") as handle:
        project_name = tomllib.load(handle)["project"]["name"].lower()
    project_values = [*CONFIG.email_allow, *CONFIG.email_allow_domains, project_name]
    for value in project_values:
        assert value not in source, value


# -------------------------------------------------------------------------- diffs


def diff_of(path, *lines, start=1):
    body = "".join("+" + line + "\n" for line in lines)
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -0,0 +{start} @@\n{body}"


def test_only_added_lines_are_read_and_each_is_named_by_its_line():
    diff = (
        "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -3 +3,3 @@\n"
        "-old http://" + PUBLIC_V4 + "/\n+first\n context\n+++ second\n"
    )
    assert checks.added_lines(diff) == [("x.py", 3, "first"), ("x.py", 5, "++ second")]
    assert checks.scan_diff(diff, ctx()) == []


def test_a_password_in_a_url_is_not_reported_as_an_e_mail_address():
    found = kinds("DATABASE_URL=postgres://law:s3cret" + AT + "db.mail.ru/x")
    assert found == ["credentials in URL"]


@pytest.mark.parametrize(
    "line,deny",
    [
        ("see the Sidecar Project notes", "sidecar project"),
        ("cd C:" + BS + "Users" + BS + "janeroe" + BS + "law7", ""),
        ("cd /mnt/c/Users/" + "janeroe/law7", ""),
    ],
)
def test_a_name_is_reported_without_any_of_its_letters(line, deny):
    found = checks.scan_lines([("a.md:3", line)], ctx(deny))
    assert len(found) == 1
    said = found[0].masked()
    assert said == f"a.md:3: {found[0].kind}"
    assert "***" not in said and "jan" not in said.lower() and "sid" not in said.lower()


def test_a_finding_is_reported_with_file_line_and_a_masked_value():
    address = "jane.roe" + AT + "mail.ru"
    found = checks.scan_diff(diff_of("docs/a.md", "ok", "mail " + address, start=7), ctx())
    assert len(found) == 1
    said = found[0].masked()
    assert said.startswith("docs/a.md:8: e-mail address ")
    assert address not in said


@pytest.mark.parametrize(
    "path",
    ["uv.lock", "package-lock.json", "web/yarn.lock", "scripts/test/fixtures/official/act.html"],
)
def test_lock_files_and_official_fixtures_are_skipped(path):
    assert checks.scan_diff(diff_of(path, "http://" + PUBLIC_V4 + "/"), ctx()) == []


def test_other_fixtures_are_still_checked():
    path = "scripts/test/fixtures/sample.json"
    assert checks.scan_diff(diff_of(path, "http://" + PUBLIC_V4 + "/"), ctx())


def test_a_clean_diff_passes():
    diff = diff_of("src/x.ts", "const port = 5433;", "// Статья 20.3.1.2 КоАП РФ")
    assert checks.scan_diff(diff, ctx()) == []


def new_file(path, *lines):
    body = "".join("+" + line + "\n" for line in lines)
    hunk = f"@@ -0,0 +1,{len(lines)} @@\n{body}" if lines else ""
    plus = f"--- /dev/null\n+++ b/{path}\n" if lines else ""
    return (
        f"diff --git a/{path} b/{path}\nnew file mode 100644\nindex 0000000..1111111\n{plus}{hunk}"
    )


def test_the_name_of_an_added_file_is_checked():
    found = checks.scan_diff(new_file("docs/sidecar-notes.md", "plain"), ctx("sidecar"))
    assert [(f.where, f.kind) for f in found] == [
        ("docs/sidecar-notes.md (file name)", "denylist entry")
    ]
    empty = checks.scan_diff(new_file("docs/sidecar.md"), ctx("sidecar"))
    assert [f.where for f in empty] == ["docs/sidecar.md (file name)"]


def test_content_that_looks_like_a_diff_header_does_not_replace_the_file_name():
    # An added line "++ x" appears in the diff as "+++ x"; inside a hunk it is content.
    tricky = new_file("docs/sidecar-notes.md", "plain line", "++ innocent content")
    assert checks.new_paths(tricky) == ["docs/sidecar-notes.md"]
    assert [f.where for f in checks.scan_diff(tricky, ctx("sidecar"))] == [
        "docs/sidecar-notes.md (file name)"
    ]
    fixture = new_file("scripts/test/fixtures/official/sidecar.html", "++ docs/other.md", "plain")
    assert checks.scan_diff(fixture, ctx("sidecar")) == []


def test_the_name_of_a_renamed_file_is_checked_and_an_old_name_is_not():
    renamed = (
        "diff --git a/docs/notes.md b/docs/sidecar.md\nsimilarity index 100%\n"
        "rename from docs/notes.md\nrename to docs/sidecar.md\n"
    )
    assert [f.where for f in checks.scan_diff(renamed, ctx("sidecar"))] == [
        "docs/sidecar.md (file name)"
    ]
    modified = diff_of("docs/sidecar.md", "plain")
    assert checks.scan_diff(modified, ctx("sidecar")) == []
    skipped = new_file("scripts/test/fixtures/official/sidecar.html", "plain")
    assert checks.scan_diff(skipped, ctx("sidecar")) == []


def test_a_deleted_file_adds_nothing():
    diff = (
        "diff --git a/x b/x\ndeleted file mode 100644\n--- a/x\n+++ /dev/null\n@@ -1 +0,0 @@\n-a\n"
    )
    assert checks.added_lines(diff) == []


# ----------------------------------------------------------------------- denylist


def test_the_denylist_file_format():
    deny = checks.parse_denylist("# comment\n\n  Sidecar Project \nperson: Jane\nperson:\n")
    assert deny.terms == ("Sidecar Project",)
    assert deny.persons == ("Jane",)


def test_the_denylist_path_comes_from_the_environment(tmp_path, monkeypatch):
    deny = tmp_path / "deny.txt"
    deny.write_text("Sidecar Project\n", encoding="utf-8")
    monkeypatch.setenv(CONFIG.denylist_env, str(deny))
    assert checks.load_denylist(CONFIG).terms == ("Sidecar Project",)


def test_a_missing_denylist_is_empty(tmp_path, monkeypatch):
    monkeypatch.setenv(CONFIG.denylist_env, str(tmp_path / "absent.txt"))
    assert checks.load_denylist(CONFIG) == checks.Denylist()


def test_the_default_denylist_lives_outside_the_work_tree(tmp_path, monkeypatch):
    _git_repo(tmp_path)
    monkeypatch.delenv(CONFIG.denylist_env, raising=False)
    path = checks.denylist_path(CONFIG, tmp_path)
    assert path is not None
    assert (tmp_path / ".git").resolve() in path.resolve().parents


def test_a_tracked_denylist_is_refused(tmp_path, monkeypatch):
    git = _git_repo(tmp_path)
    deny = tmp_path / "deny.txt"
    deny.write_text("Sidecar Project\n", encoding="utf-8")
    git("add", "deny.txt")
    monkeypatch.setenv(CONFIG.denylist_env, str(deny))
    with pytest.raises(checks.SetupError):
        checks.load_denylist(CONFIG)


# --------------------------------------------------------------------------- CLI


def test_the_cli_reads_a_diff_and_a_text_from_files(tmp_path, monkeypatch):
    monkeypatch.setenv(CONFIG.denylist_env, str(tmp_path / "absent.txt"))
    bad = tmp_path / "bad.diff"
    bad.write_text(diff_of("a.md", "ssh deploy" + AT + PUBLIC_V4), encoding="utf-8")
    good = tmp_path / "good.diff"
    good.write_text(diff_of("a.md", "plain text"), encoding="utf-8")
    assert checks.main(["diff", str(bad)]) == 1
    assert checks.main(["diff", str(good)]) == 0
    draft = tmp_path / "draft.md"
    draft.write_text("Clean draft citing `ст. 20.3.1.2`.\n", encoding="utf-8")
    assert checks.main(["text", str(draft)]) == 0
    draft.write_text("Logs in C:" + BS + "Users" + BS + "janeroe" + BS + "x\n", encoding="utf-8")
    assert checks.main(["text", str(draft)]) == 1


def test_a_broken_config_is_a_setup_error(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text("[email\n", encoding="utf-8")
    assert checks.main(["--config", str(config), "text", str(config)]) == 2


# ---------------------------------------------------------------- the hook in git


def _git_repo(path):
    def git(*args):
        return subprocess.run(
            ["git", "-C", str(path), *args], capture_output=True, text=True, encoding="utf-8"
        )

    git("init", "-q")
    git("config", "user.name", "Test Person")
    git("config", "user.email", "test" + AT + "example.com")
    git("config", "core.autocrlf", "false")
    return git


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_pre_commit_refuses_a_finding_and_accepts_a_clean_commit(tmp_path, monkeypatch):
    monkeypatch.setenv(CONFIG.denylist_env, str(tmp_path / "absent.txt"))
    git = _git_repo(tmp_path)
    git("config", "core.hooksPath", str(HOOKS))
    (tmp_path / "a.txt").write_text("ssh deploy" + AT + PUBLIC_V4 + "\n", encoding="utf-8")
    git("add", "a.txt")
    refused = git("commit", "-m", "chore: add a")
    assert refused.returncode != 0
    assert "private-data check: refused" in refused.stderr
    assert PUBLIC_V4 not in refused.stderr
    (tmp_path / "a.txt").write_text("ssh deploy" + AT + quad(192, 0, 2, 7) + "\n", encoding="utf-8")
    git("add", "a.txt")
    accepted = git("commit", "-m", "chore: add a")
    assert accepted.returncode == 0, accepted.stderr


@pytest.mark.parametrize("name", ["pre-commit", "commit-msg"])
def test_the_launchers_are_lf_shell_scripts(name):
    raw = (HOOKS / name).read_bytes()
    assert raw.startswith(b"#!/bin/sh\n")
    assert b"\r" not in raw, "a CR after the shebang stops the hook on Linux and macOS"


@pytest.mark.parametrize("name", ["pre-commit", "commit-msg"])
def test_the_launchers_are_executable_in_the_index(name):
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    found = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "-s", f"scripts/tools/git-hooks/{name}"],
        capture_output=True,
        text=True,
    ).stdout
    if not found:
        pytest.skip("launcher not tracked yet")
    assert found.startswith("100755"), "git skips a hook without the executable bit"


# ------------------------------------------------------------------ the whole tree


def test_the_tracked_tree_passes_as_if_added_today():
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    listed = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "-c", "core.quotepath=off", "ls-files", "-z"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout
    found = []
    for path in filter(None, listed.split("\0")):
        file = REPO_ROOT / path
        if not file.is_file() or checks.is_skipped(path, CONFIG):
            continue
        found += checks.scan_lines([(f"{path} (file name)", path)], ctx())
        data = file.read_bytes()
        if b"\0" in data[:8000]:
            continue
        lines = data.decode("utf-8", errors="replace").splitlines()
        found += checks.scan_lines(((f"{path}:{n}", t) for n, t in enumerate(lines, 1)), ctx())
    assert [f.masked() for f in found] == []
