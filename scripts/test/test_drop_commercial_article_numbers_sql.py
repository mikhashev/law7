"""Offline checks of migration 015 (drop the article numbers of a commercial copy, issue #176).

The live checks are in scripts/test/db/test_drop_commercial_article_numbers_live.py and skip
without a database. These parse the SQL text: the file owns its prefix, it drops exactly the
table, sequence, index and two columns that held numbers from a commercial copy, only with
``IF EXISTS`` and never with ``CASCADE``, init.sql creates none of them (so a fresh database
already ends where 015 leaves a restored one), no code still uses them, and the restore
documents list the file.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "docker" / "postgres" / "migrations"
MIGRATION = MIGRATIONS / "015_drop_commercial_article_numbers.sql"
INIT_SQL = ROOT / "docker" / "postgres" / "init.sql"

TABLE = "article_number_reference"
COLUMNS = ("article_number_consultant", "article_number_pattern")
DROPPED = {
    ("TABLE", TABLE),
    ("SEQUENCE", "article_number_reference_id_seq"),
    ("INDEX", "idx_code_article_versions_consultant_number"),
    ("COLUMN", "code_article_versions.article_number_consultant"),
    ("COLUMN", "code_article_versions.article_number_pattern"),
}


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


def _statements(body: str) -> list[str]:
    code = helpers._code_only(body)
    return [" ".join(s.split()) for s in code.split(";") if s.strip()]


def _dropped(statement: str) -> set[tuple[str, str]]:
    match = re.fullmatch(r"DROP (TABLE|SEQUENCE|INDEX) IF EXISTS (\w+)", statement)
    if match:
        return {(match.group(1), match.group(2))}
    match = re.fullmatch(r"ALTER TABLE (\w+) (DROP COLUMN IF EXISTS \w+(?:, )?)+", statement)
    assert match, f"not a guarded DROP: {statement}"
    columns = re.findall(r"DROP COLUMN IF EXISTS (\w+)", statement)
    return {("COLUMN", f"{match.group(1)}.{c}") for c in columns}


def test_migration_015_exists_and_owns_its_prefix():
    assert MIGRATION.is_file()
    assert [p.name for p in MIGRATIONS.glob("015_*.sql")] == [MIGRATION.name]


def test_every_statement_is_a_guarded_drop_of_the_commercial_objects(body: str):
    dropped: set[tuple[str, str]] = set()
    for statement in _statements(body):
        dropped |= _dropped(statement)
    assert dropped == DROPPED


def test_never_cascades_and_changes_no_row(body: str):
    code = helpers._code_only(body).upper()
    assert "CASCADE" not in code
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|TRUNCATE|CREATE)\b", code)


def test_the_neighbouring_tables_are_not_dropped(body: str):
    """Only the commercial reference table goes: code_article_versions itself stays."""
    tables = re.findall(r"DROP TABLE IF EXISTS (\w+)", helpers._code_only(body))
    assert tables == [TABLE]


def test_init_sql_creates_none_of_the_dropped_objects():
    """A fresh database never had them, so 015 has nothing to mirror in init.sql."""
    code = helpers._code_only(INIT_SQL.read_bytes().decode("utf-8"))
    for _, name in DROPPED:
        assert name.split(".")[-1] not in code, name


SOURCE_SUFFIXES = {".py", ".ts", ".js", ".sql", ".sh"}


def _code_files():
    for top in ("scripts", "src", "docker"):
        for path in (ROOT / top).rglob("*"):
            if path.suffix not in SOURCE_SUFFIXES or not path.is_file():
                continue
            relative = path.relative_to(ROOT).as_posix()
            if relative.startswith(("scripts/test/", "src/test/", "docker/postgres/migrations/")):
                continue
            if "node_modules" in path.parts or "__pycache__" in path.parts:
                continue
            yield relative, path.read_bytes().decode("utf-8", errors="replace")


def test_no_code_still_uses_the_dropped_objects():
    """Dropping them is safe only while nothing outside tests and migrations names them."""
    names = [TABLE, *COLUMNS]
    users = [
        f"{relative}: {name}" for relative, text in _code_files() for name in names if name in text
    ]
    assert users == []


@pytest.mark.parametrize(
    "document",
    [
        "docker/postgres/migrations/README.md",
        "docs/BACKUP_RESTORE.md",
        "docs/SETUP.md",
    ],
)
def test_the_restore_documents_name_015(document: str):
    assert MIGRATION.name in (ROOT / document).read_text(encoding="utf-8")
