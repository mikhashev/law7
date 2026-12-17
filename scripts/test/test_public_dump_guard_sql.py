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

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / "docker" / "public-dump-guard.sql"


def _verifier():
    if "verify_sig" not in sys.modules:
        path = ROOT / "scripts" / "tools" / "provenance" / "verify_sig.py"
        spec = importlib.util.spec_from_file_location("verify_sig", path)
        module = importlib.util.module_from_spec(spec)
        sys.modules["verify_sig"] = module
        spec.loader.exec_module(module)
    return sys.modules["verify_sig"]


vs = _verifier()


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
    assert sql.count("RAISE EXCEPTION") == 2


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


def test_the_guard_is_documented():
    text = (ROOT / "docs" / "BACKUP_RESTORE.md").read_text(encoding="utf-8")
    assert "personal data guard" in text.lower() and "public-dump-guard.sql" in text
