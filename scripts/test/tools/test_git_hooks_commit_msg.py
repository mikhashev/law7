"""Specification of the commit-message check (scripts/tools/git-hooks/checks.py, issue #124).

A commit message is public and permanent: unlike a file, it cannot be fixed by a
later commit. Private samples are assembled at run time, as in the private-data tests.
"""

import importlib.util
import re
import shutil
import subprocess
import sys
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
H = "#"

GOOD = (
    "fix(import): keep article keys stable across re-imports\n"
    "\n"
    "The importer renumbered keys when a code gained an article, so links broke.\n"
)


def ctx(text=""):
    return checks.Context(CONFIG, checks.parse_denylist(text))


def check(message, deny="", identities=()):
    return checks.check_message(message, ctx(deny), identities)


def test_a_clean_message_passes_without_warnings():
    report = check(GOOD)
    assert (report.refusals, report.warnings) == ([], [])


# ------------------------------------------------------------------------ Cyrillic


def test_cyrillic_is_refused_on_every_line_and_not_echoed():
    report = check("docs: x\n\nтекст one\nplain english\nтекст two\n")
    assert len(report.refusals) == 2
    assert "line 3" in report.refusals[0] and "line 5" in report.refusals[1]
    assert "текст" not in "".join(report.refusals)


def test_cyrillic_in_the_subject_is_refused():
    assert check("fix: статья 20.3.1 KoAP\n").refusals


def test_typography_is_not_language():
    report = check("docs: keep the evidence — drop what rots\n\nSee §3 and «measured».\n")
    assert report.refusals == []


# ------------------------------------------------------------------ bare references


@pytest.mark.parametrize(
    "message",
    [
        "fix: crash on empty input " + H + "12\n",
        "fix: crash\n\nDiscussed in " + H + "12.\n",
        "fix: " + H + "12 crash\n",
        "fix: issue tracker, see " + H + "12\n",
        "fix: crash (" + H + "12) on load\n",
        H + "12: do the thing\n",
    ],
)
def test_a_bare_reference_is_refused(message):
    assert any("bare " + H + "12" in r for r in check(message).refusals)


@pytest.mark.parametrize(
    "message",
    [
        "docs(scope): refresh measured status (" + H + "100)\n",
        "fix: crash\n\nSee issue " + H + "7 and PR " + H + "8, pull request " + H + "9.\n",
        "fix: crash\n\nFixes " + H + "12\nCloses: " + H + "13\nResolves " + H + "14\n",
        "fix: crash\n\nRefs " + H + "123\n",
        "fix: crash\n\nSee issues " + H + "7 and PRs " + H + "8.\n",
        "fix: crash\n\nFixes " + H + "1, " + H + "2 and " + H + "3.\n",
        "fix: crash\n\nFixes " + H + "1, " + H + "2, and " + H + "3.\n",
        "fix: crash\n\nCloses " + H + "1, " + H + "2, or " + H + "3.\n",
        "fix: C" + H + " 7, &" + H + "38; and https://x.org/a" + H + "12\n",
        "Merge pull request " + H + "12 from someone/branch\n",
    ],
)
def test_named_references_and_a_squash_suffix_pass(message):
    assert [r for r in check(message).refusals if "bare" in r] == []


# --------------------------------------------------------- Conventional Commits header


def test_the_types_are_the_ones_contributing_md_lists():
    text = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    line = next(li for li in text.splitlines() if "Conventional Commits" in li and "`feat`" in li)
    assert tuple(re.findall(r"`([a-z]+)`", line)) == CONFIG.message_types


@pytest.mark.parametrize(
    "subject",
    [
        "feat: add a tool",
        "fix(mcp): refuse unknown codes",
        "chore(deps-dev): bump pytest to 9",
        "refactor!: drop the legacy shim",
        "docs(scope)!: restate the claim (" + H + "12)",
        'Revert "fix(mcp): refuse unknown codes"',
        "Merge branch 'main' into feature",
        "Merge remote-tracking branch 'origin/main'",
        "fixup! fix(mcp): refuse unknown codes",
    ],
)
def test_a_conventional_or_git_generated_subject_passes(subject):
    assert check(subject + "\n").refusals == []


@pytest.mark.parametrize(
    "subject",
    [
        "Add a tool",
        "feature: add a tool",
        "fix:add a tool",
        "fix(): add a tool",
        "fix (mcp): add a tool",
    ],
)
def test_a_subject_outside_the_convention_is_refused(subject):
    assert any(r.startswith("line 1:") for r in check(subject + "\n").refusals)


def test_an_empty_message_is_refused():
    assert check("\n\n").refusals


# --------------------------------------------------------------------- private data


def test_private_data_is_refused_by_the_same_engine():
    address = "jane.roe" + AT + "mail.ru"
    report = check(GOOD + "\nAsk " + address + " for the logs.\n")
    assert len(report.refusals) == 1 and "e-mail address" in report.refusals[0]
    assert address not in report.refusals[0]
    assert check(GOOD + "\nFound by the Sidecar Project.\n", deny="sidecar project").refusals


def test_the_maintainer_trailer_from_the_config_passes():
    for address in CONFIG.email_allow:
        assert check(GOOD + f"\nCo-authored-by: Some Maintainer <{address}>\n").refusals == []


def test_the_commits_own_identity_trailer_passes_and_no_other():
    me = ("Jane Roe", "jane" + AT + "mail.ru")
    trailer = f"\nSigned-off-by: Jane Roe <{me[1]}>\n"
    assert check(GOOD + trailer, identities=[me]).refusals == []
    assert check(GOOD + trailer).refusals
    other = ("John Roe", "john" + AT + "mail.ru")
    assert check(GOOD + trailer, identities=[other]).refusals
    tail = f"\nSigned-off-by: Jane Roe <{me[1]}> cc john" + AT + "mail.ru\n"
    assert check(GOOD + tail, identities=[me]).refusals


def test_gits_template_is_not_the_message_but_a_stored_hash_line_is():
    template = "\n# Please enter the commit message\n# текст\n#\n# On branch main\n"
    assert check(GOOD + template).refusals == []
    scissors = "\n" + checks.SCISSORS + "\ndiff --git a/x b/x\n+текст\n"
    assert check(GOOD + scissors).refusals == []
    assert check("fix: thing\n# текст\n").refusals


# ------------------------------------------------------------------------- warnings


def test_a_long_body_warns_without_counting_trailers():
    body = "why\n" * (CONFIG.body_max_lines + 1)
    report = check(
        "fix: x\n\n" + body + "\nFixes " + H + "1\nCo-authored-by: A <a" + AT + "b.test>\n"
    )
    assert report.refusals == []
    assert len(report.warnings) == 1 and "body" in report.warnings[0]
    short = (
        "fix: x\n\n" + "why\n" * CONFIG.body_max_lines + "\nCo-authored-by: A <a" + AT + "b.test>\n"
    )
    assert check(short).warnings == []


def test_a_quoted_person_from_the_denylist_warns():
    message = 'fix(x): y\n\nJane, reading the gate: "why is this a poem?"\n'
    report = check(message, deny="person: Jane")
    assert report.refusals == [] and len(report.warnings) == 1
    assert report.warnings[0].startswith("line 3: quoted person")
    assert "Jan" not in report.warnings[0]
    assert check(message).warnings == []
    attribution = "fix(x): y\n\nJane's call: one control here is enough.\n"
    assert check(attribution, deny="person: Jane").warnings == []


@pytest.mark.parametrize(
    "line",
    [
        'jane, reading the gate: "why?"',
        "JANE said «enough»",
        '- Jane: "one control is enough"',
        "* Jane wrote “ship it”",
    ],
)
def test_a_quoted_person_warns_in_any_case_and_in_a_list(line):
    report = check("fix(x): y\n\n" + line + "\n", deny="person: Jane")
    assert report.refusals == [] and len(report.warnings) == 1


def test_a_body_line_starting_with_a_hash_warns_because_an_editor_drops_it():
    report = check("fix: x\n\nIt refuses a bare\n" + H + "N that names nothing.\n")
    assert report.refusals == []
    assert len(report.warnings) == 1 and report.warnings[0].startswith("line 4:")


# ------------------------------------------------- style warnings (fork pull requests)

STYLE_MESSAGES = {
    checks.Rule.EMPTY: "\n\n",
    checks.Rule.CYRILLIC: "docs: x\n\nтекст\n",
    checks.Rule.BARE_REFERENCE: "fix: crash, see " + H + "12\n",
    checks.Rule.HEADER: "Add a tool\n",
}


def test_every_rule_but_private_data_is_a_style_rule():
    assert checks.STYLE_RULES == set(checks.Rule) - {checks.Rule.PRIVATE_DATA}
    assert set(STYLE_MESSAGES) == checks.STYLE_RULES


@pytest.mark.parametrize("rule", sorted(STYLE_MESSAGES, key=lambda r: r.name))
def test_a_style_rule_warns_with_style_warnings_and_refuses_without(rule):
    message = STYLE_MESSAGES[rule]
    strict = check(message)
    assert strict.refusals and strict.style_warnings == []
    relaxed = checks.check_message(message, ctx(), style_warnings=True)
    assert relaxed.refusals == []
    assert relaxed.style_warnings == strict.refusals
    assert relaxed.warnings == strict.warnings


def test_private_data_still_refuses_with_style_warnings():
    address = "jane.roe" + AT + "mail.ru"
    message = "Add a tool, see " + H + "12\n\nтекст\nAsk " + address + " for the logs.\n"
    report = checks.check_message(message, ctx("sidecar project"), style_warnings=True)
    assert len(report.refusals) == 1 and "e-mail address" in report.refusals[0]
    assert len(report.style_warnings) == 3
    denied = checks.check_message(GOOD + "\nSidecar Project.\n", ctx("sidecar project"), (), True)
    assert denied.refusals and denied.style_warnings == []


def test_style_warnings_change_nothing_for_a_clean_message():
    report = checks.check_message(GOOD, ctx(), style_warnings=True)
    assert (report.refusals, report.warnings, report.style_warnings) == ([], [], [])


# ------------------------------------------------------------------------------ CLI


def test_the_cli_exit_status(tmp_path, monkeypatch):
    monkeypatch.setenv(CONFIG.denylist_env, str(tmp_path / "absent.txt"))
    path = tmp_path / "COMMIT_EDITMSG"
    path.write_text(GOOD, encoding="utf-8")
    assert checks.main(["message", str(path)]) == 0
    path.write_text("docs: x\n\nпривет\n", encoding="utf-8")
    assert checks.main(["message", str(path)]) == 1
    path.write_text(GOOD + "\n" + "\n".join(["why"] * 40) + "\n", encoding="utf-8")
    assert checks.main(["message", str(path)]) == 0
    with pytest.raises(SystemExit):
        checks.main(["message"])


def test_the_cli_exit_status_with_style_warnings(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(CONFIG.denylist_env, str(tmp_path / "absent.txt"))
    path = tmp_path / "COMMIT_EDITMSG"
    for message in STYLE_MESSAGES.values():
        path.write_text(message, encoding="utf-8")
        capsys.readouterr()
        assert checks.main(["message", str(path)]) == 1
        assert "warning (style, fork PR)" not in capsys.readouterr().err
        assert checks.main(["message", "--style-warnings", str(path)]) == 0
        err = capsys.readouterr().err
        assert "commit-msg check: warning (style, fork PR): line " in err
        assert "refused" not in err
    path.write_text("Add a tool\n\nAsk jane.roe" + AT + "mail.ru\n", encoding="utf-8")
    assert checks.main(["message", "--style-warnings", str(path)]) == 1
    err = capsys.readouterr().err
    assert "warning (style, fork PR): line 1:" in err and "refused" in err


def _git_repo(path):
    def git(*args, input=None):
        return subprocess.run(
            ["git", "-C", str(path), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            input=input,
        )

    git("init", "-q")
    git("config", "user.name", "Test Person")
    git("config", "user.email", "test" + AT + "example.com")
    return git


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_the_commit_msg_hook_refuses_and_accepts_in_git(tmp_path, monkeypatch):
    monkeypatch.setenv(CONFIG.denylist_env, str(tmp_path / "absent.txt"))
    git = _git_repo(tmp_path)
    git("config", "core.hooksPath", str(HOOKS))
    (tmp_path / "a.txt").write_text("a\n", encoding="utf-8")
    git("add", "a.txt")
    refused = git("commit", "-q", "-m", "fix: crash, see " + H + "12")
    assert refused.returncode != 0 and "commit-msg check: refused" in refused.stderr
    accepted = git("commit", "-q", "-m", "fix: crash\n\nFixes " + H + "12")
    assert accepted.returncode == 0, accepted.stderr


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_the_log_command_checks_every_message_in_a_range(tmp_path, monkeypatch):
    monkeypatch.setenv(CONFIG.denylist_env, str(tmp_path / "absent.txt"))
    git = _git_repo(tmp_path)
    git("commit", "-q", "--allow-empty", "-m", "chore: start")
    git(
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "fix: x\n\nSigned-off-by: Test Person <t" + AT + "x.ru>",
    )
    git("commit", "-q", "--allow-empty", "-m", "fix: y (" + H + "3)")
    monkeypatch.chdir(tmp_path)
    assert checks.main(["log", "HEAD~1..HEAD"]) == 0
    assert checks.main(["log", "HEAD~2..HEAD"]) == 1


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_the_log_command_with_style_warnings_refuses_only_private_data(tmp_path, monkeypatch):
    monkeypatch.setenv(CONFIG.denylist_env, str(tmp_path / "absent.txt"))
    git = _git_repo(tmp_path)
    git("commit", "-q", "--allow-empty", "-m", "chore: start")
    git("commit", "-q", "--allow-empty", "-m", "Fix the crash, see " + H + "3\n\nтекст")
    git("commit", "-q", "--allow-empty", "-m", "fix: x\n\nAsk t" + AT + "x.ru")
    monkeypatch.chdir(tmp_path)
    assert checks.main(["log", "HEAD~2..HEAD~1"]) == 1
    assert checks.main(["log", "--style-warnings", "HEAD~2..HEAD~1"]) == 0
    assert checks.main(["log", "--style-warnings", "HEAD~2..HEAD"]) == 1
