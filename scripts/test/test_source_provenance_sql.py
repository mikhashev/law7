"""Offline checks of migration 013 (provenance schema, issue #103).

The live checks are in scripts/test/db/test_source_provenance_live.py and skip without a
database. These parse the SQL text so CI exercises something: the file exists under a free
prefix, init.sql mirrors it statement for statement, it only uses idempotent statements, it
backfills nothing, and every new column carries a comment.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "docker" / "postgres" / "migrations"
MIGRATION = MIGRATIONS / "013_source_provenance.sql"
LIVE_TESTS = Path(__file__).resolve().parent / "db" / "test_source_provenance_live.py"
INIT_SQL = ROOT / "docker" / "postgres" / "init.sql"

NEW_TABLES = ("source_artifacts", "source_retrievals", "signature_checks")
NEW_DOCUMENT_CONTENT_COLUMNS = (
    "extractor_id",
    "extractor_version",
    "canonical_bytes_rule",
    "normalization_profile",
    "input_artifact_id",
    "derived_sha256",
)


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def migration_body(sql: str) -> str:
    """The statements between the migration's own BEGIN; and COMMIT;."""
    match = re.search(r"^BEGIN;\n(.*)^COMMIT;\n?\Z", sql, re.S | re.M)
    assert match, "013 must wrap its statements in one BEGIN; ... COMMIT;"
    return match.group(1).strip("\n")


def _strip_comments(sql: str) -> str:
    """Drop ``--`` comments, keeping string literals (which may hold ``--``) intact."""
    return _scan(sql, keep_strings=True)


def _code_only(sql: str) -> str:
    """Drop ``--`` comments and the contents of string literals: what is left is code."""
    return _scan(sql, keep_strings=False)


def _scan(sql: str, keep_strings: bool) -> str:
    out: list[str] = []
    i = 0
    while i < len(sql):
        if sql.startswith("--", i):
            end = sql.find("\n", i)
            i = len(sql) if end == -1 else end
        elif sql[i] == "'":
            j = i + 1
            while True:
                j = sql.index("'", j)
                if sql.startswith("''", j):
                    j += 2
                    continue
                break
            out.append(sql[i : j + 1] if keep_strings else "''")
            i = j + 1
        else:
            out.append(sql[i])
            i += 1
    return "".join(out)


def _table_columns(body: str, table: str) -> list[str]:
    match = re.search(
        rf"CREATE TABLE IF NOT EXISTS {table} \((.*?)\n\);", _strip_comments(body), re.S
    )
    assert match, f"no CREATE TABLE IF NOT EXISTS {table}"
    columns = []
    for line in match.group(1).splitlines():
        m = re.match(r"^  ([a-z_][a-z0-9_]*) ", line)
        if m:
            columns.append(m.group(1))
    return columns


@pytest.fixture(scope="module")
def sql() -> str:
    return _read(MIGRATION)


@pytest.fixture(scope="module")
def body(sql: str) -> str:
    return migration_body(sql)


def test_migration_013_exists_and_owns_its_prefix():
    assert MIGRATION.is_file()
    assert [p.name for p in MIGRATIONS.glob("013_*.sql")] == [MIGRATION.name]


def test_init_sql_mirrors_the_migration_statement_for_statement(body: str):
    assert body in _read(
        INIT_SQL
    ), "docker/postgres/init.sql must contain the body of 013_source_provenance.sql verbatim"


def test_only_idempotent_statements(body: str):
    code = _code_only(body)
    assert not re.search(r"CREATE TABLE (?!IF NOT EXISTS)", code)
    assert not re.search(r"CREATE (UNIQUE )?INDEX (?!IF NOT EXISTS)", code)
    assert not re.search(r"ADD COLUMN (?!IF NOT EXISTS)", code)
    assert not re.search(r"CREATE (FUNCTION|TRIGGER)", code)
    assert "CREATE OR REPLACE FUNCTION document_content_clear_stale_provenance()" in code
    assert "CREATE OR REPLACE TRIGGER document_content_clear_stale_provenance" in code
    assert not re.search(r"\bDROP\b", code)
    # ADD CONSTRAINT only inside a DO block that first checks pg_constraint.
    for match in re.finditer(r"ADD CONSTRAINT (\w+)", code):
        block_start = code.rfind("DO $$", 0, match.start())
        assert block_start != -1, match.group(1)
        guard = code[block_start : match.start()]
        assert "IF NOT EXISTS" in guard and "FROM pg_constraint" in guard, match.group(1)


def test_no_backfill(body: str):
    code = _code_only(body).replace("BEFORE UPDATE ON", "").replace("ON DELETE SET NULL", "")
    for statement in ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "COPY"):
        assert not re.search(rf"\b{statement}\b", code), statement


@pytest.mark.parametrize("table", NEW_TABLES)
def test_every_column_of_a_new_table_has_a_comment(body: str, table: str):
    columns = _table_columns(body, table)
    assert "id" in columns and len(columns) > 3
    missing = [c for c in columns if f"COMMENT ON COLUMN {table}.{c} IS" not in body]
    assert not missing, f"{table}: no COMMENT for {missing}"
    assert f"COMMENT ON TABLE {table} IS" in body


def test_new_document_content_columns_are_nullable_and_commented(body: str):
    for column in NEW_DOCUMENT_CONTENT_COLUMNS:
        add = re.search(
            rf"ALTER TABLE document_content ADD COLUMN IF NOT EXISTS {column} ([^;]*);", body
        )
        assert add, column
        assert "NOT NULL" not in add.group(1) and "DEFAULT" not in add.group(1), column
        assert f"COMMENT ON COLUMN document_content.{column} IS" in body, column


def test_text_hash_is_documented_as_legacy_and_not_provenance(body: str):
    comment = re.search(
        r"COMMENT ON COLUMN document_content\.text_hash IS\s*'((?:[^']|'')*)';", body
    )
    assert comment
    text = comment.group(1)
    assert "MD5" in text and "SHA-256" in text and "Not provenance" in text
    # text_hash itself is untouched: only its comment changes.
    assert not re.search(
        r"\btext_hash\b", _code_only(body).replace("document_content.text_hash", "")
    )


@pytest.mark.parametrize(
    "fragment",
    [
        "CHECK (artifact_type IN ('pdf_as_published', 'detached_signature', 'api_json', "
        "'html_page'))",
        "CHECK (http_status = 200)",
        "CHECK (source_sha256 ~ '^[0-9a-f]{64}$')",
        "CHECK (derived_sha256 ~ '^[0-9a-f]{64}$')",
        "CHECK (derived_sha256 IS NULL OR canonical_bytes_rule IS NOT NULL)",
        "CHECK (source_bytes_len >= 0)",
        "CHECK (content_length IS NULL OR content_length = source_bytes_len)",
        "CHECK (raw_bytes IS NULL OR octet_length(raw_bytes) = source_bytes_len)",
        "CHECK (superseded_by IS NULL OR superseded_by <> id)",
        "UNIQUE (source_uri, artifact_type, source_sha256)",
        "ON source_artifacts (document_id, artifact_type)\n"
        "  WHERE superseded_by IS NULL AND document_id IS NOT NULL;",
        "CHECK (content_bound IN ('content_bound', 'not_bound', 'not_measured'))",
        "CHECK (chain_validation IN ('not_performed'))",
        "CHECK (signer_authority IN ('observed', 'not_measured'))",
        "CHECK (NOT signature_served OR signature_artifact_id IS NOT NULL)",
        "UNIQUE NULLS NOT DISTINCT\n"
        "    (content_artifact_id, signature_artifact_id, verifier_id, verifier_version)",
        "REFERENCES source_artifacts(id) ON DELETE SET NULL",
        "BEFORE UPDATE ON document_content",
        "AND (NEW.input_artifact_id IS NULL\n"
        "          OR NEW.input_artifact_id IS NOT DISTINCT FROM OLD.input_artifact_id) THEN",
        "CHECK (artifact_id IS NULL OR (http_status = 200 AND error IS NULL))",
        "CHECK ((signer_authority = 'observed') = (signer_observed IS NOT NULL))",
        "CHECK (signature_artifact_id IS NULL OR signature_artifact_id <> content_artifact_id)",
    ],
)
def test_key_statement_present(body: str, fragment: str):
    assert fragment in body


def test_not_served_check_forces_not_measured(body: str):
    check = re.search(
        r"CONSTRAINT signature_checks_not_served_not_measured_check\s*CHECK \((.*?)\n    \),",
        body,
        re.S,
    )
    assert check
    text = " ".join(check.group(1).split())
    assert text.startswith("signature_served OR (")
    for clause in (
        "signature_artifact_id IS NULL",
        "content_bound = 'not_measured'",
        "signer_authority = 'not_measured'",
    ):
        assert clause in text


def test_signature_served_comment_limits_false_to_404(body: str):
    comment = re.search(
        r"COMMENT ON COLUMN signature_checks\.signature_served IS\s*'((?:[^']|'')*)';", body
    )
    assert comment
    assert "404" in comment.group(1)
    assert "5xx" in comment.group(1) and "timeout" in comment.group(1)


def test_trigger_clears_every_provenance_column(body: str):
    function = re.search(
        r"CREATE OR REPLACE FUNCTION document_content_clear_stale_provenance\(\).*?\$\$ LANGUAGE plpgsql;",
        body,
        re.S,
    )
    assert function
    for column in NEW_DOCUMENT_CONTENT_COLUMNS:
        assert f"NEW.{column} := NULL;" in function.group(0), column
    assert "NEW.full_text IS DISTINCT FROM OLD.full_text" in function.group(0)
    assert "NEW.raw_text IS DISTINCT FROM OLD.raw_text" in function.group(0)


# ---------------------------------------------------------------------------
# The opt-in guard of the live tests, exercised offline (it connects to nothing)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def live_module():
    spec = importlib.util.spec_from_file_location("_source_provenance_live_guard", LIVE_TESTS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("value", [None, "", "   "])
def test_scratch_guard_skips_without_the_variable(live_module, monkeypatch, value):
    if value is None:
        monkeypatch.delenv(live_module.SCRATCH_DB_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(live_module.SCRATCH_DB_VARIABLE, value)
    with pytest.raises(pytest.skip.Exception):
        live_module.scratch_database_name()


@pytest.mark.parametrize("value", ["law7", " LAW7 ", "Law7"])
def test_scratch_guard_refuses_the_working_database(live_module, monkeypatch, value):
    monkeypatch.setenv(live_module.SCRATCH_DB_VARIABLE, value)
    with pytest.raises(pytest.fail.Exception, match="working database"):
        live_module.scratch_database_name()


@pytest.mark.parametrize("value", ["law7_013_scratch", " law7_test ", "law7x"])
def test_scratch_guard_accepts_other_names(live_module, monkeypatch, value):
    monkeypatch.setenv(live_module.SCRATCH_DB_VARIABLE, value)
    assert live_module.scratch_database_name() == value.strip()
