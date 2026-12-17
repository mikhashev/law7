"""Canonical bytes rule and extractor determinism (issue #101, ROADMAP Stage 3 item 1)."""

import hashlib
import json
import shutil
import subprocess
from importlib import import_module
from pathlib import Path

import pytest

from scripts.core.canonical_bytes import CANONICAL_BYTES_RULE, canonical_bytes, canonical_sha256

importer_module = import_module("scripts.import.import_base_code")

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).parent / "fixtures" / "kremlin_koap_page12_excerpt.html"
# sha256 of the fixture's committed (LF) bytes. A checkout that rewrites line endings
# (core.autocrlf=true without .gitattributes) changes it, and this pin goes red.
FIXTURE_SHA256 = "6aae5ef3e19fe45f8e0e7b61721be481b87ebc565097a045ff30c5a640d2fd5d"


def extract(html: str) -> bytes:
    """Run the kremlin article extractor and serialise its output as canonical derived text."""
    with importer_module.BaseCodeImporter() as importer:
        result = importer.parse_kremlin_html(html, "KoAP_RF")
    text = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    return canonical_bytes(text)


def test_rule_identifier_is_pinned():
    assert CANONICAL_BYTES_RULE == "lf-utf8-nobom-v1"


def test_fixture_checks_out_byte_for_byte():
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == FIXTURE_SHA256, (
        "fixture bytes differ from the committed LF bytes; a clone made before .gitattributes "
        "keeps CRLF working copies: re-checkout it on a clean tree (commit or stash first: "
        "git rm -rq --cached . && git reset -q --hard), or for this one file: "
        "rm <file> && git checkout -- <file>"
    )


def test_extractor_runs_twice_to_identical_bytes():
    html = FIXTURE.read_bytes().decode("utf-8")
    first, second = extract(html), extract(html)
    assert first == second
    assert hashlib.sha256(first).hexdigest() == hashlib.sha256(second).hexdigest()
    assert b"\r" not in first
    assert not first.startswith(b"\xef\xbb\xbf")
    first.decode("utf-8")


@pytest.mark.parametrize("variant", ["crlf", "bom", "bom+crlf"])
def test_neighbouring_inputs_canonicalise_to_the_same_bytes(variant):
    raw = FIXTURE.read_bytes()
    changed = raw
    if "crlf" in variant:
        changed = changed.replace(b"\n", b"\r\n")
    if "bom" in variant:
        changed = b"\xef\xbb\xbf" + changed
    assert changed != raw
    assert canonical_bytes(changed) == canonical_bytes(raw)
    assert canonical_sha256(changed) == canonical_sha256(raw)
    # The extractor itself must not depend on line endings or a BOM in its input.
    assert extract(changed.decode("utf-8")) == extract(raw.decode("utf-8"))


def test_rule_edges():
    assert canonical_bytes("a\rb\r\nc\n") == b"a\nb\nc\n"
    # Only a leading BOM is an encoding mark; U+FEFF inside the text is content.
    assert canonical_bytes("\ufeffa\ufeffb") == "a\ufeffb".encode("utf-8")
    assert canonical_bytes("без перевода строки") == "без перевода строки".encode("utf-8")
    with pytest.raises(UnicodeDecodeError):
        canonical_bytes("Статья".encode("cp1251"))


def check_attr(path: str) -> dict[str, str]:
    out = subprocess.run(
        ["git", "check-attr", "text", "eol", "binary", "--", path],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {line.split(": ")[1]: line.split(": ")[2] for line in out.splitlines()}


@pytest.mark.skipif(
    shutil.which("git") is None or not (REPO_ROOT / ".git").exists(),
    reason="needs a git checkout",
)
@pytest.mark.parametrize(
    "path,expected",
    [
        ("scripts/test/fixtures/official/response.json", {"text": "unset"}),
        ("scripts/test/fixtures/official/response.xml", {"text": "unset"}),
        ("publication.pdf", {"text": "unset", "binary": "set"}),
        ("publication.sig", {"text": "unset", "binary": "set"}),
        ("scripts/core/canonical_bytes.py", {"text": "auto", "eol": "lf"}),
        ("docker/backup.sh", {"text": "set", "eol": "lf"}),
    ],
)
def test_gitattributes_rules(path, expected):
    attrs = check_attr(path)
    assert {key: attrs[key] for key in expected} == expected
