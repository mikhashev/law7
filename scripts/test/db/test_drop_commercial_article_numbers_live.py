"""Live checks of migration 015 (drop the article numbers of a commercial copy, issue #176).

Opt-in like scripts/test/db/test_signature_check_reason_live.py: runs only when
``LAW7_TEST_SCRATCH_DB`` names a scratch database, refuses the working ``law7`` database, and
rolls every test back, the dropped table and columns included (PostgreSQL DDL is
transactional). Each test first gives the database the objects in the shape the public backup
``law7_backup_20260211_014519`` has them, unless it tests a database without them, so the
result does not depend on whether the scratch database was copied from a restored backup or
built from init.sql.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MIGRATION = ROOT / "docker" / "postgres" / "migrations" / "015_drop_commercial_article_numbers.sql"
SCRATCH_DB_VARIABLE = "LAW7_TEST_SCRATCH_DB"
WORKING_DB = "law7"

TABLE = "article_number_reference"
SEQUENCE = "article_number_reference_id_seq"
INDEX = "idx_code_article_versions_consultant_number"
COLUMNS = ("article_number_consultant", "article_number_pattern")

pytestmark = pytest.mark.skipif(
    not os.environ.get(SCRATCH_DB_VARIABLE, "").strip(),
    reason=f"opt-in: set {SCRATCH_DB_VARIABLE} to the name of a scratch database",
)


@pytest.fixture(scope="module")
def engine():
    name = os.environ.get(SCRATCH_DB_VARIABLE, "").strip()
    if name.lower() == WORKING_DB:
        pytest.fail(f"{SCRATCH_DB_VARIABLE}={name!r} names the working database", pytrace=False)
    from sqlalchemy import create_engine
    from sqlalchemy.engine import URL

    from core import config

    url = URL.create(
        "postgresql",
        username=config.DB_USER,
        password=config.DB_PASSWORD or None,
        host=config.DB_HOST,
        port=config.DB_PORT,
        database=name,
    )
    scratch = create_engine(url)
    yield scratch
    scratch.dispose()


@pytest.fixture
def conn(engine):
    from sqlalchemy import text

    try:
        connection = engine.connect()
        current = connection.execute(text("SELECT current_database()")).scalar()
        present = connection.execute(
            text("SELECT to_regclass('public.code_article_versions')")
        ).scalar()
        connection.rollback()
    except Exception as exc:
        pytest.skip(f"scratch database not reachable: {exc}")
    if current.lower() == WORKING_DB:
        connection.close()
        pytest.fail(f"connected to {current!r}, refusing", pytrace=False)
    if present is None:
        connection.close()
        pytest.skip("no code_article_versions table: not a law7 schema")
    transaction = connection.begin()
    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()


def _sql(conn, statement, **params):
    from sqlalchemy import text

    return conn.execute(text(statement), params)


def _body() -> str:
    sql = MIGRATION.read_bytes().decode("utf-8")
    return re.search(r"^BEGIN;\n(.*)^COMMIT;\n?\Z", sql, re.S | re.M).group(1)


def _run(conn) -> None:
    conn.connection.driver_connection.cursor().execute(_body())


def _give_table(conn) -> None:
    """The table as the public backup has it: 001 and 002 applied, one row."""
    _sql(
        conn,
        f"CREATE TABLE IF NOT EXISTS {TABLE} (id SERIAL PRIMARY KEY,"
        " code_id VARCHAR(50) NOT NULL, article_number_source VARCHAR(50),"
        " article_number_consultant VARCHAR(50) NOT NULL, is_verified BOOLEAN DEFAULT false,"
        " verification_notes TEXT, created_at TIMESTAMP DEFAULT now())",
    )
    for name, definition in (
        ("idx_article_number_reference_code_id", "(code_id)"),
        ("idx_article_number_reference_consultant", "(code_id, article_number_consultant)"),
        (
            "article_number_reference_full_unique",
            "(code_id, article_number_source, article_number_consultant)",
        ),
    ):
        unique = "UNIQUE " if name.endswith("_unique") else ""
        _sql(conn, f"CREATE {unique}INDEX IF NOT EXISTS {name} ON {TABLE} {definition}")
    _sql(
        conn,
        f"INSERT INTO {TABLE} (code_id, article_number_source, article_number_consultant)"
        " VALUES ('TEST_015', '1.31', '1.3.1')",
    )


def _give_columns(conn) -> None:
    """The two columns and the index as the public backup has them on code_article_versions."""
    _sql(
        conn,
        "ALTER TABLE code_article_versions"
        " ADD COLUMN IF NOT EXISTS article_number_consultant VARCHAR(50),"
        " ADD COLUMN IF NOT EXISTS article_number_pattern VARCHAR(20)",
    )
    _sql(
        conn,
        f"CREATE INDEX IF NOT EXISTS {INDEX}"
        " ON code_article_versions (code_id, article_number_consultant)",
    )


def _present(conn) -> dict:
    """Which of the objects 015 drops this database has."""
    columns = (
        _sql(
            conn,
            "SELECT attname FROM pg_attribute WHERE attrelid = 'code_article_versions'::regclass"
            " AND attnum > 0 AND NOT attisdropped AND attname = ANY(:names)",
            names=list(COLUMNS),
        )
        .scalars()
        .all()
    )
    return {
        "table": _sql(conn, f"SELECT to_regclass('public.{TABLE}')").scalar(),
        "sequence": _sql(conn, f"SELECT to_regclass('public.{SEQUENCE}')").scalar(),
        "index": _sql(conn, f"SELECT to_regclass('public.{INDEX}')").scalar(),
        "columns": sorted(columns),
        "relations": sorted(
            _sql(
                conn,
                "SELECT relname FROM pg_class WHERE relname LIKE 'article\\_number\\_reference%'"
                " OR relname LIKE '%consultant%'",
            )
            .scalars()
            .all()
        ),
    }


GONE = {"table": None, "sequence": None, "index": None, "columns": [], "relations": []}


def _schema(conn):
    """Columns and indexes of code_article_versions plus every relation of the schema."""
    return (
        _sql(
            conn,
            "SELECT 'col ' || attname || ' ' || format_type(atttypid, atttypmod)"
            " FROM pg_attribute WHERE attrelid = 'code_article_versions'::regclass"
            " AND attnum > 0 AND NOT attisdropped"
            " UNION ALL SELECT 'idx ' || indexrelid::regclass::text FROM pg_index"
            " WHERE indrelid = 'code_article_versions'::regclass"
            " UNION ALL SELECT 'rel ' || c.relname FROM pg_class c"
            " JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public'"
            " ORDER BY 1",
        )
        .scalars()
        .all()
    )


def test_015_drops_the_table_the_columns_and_their_objects(conn):
    _give_table(conn)
    _give_columns(conn)
    before = _present(conn)
    assert before["table"] and before["sequence"] and before["index"]
    assert before["columns"] == sorted(COLUMNS)
    rows = _sql(conn, "SELECT count(*) FROM code_article_versions").scalar()
    _run(conn)
    assert _present(conn) == GONE
    assert _sql(conn, "SELECT count(*) FROM code_article_versions").scalar() == rows


def test_a_second_run_changes_nothing(conn):
    _give_table(conn)
    _give_columns(conn)
    _run(conn)
    before = _schema(conn)
    _run(conn)
    assert _schema(conn) == before
    assert _present(conn) == GONE


def test_a_database_that_never_had_them_is_unchanged(conn):
    """A fresh database built from init.sql has none of the objects: 015 is a no-op there."""
    _run(conn)  # bring a restored copy to the fresh shape first
    before = _schema(conn)
    _run(conn)
    assert _schema(conn) == before


@pytest.mark.parametrize("given", ["table only", "columns only"])
def test_a_database_with_only_part_of_them(conn, given):
    _run(conn)
    if given == "table only":
        _give_table(conn)
    else:
        _give_columns(conn)
    _run(conn)
    assert _present(conn) == GONE


def test_a_dependent_object_stops_the_migration_and_nothing_is_dropped(conn):
    """No CASCADE: a view on the table makes 015 fail instead of dropping the view too."""
    _give_table(conn)
    _give_columns(conn)
    _sql(conn, f"CREATE VIEW test_015_dependent AS SELECT code_id FROM {TABLE}")
    savepoint = conn.begin_nested()
    with pytest.raises(Exception) as raised:
        _run(conn)
    savepoint.rollback()
    # 2BP01 dependent_objects_still_exist, raised by the driver's own cursor
    assert getattr(raised.value, "pgcode", None) == "2BP01", raised.value
    after = _present(conn)
    assert after["table"] and after["columns"] == sorted(COLUMNS)
    assert _sql(conn, "SELECT to_regclass('public.test_015_dependent')").scalar()
