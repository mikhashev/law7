"""Offline checks of the personal data guard of public dumps (docker/public-dump-guard.sql).

The guard refuses a dump that keeps detached-signature bytes or signer fields outside the
allowlist of docs/SCOPE.md section 1.4. These tests keep its lists equal to the verifier's
allowlist and check that both backup scripts run it; the live test is
scripts/test/db/test_public_dump_guard_live.py.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / "docker" / "public-dump-guard.sql"


def _load(name: str, path: Path):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


PROVENANCE = ROOT / "scripts" / "tools" / "provenance"
vs = _load("verify_sig", PROVENANCE / "verify_sig.py")
cs = _load("capture_sample", PROVENANCE / "capture_sample.py")
checks = _load("git_hook_checks", ROOT / "scripts" / "tools" / "git-hooks" / "checks.py")


def _lists() -> list[set[str]]:
    sql = GUARD.read_text(encoding="utf-8")
    return [set(re.findall(r"'([^']+)'", m)) for m in re.findall(r"NOT IN \(([^)]*)\)", sql)]


def test_the_guard_lists_are_the_verifier_allowlist():
    assert _lists() == [
        set(vs.SIGNER_OBSERVED_KEYS),
        set(vs.CERTIFICATE_KEYS),
        set(vs.SUBJECT_KEYS),
        set(vs.ISSUER_KEYS),
    ]


def test_the_guard_refuses_kept_signature_bytes_and_short_or_long_inns():
    sql = GUARD.read_text(encoding="utf-8")
    assert "artifact_type = 'detached_signature' AND raw_bytes IS NOT NULL" in sql
    assert "'^[0-9]{10}$'" in sql
    assert sql.count("RAISE EXCEPTION") == 4


def _statement(sql: str, variable: str) -> str:
    match = re.search(
        rf"SELECT count\(\*\) INTO {variable} FROM source_artifacts\s+(.*?);", sql, re.S
    )
    assert match, variable
    return match.group(1)


def test_the_guard_searches_raw_bytes_of_every_type_for_the_hook_markers():
    """The same DER encodings the commit hook refuses (config.toml refuse_oids), searched in
    raw_bytes whatever the artifact type: a PDF or an API answer that embeds a certificate
    carries the same personal identifiers as a detached signature."""
    where = _statement(GUARD.read_text(encoding="utf-8"), "personal_bytes")
    assert "artifact_type" not in where
    markers = set(re.findall(r"position\(decode\('([0-9a-f]+)', 'hex'\) IN raw_bytes\) > 0", where))
    hook = {checks.der_oid(oid).hex() for oid, _ in checks.load_config().refuse_oids}
    assert markers == hook
    assert checks.der_oid("1.2.643.100.5").hex() in markers  # OGRNIP


def _bytes_uri_refused(uri: str) -> bool:
    """The guard's bytes_uri condition, evaluated in Python (a POSIX regex and split_part)."""
    where = _statement(GUARD.read_text(encoding="utf-8"), "local_uris")
    pattern = re.search(r"bytes_uri !~ '([^']+)'", where).group(1)
    assert "split_part(bytes_uri, '/', 1) <> split_part(bytes_uri, '.', 2)" in where

    def split_part(text: str, sep: str, n: int) -> str:
        parts = text.split(sep)
        return parts[n - 1] if n <= len(parts) else ""

    posix = pattern.replace("$", r"\Z")  # in PostgreSQL $ is the end of the string only
    return re.search(posix, uri) is None or split_part(uri, "/", 1) != split_part(uri, ".", 2)


HEX = "ab" * 32
USER = "<" + "user" + ">"


@pytest.mark.parametrize(
    "uri,refused",
    [
        (f"sig/{HEX}.sig", False),
        (f"pdf/{HEX}.pdf", False),
        ("file:///C:/Users/" + USER + f"/sigs/sig/{HEX}.sig", True),
        (f"/srv/law7/sig/{HEX}.sig", True),
        ("C:" + chr(92) + "sigs" + chr(92) + f"{HEX}.sig", True),
        (f"../sig/{HEX}.sig", True),
        (f"sig/{HEX}.pdf", True),  # kind and extension disagree
        (f"pdf/{HEX}.sig", True),
        (f"sig/{HEX.upper()}.sig", True),
        (f"sig/{HEX[:-2]}.sig", True),
        (f"sig/{HEX}.sig.bak", True),
        (f"sig/{HEX}.sig" + chr(10), True),
        ("", True),
    ],
)
def test_the_guard_refuses_a_bytes_uri_that_is_not_a_store_key(uri, refused):
    assert _bytes_uri_refused(uri) is refused
    try:  # the capture tool's own rule (STORE_KEY) agrees
        cs.check_bytes_uri(uri)
        tool_refuses = False
    except cs.ConstraintError:
        tool_refuses = True
    assert tool_refuses is refused


def test_backup_runs_the_guard_before_pg_dump():
    script = (ROOT / "docker" / "backup.sh").read_text(encoding="utf-8")
    main = script[script.index("main() {") :]
    assert main.index("check_public_dump_guard") < main.index("backup_postgresql")
    assert 'public-dump-guard.sql"' in script and "ON_ERROR_STOP=1" in script


def test_check_backup_runs_the_guard_on_the_dump():
    script = (ROOT / "docker" / "check-backup.sh").read_text(encoding="utf-8")
    main = script[script.index("main() {") :]
    assert "verify_public_dump_guard" in main
    assert "public-dump-guard.sql" in script
    assert "-t source_artifacts -t signature_checks" in script


def test_check_backup_restores_no_post_data():
    """Only the tables and their rows reach the throwaway database: post-data (keys, indexes,
    foreign keys such as source_artifacts.document_id -> documents) is left out."""
    script = (ROOT / "docker" / "check-backup.sh").read_text(encoding="utf-8")
    call = re.search(r"pg_restore -U law7 -d \"\$scratch\"(.*?)\"\$inside\"", script, re.S)
    assert call
    flags = call.group(1).split()
    assert "--section=pre-data" in flags and "--section=data" in flags
    assert "--section=post-data" not in flags


def test_the_guard_is_documented():
    text = (ROOT / "docs" / "BACKUP_RESTORE.md").read_text(encoding="utf-8")
    assert "personal data guard" in text.lower() and "public-dump-guard.sql" in text
