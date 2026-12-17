"""Live checks of migration 014 (signature check reason, issue #104).

Opt-in like scripts/test/db/test_source_provenance_live.py: runs only when
``LAW7_TEST_SCRATCH_DB`` names a scratch database, refuses the working ``law7`` database, and
rolls every test back, the schema changes of the re-run tests included.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MIGRATION = ROOT / "docker" / "postgres" / "migrations" / "014_signature_check_reason.sql"
SCRATCH_DB_VARIABLE = "LAW7_TEST_SCRATCH_DB"
WORKING_DB = "law7"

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
        present = connection.execute(text("SELECT to_regclass('public.signature_checks')")).scalar()
        connection.rollback()
    except Exception as exc:
        pytest.skip(f"scratch database not reachable: {exc}")
    if current.lower() == WORKING_DB:
        connection.close()
        pytest.fail(f"connected to {current!r}, refusing", pytrace=False)
    if present is None:
        connection.close()
        pytest.skip("migration 013 not applied to this database")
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


def _snapshot(conn):
    return (
        _sql(
            conn,
            "SELECT a.attname || format_type(a.atttypid, a.atttypmod) FROM pg_attribute a"
            " WHERE a.attrelid = 'signature_checks'::regclass AND a.attnum > 0"
            " AND NOT a.attisdropped UNION ALL SELECT conname || pg_get_constraintdef(oid)"
            " FROM pg_constraint WHERE conrelid = 'signature_checks'::regclass ORDER BY 1",
        )
        .scalars()
        .all()
    )


def test_migration_014_is_applied(conn):
    assert (
        _sql(
            conn,
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
            " WHERE conname = 'signature_checks_reason_check'",
        ).scalar()
        == "CHECK (((content_bound = 'content_bound'::text) = (reason IS NULL)))"
    )


def test_a_second_run_changes_nothing(conn):
    _run(conn)
    before = _snapshot(conn)
    _run(conn)
    assert _snapshot(conn) == before


def test_rows_checked_before_014_get_an_honest_reason(conn):
    """Simulates a database whose checks predate 014: the column without the constraint."""
    _run(conn)
    _sql(conn, "ALTER TABLE signature_checks DROP CONSTRAINT signature_checks_reason_check")
    document, other = _sql(conn, "SELECT id FROM documents ORDER BY id LIMIT 2").scalars().all()
    ids = []
    for doc, kind in ((document, "pdf_as_published"), (other, "pdf_as_published")):
        ids.append(
            _sql(
                conn,
                "INSERT INTO source_artifacts (document_id, artifact_type, source_uri,"
                " retrieved_at, http_status, source_sha256, source_bytes_len)"
                " VALUES (:d, :t, 'http://portal.test/' || :d, now(), 200, :h, 1) RETURNING id",
                d=doc,
                t=kind,
                h=("a" if doc == document else "b") * 64,
            ).scalar()
        )
    sig = _sql(
        conn,
        "INSERT INTO source_artifacts (artifact_type, source_uri, retrieved_at, http_status,"
        " source_sha256, source_bytes_len) VALUES ('detached_signature', 'http://portal.test/s',"
        " now(), 200, :h, 1) RETURNING id",
        h="c" * 64,
    ).scalar()
    common = "chain_validation, verifier_id, verifier_version, verified_at"
    _sql(
        conn,
        f"INSERT INTO signature_checks (content_artifact_id, signature_artifact_id,"
        f" signature_served, content_bound, signer_authority, {common}) VALUES"
        f" (:a, NULL, false, 'not_measured', 'not_measured', 'not_performed', 'v', '0', now()),"
        f" (:b, :s, true, 'not_bound', 'not_measured', 'not_performed', 'v', '0', now())",
        a=ids[0],
        b=ids[1],
        s=sig,
    )
    _run(conn)
    reasons = _sql(
        conn, "SELECT signature_served, reason FROM signature_checks WHERE verifier_id = 'v'"
    ).all()
    assert sorted(tuple(r) for r in reasons) == [
        (False, "signature_not_served"),
        (True, "not_recorded"),
    ]
