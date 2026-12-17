"""Live checks of the personal data guard (docker/public-dump-guard.sql), issue #104.

Opt-in like scripts/test/db/test_source_provenance_live.py: runs only when
``LAW7_TEST_SCRATCH_DB`` names a scratch database with migration 013, refuses the working
``law7`` database, and rolls every test back.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
GUARD = ROOT / "docker" / "public-dump-guard.sql"
SCRATCH_DB_VARIABLE = "LAW7_TEST_SCRATCH_DB"

pytestmark = pytest.mark.skipif(
    not os.environ.get(SCRATCH_DB_VARIABLE, "").strip(),
    reason=f"opt-in: set {SCRATCH_DB_VARIABLE} to the name of a scratch database",
)


@pytest.fixture
def conn():
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL

    from core import config

    name = os.environ[SCRATCH_DB_VARIABLE].strip()
    if name.lower() == "law7":
        pytest.fail("refusing the working database", pytrace=False)
    engine = create_engine(
        URL.create(
            "postgresql",
            username=config.DB_USER,
            password=config.DB_PASSWORD or None,
            host=config.DB_HOST,
            port=config.DB_PORT,
            database=name,
        )
    )
    try:
        connection = engine.connect()
        present = connection.execute(text("SELECT to_regclass('public.signature_checks')")).scalar()
        connection.rollback()
    except Exception as exc:
        pytest.skip(f"scratch database not reachable: {exc}")
    if present is None:
        pytest.skip("migration 013 not applied to this database")
    transaction = connection.begin()
    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()
        engine.dispose()


def _guard(conn):
    conn.exec_driver_sql("SAVEPOINT guard")
    try:
        # Through the DBAPI cursor with no parameters: the guard's RAISE formats use %.
        conn.connection.driver_connection.cursor().execute(GUARD.read_text(encoding="utf-8"))
        return None
    except Exception as exc:
        return str(exc)
    finally:
        conn.exec_driver_sql("ROLLBACK TO SAVEPOINT guard")


_SHAS = iter(f"{n:064x}" for n in range(1, 1000))


def _signature(conn, *, raw: bytes | None):
    return conn.exec_driver_sql(
        "INSERT INTO source_artifacts (artifact_type, source_uri, retrieved_at, http_status,"
        " source_sha256, source_bytes_len, raw_bytes) VALUES ('detached_signature',"
        " 'http://portal.test/guard', now(), 200, %(h)s, %(n)s, %(raw)s) RETURNING id",
        {"h": next(_SHAS), "n": len(raw) if raw else 1, "raw": raw},
    ).scalar()


def _check(conn, observed: dict):
    content = conn.exec_driver_sql(
        "INSERT INTO source_artifacts (artifact_type, source_uri, retrieved_at, http_status,"
        " source_sha256, source_bytes_len) VALUES ('pdf_as_published', 'http://portal.test/p',"
        " now(), 200, %(h)s, 1) RETURNING id",
        {"h": next(_SHAS)},
    ).scalar()
    signature = _signature(conn, raw=None)
    has_reason = conn.exec_driver_sql(
        "SELECT 1 FROM information_schema.columns WHERE table_name = 'signature_checks'"
        " AND column_name = 'reason'"
    ).scalar()
    columns = "reason, " if has_reason else ""
    values = "'signature_unparseable', " if has_reason else ""
    conn.exec_driver_sql(
        f"INSERT INTO signature_checks (content_artifact_id, signature_artifact_id,"
        f" signature_served, content_bound, {columns}chain_validation, signer_authority,"
        f" signer_observed, verifier_id, verifier_version, verified_at) VALUES (%(c)s, %(s)s,"
        f" true, 'not_measured', {values}'not_performed', 'observed', %(o)s, 'v', '0', now())",
        {"c": content, "s": signature, "o": json.dumps(observed)},
    )


ALLOWED = {
    "source_encoding": "der",
    "certificate": {
        "subject": {"O": ["Test Organisation"], "INN_LE": ["7777777777"]},
        "issuer": {"CN": ["Test CA"]},
        "cert_sha256": "f" * 64,
    },
}


def test_a_clean_database_passes(conn):
    _signature(conn, raw=None)
    _check(conn, ALLOWED)
    assert _guard(conn) is None


def test_kept_signature_bytes_are_refused(conn):
    _signature(conn, raw=b"\x30\x03\x02\x01\x01")
    assert "keep raw_bytes" in _guard(conn)


@pytest.mark.parametrize(
    "observed,named",
    [
        (ALLOWED | {"subject_cn": "x"}, "signer_observed.subject_cn"),
        ({"certificate": {"subject": {"SNILS": ["0" * 11]}}}, "subject.SNILS"),
        ({"certificate": {"subject": {"E": ["x"]}}}, "subject.E"),
        ({"certificate": {"subject": {"CN": ["x"]}}}, "subject.CN"),
        ({"certificate": {"issuer": {"SN": ["x"]}}}, "issuer.SN"),
        ({"certificate": {"subject": {"INN_LE": ["0" * 12]}}}, "subject.INN_LE is not 10 digits"),
        ({"certificate": {"sha256": "x"}}, "certificate.sha256"),
    ],
)
def test_signer_fields_outside_the_allowlist_are_refused(conn, observed, named):
    _check(conn, observed)
    assert named in _guard(conn)
