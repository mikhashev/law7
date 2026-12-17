"""Offline checks of migration 014 (signature check reason, issue #104).

The live checks are in scripts/test/db/test_signature_check_reason_live.py and skip without a
database. These parse the SQL text: the file owns its prefix, init.sql mirrors it statement
for statement after 013, it only uses idempotent statements, its one UPDATE touches only rows
the new constraint would reject, and the restore documents list it.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "docker" / "postgres" / "migrations"
MIGRATION = MIGRATIONS / "014_signature_check_reason.sql"
INIT_SQL = ROOT / "docker" / "postgres" / "init.sql"


def _load_013_helpers():
    path = Path(__file__).resolve().parent / "test_source_provenance_sql.py"
    spec = importlib.util.spec_from_file_location("provenance_sql_013", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = _load_013_helpers()


@pytest.fixture(scope="module")
def body() -> str:
    return helpers.migration_body(MIGRATION.read_bytes().decode("utf-8"))


def test_migration_014_exists_and_owns_its_prefix():
    assert MIGRATION.is_file()
    assert [p.name for p in MIGRATIONS.glob("014_*.sql")] == [MIGRATION.name]


def test_init_sql_mirrors_the_migration_after_013(body: str):
    init = INIT_SQL.read_bytes().decode("utf-8")
    assert body in init, "init.sql must contain the body of 014 verbatim"
    body_013 = helpers.migration_body(
        (MIGRATIONS / "013_source_provenance.sql").read_bytes().decode("utf-8")
    )
    assert init.index(body_013) < init.index(body)


def test_only_idempotent_statements(body: str):
    code = helpers._code_only(body)
    assert "ADD COLUMN IF NOT EXISTS reason TEXT" in code
    assert not re.search(r"ADD COLUMN (?!IF NOT EXISTS)", code)
    assert not re.search(r"\bDROP\b|CREATE TABLE|CREATE (UNIQUE )?INDEX", code)
    for match in re.finditer(r"ADD CONSTRAINT (\w+)", code):
        block_start = code.rfind("DO $$", 0, match.start())
        assert block_start != -1, match.group(1)
        guard = code[block_start : match.start()]
        assert "IF NOT EXISTS" in guard and "FROM pg_constraint" in guard, match.group(1)


def test_the_constraint_ties_the_reason_to_the_status(body: str):
    code = helpers._strip_comments(body)
    assert re.search(
        r"ADD CONSTRAINT signature_checks_reason_check\s+"
        r"CHECK \(\(content_bound = 'content_bound'\) = \(reason IS NULL\)\);",
        code,
    )


def test_the_only_update_fills_rows_the_constraint_would_reject(body: str):
    code = helpers._strip_comments(body)
    updates = re.findall(r"UPDATE signature_checks\s+SET (.*?);", code, re.S)
    assert len(updates) == 1
    assert "WHERE reason IS NULL AND content_bound <> 'content_bound'" in updates[0]
    assert "'signature_not_served'" in updates[0] and "'not_recorded'" in updates[0]
    assert "INSERT" not in helpers._code_only(body)


def test_column_and_constraint_are_commented(body: str):
    assert "COMMENT ON COLUMN signature_checks.reason IS" in body
    assert "COMMENT ON CONSTRAINT signature_checks_reason_check ON signature_checks IS" in body


REPLACED_COMMENTS = (
    "source_artifacts.raw_bytes",
    "signature_checks.content_bound",
    "signature_checks.signer_authority",
    "signature_checks.signer_observed",
)


def _column_comment(sql: str, column: str) -> str | None:
    match = re.search(
        rf"^COMMENT ON COLUMN {re.escape(column)} IS\n  ('(?:[^']|'')*');$", sql, re.M
    )
    return match.group(1) if match else None


@pytest.mark.parametrize("column", REPLACED_COMMENTS)
def test_014_replaces_the_013_comment_instead_of_editing_013(body: str, column: str):
    """013 is merged and stays as it was: the new wording of these comments lives in 014,
    which runs after it (and after it in init.sql), so the 014 comment is the one kept."""
    body_013 = helpers.migration_body(
        (MIGRATIONS / "013_source_provenance.sql").read_bytes().decode("utf-8")
    )
    old, new = _column_comment(body_013, column), _column_comment(body, column)
    assert old is not None and new is not None
    assert old != new
    assert "docs/SCOPE.md section 1.4" in new and "SCOPE.md" not in old


@pytest.mark.parametrize(
    "document",
    [
        "docker/postgres/migrations/README.md",
        "docs/BACKUP_RESTORE.md",
        "docs/SETUP.md",
        "docs/SCOPE.md",
    ],
)
def test_the_restore_documents_name_014(document: str):
    assert "014_signature_check_reason.sql" in (ROOT / document).read_text(encoding="utf-8")


def _scope_section_1_4() -> str:
    text = (ROOT / "docs" / "SCOPE.md").read_text(encoding="utf-8")
    start = text.index("### 1.4 Signature check statuses")
    return text[start : text.index("\n## ", start)]


def test_scope_defines_every_reason_014_assigns(body: str):
    """SCOPE.md 1.4 owns the reason values, so each one 014 writes is defined there."""
    update = re.search(r"UPDATE signature_checks\s+SET (.*?);", helpers._strip_comments(body), re.S)
    assigned = set(re.findall(r"'([a-z_]+)'", update.group(1))) - {"content_bound"}
    assert assigned == {"not_recorded", "signature_not_served"}
    section = _scope_section_1_4()
    for reason in assigned:
        assert f"`{reason}`" in section, reason


def test_scope_defines_every_reason_the_verifier_names():
    if "verify_sig" not in sys.modules:
        path = ROOT / "scripts" / "tools" / "provenance" / "verify_sig.py"
        spec = importlib.util.spec_from_file_location("verify_sig", path)
        sys.modules["verify_sig"] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules["verify_sig"])
    vs = sys.modules["verify_sig"]
    reasons = {v for k, v in vars(vs).items() if k.startswith("REASON_")}
    section = _scope_section_1_4()
    assert reasons and all(f"`{r}`" in section for r in reasons), sorted(
        r for r in reasons if f"`{r}`" not in section
    )
