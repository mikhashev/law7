"""Live checks of migration 013 (provenance schema, issue #103).

Opt-in: the tests run only when ``LAW7_TEST_SCRATCH_DB`` names a scratch database, for example
one made with ``CREATE DATABASE law7_013_scratch TEMPLATE law7``. Without it every test in
this file skips, so CI without Docker and a local run against the working database exercise
nothing here. The variable may not name ``law7``: the tests refuse to run against the working
database, even though everything they write is rolled back. Only the database name comes from
the variable; host, port, user and password come from the pipeline settings (``DB_HOST``,
``DB_PORT``, ``DB_USER``, ``DB_PASSWORD``; see scripts/core/config.py), and ``DB_NAME`` is never
used, so a ``.env`` pointing at the working database is not followed.

Every test runs inside one transaction that is rolled back, so nothing is left behind: the
rows inserted to exercise constraints and the trigger, and the schema changes of the
idempotency test, which runs the migration's statements twice inside that transaction. A
scratch database that lacks the 013 schema fails test_migration_013_is_applied and skips the
rest (the idempotency test still runs): apply
docker/postgres/migrations/013_source_provenance.sql (docs/BACKUP_RESTORE.md).
"""

from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MIGRATION = ROOT / "docker" / "postgres" / "migrations" / "013_source_provenance.sql"

CHECK_VIOLATION = "23514"
UNIQUE_VIOLATION = "23505"

SHA_A = hashlib.sha256(b"a").hexdigest()
SHA_B = hashlib.sha256(b"b").hexdigest()

# (table, column) -> (data type, nullable)
EXPECTED_COLUMNS = {
    ("source_artifacts", "id"): ("uuid", "NO"),
    ("source_artifacts", "document_id"): ("uuid", "YES"),
    ("source_artifacts", "artifact_type"): ("text", "NO"),
    ("source_artifacts", "source_uri"): ("text", "NO"),
    ("source_artifacts", "retrieved_at"): ("timestamp with time zone", "NO"),
    ("source_artifacts", "http_status"): ("smallint", "NO"),
    ("source_artifacts", "content_type"): ("text", "YES"),
    ("source_artifacts", "content_length"): ("bigint", "YES"),
    ("source_artifacts", "source_sha256"): ("character", "NO"),
    ("source_artifacts", "source_bytes_len"): ("bigint", "NO"),
    ("source_artifacts", "raw_bytes"): ("bytea", "YES"),
    ("source_artifacts", "bytes_uri"): ("text", "YES"),
    ("source_artifacts", "superseded_by"): ("uuid", "YES"),
    ("source_retrievals", "id"): ("uuid", "NO"),
    ("source_retrievals", "requested_uri"): ("text", "NO"),
    ("source_retrievals", "artifact_type"): ("text", "NO"),
    ("source_retrievals", "document_id"): ("uuid", "YES"),
    ("source_retrievals", "attempted_at"): ("timestamp with time zone", "NO"),
    ("source_retrievals", "http_status"): ("smallint", "YES"),
    ("source_retrievals", "error"): ("text", "YES"),
    ("source_retrievals", "artifact_id"): ("uuid", "YES"),
    ("signature_checks", "id"): ("uuid", "NO"),
    ("signature_checks", "content_artifact_id"): ("uuid", "NO"),
    ("signature_checks", "signature_artifact_id"): ("uuid", "YES"),
    ("signature_checks", "signature_served"): ("boolean", "NO"),
    ("signature_checks", "content_bound"): ("text", "NO"),
    ("signature_checks", "chain_validation"): ("text", "NO"),
    ("signature_checks", "signer_authority"): ("text", "NO"),
    ("signature_checks", "signer_observed"): ("jsonb", "YES"),
    ("signature_checks", "verifier_id"): ("text", "NO"),
    ("signature_checks", "verifier_version"): ("text", "NO"),
    ("signature_checks", "verified_at"): ("timestamp with time zone", "NO"),
    ("document_content", "extractor_id"): ("text", "YES"),
    ("document_content", "extractor_version"): ("text", "YES"),
    ("document_content", "canonical_bytes_rule"): ("text", "YES"),
    ("document_content", "normalization_profile"): ("text", "YES"),
    ("document_content", "input_artifact_id"): ("uuid", "YES"),
    ("document_content", "derived_sha256"): ("character", "YES"),
}

PROVENANCE_COLUMNS = (
    "extractor_id",
    "extractor_version",
    "canonical_bytes_rule",
    "normalization_profile",
    "input_artifact_id",
    "derived_sha256",
)

EXPECTED_CONSTRAINTS = {
    "source_artifacts": {
        "source_artifacts_artifact_type_check",
        "source_artifacts_http_status_check",
        "source_artifacts_source_sha256_check",
        "source_artifacts_source_bytes_len_check",
        "source_artifacts_content_length_check",
        "source_artifacts_raw_bytes_len_check",
        "source_artifacts_superseded_by_check",
        "source_artifacts_superseded_by_fkey",
        "source_artifacts_document_id_fkey",
        "uq_source_artifacts_uri_type_sha256",
    },
    "source_retrievals": {
        "source_retrievals_artifact_type_check",
        "source_retrievals_artifact_id_fkey",
        "source_retrievals_document_id_fkey",
        "source_retrievals_artifact_on_success_check",
        "source_retrievals_outcome_check",
    },
    "signature_checks": {
        "signature_checks_content_artifact_id_fkey",
        "signature_checks_signature_artifact_id_fkey",
        "signature_checks_content_bound_check",
        "signature_checks_chain_validation_check",
        "signature_checks_signer_authority_check",
        "signature_checks_served_has_signature_check",
        "signature_checks_distinct_artifacts_check",
        "signature_checks_signer_observed_check",
        "signature_checks_not_served_not_measured_check",
        "uq_signature_checks_per_verifier",
    },
    "document_content": {
        "document_content_input_artifact_id_fkey",
        "document_content_derived_sha256_check",
        "document_content_derived_sha256_rule_check",
    },
}

# One line per schema object of the provenance tables; equal before and after a re-run.
SCHEMA_SNAPSHOT_SQL = """
WITH t(rel) AS (VALUES ('source_artifacts'), ('source_retrievals'), ('signature_checks'),
                       ('document_content'))
SELECT 'col ' || c.relname || '.' || a.attname || ' ' || format_type(a.atttypid, a.atttypmod)
       || ' ' || a.attnotnull::text || ' ' || coalesce(col_description(c.oid, a.attnum), '')
FROM pg_class c JOIN t ON t.rel = c.relname
JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
UNION ALL
SELECT 'con ' || c.relname || '.' || k.conname || ' ' || pg_get_constraintdef(k.oid)
       || ' ' || k.condeferrable::text || ' ' || k.condeferred::text
FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid JOIN t ON t.rel = c.relname
UNION ALL
SELECT 'idx ' || i.indexname || ' ' || i.indexdef
FROM pg_indexes i JOIN t ON t.rel = i.tablename WHERE i.schemaname = 'public'
UNION ALL
SELECT 'trg ' || g.tgname || ' ' || pg_get_triggerdef(g.oid)
FROM pg_trigger g JOIN pg_class c ON c.oid = g.tgrelid JOIN t ON t.rel = c.relname
WHERE NOT g.tgisinternal
ORDER BY 1
"""


SCRATCH_DB_VARIABLE = "LAW7_TEST_SCRATCH_DB"
WORKING_DB = "law7"

pytestmark = pytest.mark.skipif(
    not os.environ.get(SCRATCH_DB_VARIABLE, "").strip(),
    reason=f"opt-in: set {SCRATCH_DB_VARIABLE} to the name of a scratch database",
)


def scratch_database_name() -> str:
    """The scratch database named by the opt-in variable.

    Skips when the variable is unset or empty and refuses (fails) when it names the working
    database. Connects to nothing: scripts/test/test_source_provenance_sql.py runs it offline.
    """
    name = os.environ.get(SCRATCH_DB_VARIABLE, "").strip()
    if not name:
        pytest.skip(f"opt-in: set {SCRATCH_DB_VARIABLE} to the name of a scratch database")
    if name.lower() == WORKING_DB:
        pytest.fail(
            f"{SCRATCH_DB_VARIABLE}={name!r} names the working database; "
            "use a scratch copy (CREATE DATABASE <name> TEMPLATE law7)",
            pytrace=False,
        )
    return name


@pytest.fixture(scope="module")
def engine():
    """An engine bound to the scratch database only, never to ``DB_NAME``."""
    name = scratch_database_name()
    try:
        from sqlalchemy import create_engine
        from sqlalchemy.engine import URL

        from scripts.core import config
    except Exception as exc:  # pragma: no cover - import environment dependent
        pytest.skip(f"database client unavailable: {exc}")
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
def db(engine):
    """A connection to the scratch database inside a transaction that is always rolled back."""
    from sqlalchemy import text

    try:
        connection = engine.connect()
        current = connection.execute(text("SELECT current_database()")).scalar()
        connection.rollback()
    except Exception as exc:
        pytest.skip(f"scratch database not reachable: {exc}")
    if current.lower() == WORKING_DB:  # belt and braces: never the working database
        connection.close()
        pytest.fail(f"connected to {current!r}, refusing", pytrace=False)
    transaction = connection.begin()
    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()


@pytest.fixture
def conn(db):
    """``db`` with the 013 schema present; without it only test_migration_013_is_applied fails."""
    global _REASON_COLUMN
    if _sql(db, "SELECT to_regclass('public.source_artifacts')").scalar() is None:
        pytest.skip("migration 013 not applied to this database")
    _REASON_COLUMN = (
        _sql(
            db,
            "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'"
            " AND table_name = 'signature_checks' AND column_name = 'reason'",
        ).scalar()
        is not None
    )
    return db


# Columns that later migrations add to the 013 tables: allowed, not required, here.
LATER_COLUMNS = {("signature_checks", "reason")}  # 014_signature_check_reason.sql
# Whether this database has migration 014, whose constraint needs a reason exactly when a
# check is not content_bound; set by the conn fixture.
_REASON_COLUMN = False


def _sql(conn, statement: str, **params):
    from sqlalchemy import text

    return conn.execute(text(statement), params)


def _expect_violation(
    conn, code: str, statement: str, *, constraint: str | None = None, **params
) -> None:
    """Expect ``statement`` to fail with SQLSTATE ``code`` (and, if given, on ``constraint``)."""
    from sqlalchemy.exc import IntegrityError

    savepoint = conn.begin_nested()
    with pytest.raises(IntegrityError) as raised:
        _sql(conn, statement, **params)
    savepoint.rollback()
    assert raised.value.orig.pgcode == code, raised.value.orig
    if constraint is not None:
        assert raised.value.orig.diag.constraint_name == constraint, raised.value.orig


def _document(conn) -> str:
    eo = f"test-013-{uuid.uuid4().hex[:20]}"
    keyed = _sql(
        conn,
        "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'"
        " AND table_name = 'documents' AND column_name = 'source_doc_id'",
    ).scalar()
    if not keyed:  # a database migration 016 has not run on
        statement = "INSERT INTO documents (eo_number) VALUES (:eo) RETURNING id"
    else:  # 016: a record of the portal names its key (ADR 0004 D3)
        statement = (
            "INSERT INTO documents (eo_number, country_id, source_id, source_doc_id,"
            " source_doc_id_kind) SELECT :eo, id, 'publication.pravo.gov.ru', :eo, 'native'"
            " FROM countries WHERE code = 'RU' RETURNING id"
        )
    return str(_sql(conn, statement, eo=eo).scalar_one())


def _artifact(conn, document_id=None, artifact_type="pdf_as_published", sha=SHA_A, **extra):
    values = {
        "document_id": document_id,
        "artifact_type": artifact_type,
        "source_uri": extra.pop("source_uri", f"https://example.org/file/{uuid.uuid4().hex}"),
        "retrieved_at": "2026-12-17T00:00:00Z",
        "http_status": 200,
        "source_sha256": sha,
        "source_bytes_len": 1,
    }
    values.update(extra)
    columns = ", ".join(values)
    placeholders = ", ".join(f":{c}" for c in values)
    return str(
        _sql(
            conn,
            f"INSERT INTO source_artifacts ({columns}) VALUES ({placeholders}) RETURNING id",
            **values,
        ).scalar_one()
    )


def _artifact_insert_sql(**overrides) -> tuple[str, dict]:
    values = {
        "artifact_type": "pdf_as_published",
        "source_uri": f"https://example.org/file/{uuid.uuid4().hex}",
        "retrieved_at": "2026-12-17T00:00:00Z",
        "http_status": 200,
        "source_sha256": SHA_A,
        "source_bytes_len": 1,
    }
    values.update(overrides)
    columns = ", ".join(values)
    placeholders = ", ".join(f":{c}" for c in values)
    return f"INSERT INTO source_artifacts ({columns}) VALUES ({placeholders})", values


def _check_sql(**overrides) -> tuple[str, dict]:
    values = {
        "signature_served": True,
        "content_bound": "content_bound",
        "chain_validation": "not_performed",
        "signer_authority": "observed",
        "signer_observed": '{"subject": "test"}',
        "verifier_id": "verify_sig",
        "verifier_version": "0.0.0-test",
        "verified_at": "2026-12-17T00:00:00Z",
    }
    values.update(overrides)
    if _REASON_COLUMN and "reason" not in values:  # migration 014 applied
        values["reason"] = None if values["content_bound"] == "content_bound" else "test_reason"
    columns = ", ".join(values)
    placeholders = ", ".join(f":{c}" for c in values)
    return f"INSERT INTO signature_checks ({columns}) VALUES ({placeholders})", values


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------


def test_migration_013_is_applied(db):
    missing = [
        table
        for table in ("source_artifacts", "source_retrievals", "signature_checks")
        if _sql(db, f"SELECT to_regclass('public.{table}')").scalar() is None
    ]
    assert not missing, (
        f"{missing} missing: apply docker/postgres/migrations/013_source_provenance.sql "
        "(docs/BACKUP_RESTORE.md, Post-Restore Migrations)"
    )


def test_columns_exist_with_types_and_nullability(conn):
    rows = _sql(
        conn,
        "SELECT table_name, column_name, data_type, is_nullable FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name IN "
        "('source_artifacts', 'source_retrievals', 'signature_checks', 'document_content')",
    ).all()
    actual = {(r[0], r[1]): (r[2], r[3]) for r in rows}
    wrong = {k: (v, actual.get(k)) for k, v in EXPECTED_COLUMNS.items() if actual.get(k) != v}
    assert not wrong, f"expected vs actual: {wrong}"
    for table in ("source_artifacts", "source_retrievals", "signature_checks"):
        extra = (
            {c for (t, c) in actual if t == table}
            - {c for (t, c) in EXPECTED_COLUMNS if t == table}
            - {c for (t, c) in LATER_COLUMNS if t == table}
        )
        assert not extra, f"{table} has unexpected columns {extra}"


def test_every_new_column_and_table_has_a_comment(conn):
    rows = _sql(
        conn,
        "SELECT c.relname, a.attname, col_description(c.oid, a.attnum) FROM pg_class c "
        "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped "
        "WHERE c.relname IN ('source_artifacts', 'source_retrievals', 'signature_checks', "
        "'document_content') AND c.relkind = 'r'",
    ).all()
    comments = {(r[0], r[1]): r[2] for r in rows}
    missing = [k for k in EXPECTED_COLUMNS if not comments.get(k)]
    assert not missing, f"no comment on {missing}"
    text_hash = comments[("document_content", "text_hash")] or ""
    assert "MD5" in text_hash and "SHA-256" in text_hash and "Not provenance" in text_hash
    for table in ("source_artifacts", "source_retrievals", "signature_checks"):
        assert _sql(conn, f"SELECT obj_description('{table}'::regclass, 'pg_class')").scalar()


def test_constraints_indexes_and_trigger_exist(conn):
    for table, expected in EXPECTED_CONSTRAINTS.items():
        names = set(
            _sql(
                conn,
                "SELECT conname FROM pg_constraint WHERE conrelid = CAST(:t AS regclass)",
                t=table,
            ).scalars()
        )
        assert expected <= names, f"{table} lacks {expected - names}"
    nulls_not_distinct = _sql(
        conn,
        "SELECT i.indnullsnotdistinct FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
        "WHERE c.relname = 'uq_signature_checks_per_verifier'",
    ).scalar_one()
    assert nulls_not_distinct is True
    current = _sql(
        conn,
        "SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_source_artifacts_current_per_document'",
    ).scalar_one()
    assert "UNIQUE" in current and "(document_id, artifact_type)" in current
    assert "superseded_by IS NULL" in current and "document_id IS NOT NULL" in current
    deferred = _sql(
        conn,
        "SELECT condeferrable AND condeferred FROM pg_constraint "
        "WHERE conname = 'source_artifacts_superseded_by_fkey'",
    ).scalar_one()
    assert deferred is True
    trigger = _sql(
        conn,
        "SELECT pg_get_triggerdef(oid) FROM pg_trigger "
        "WHERE tgname = 'document_content_clear_stale_provenance'",
    ).scalar_one()
    assert "BEFORE UPDATE ON public.document_content FOR EACH ROW" in trigger


# ---------------------------------------------------------------------------
# Negative cases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"http_status": 404},
        {"http_status": 206},
        {"artifact_type": "pdf"},
        {"source_sha256": SHA_A.upper()},
        {"source_sha256": "z" * 64},
        {"source_bytes_len": -1},
        {"content_length": 2},
        {"raw_bytes": b"ab"},
    ],
    ids=lambda o: next(iter(o)) + "=" + str(next(iter(o.values())))[:12],
)
def test_source_artifact_rejects(conn, overrides):
    statement, params = _artifact_insert_sql(**overrides)
    _expect_violation(conn, CHECK_VIOLATION, statement, **params)


def test_source_artifact_rejects_bad_sha256_length(conn):
    from sqlalchemy.exc import DataError

    statement, params = _artifact_insert_sql(source_sha256=SHA_A + "0")
    savepoint = conn.begin_nested()
    with pytest.raises(DataError):
        _sql(conn, statement, **params)
    savepoint.rollback()
    statement, params = _artifact_insert_sql(source_sha256=SHA_A[:-1])
    _expect_violation(conn, CHECK_VIOLATION, statement, **params)


def test_source_artifact_accepts_matching_lengths(conn):
    _artifact(conn, content_length=1, raw_bytes=b"a")


def test_source_artifact_rejects_superseding_itself(conn):
    artifact = _artifact(conn)
    _expect_violation(
        conn,
        CHECK_VIOLATION,
        "UPDATE source_artifacts SET superseded_by = id WHERE id = :id",
        id=artifact,
    )


def test_two_current_versions_of_one_document_and_type_are_rejected(conn):
    document = _document(conn)
    _artifact(conn, document, sha=SHA_A)
    statement, params = _artifact_insert_sql(document_id=document, source_sha256=SHA_B)
    _expect_violation(conn, UNIQUE_VIOLATION, statement, **params)
    # A different artifact type of the same document is its own current version.
    _artifact(conn, document, artifact_type="detached_signature", sha=SHA_B)
    # Unlinked artifacts are not limited.
    _artifact(conn, None, sha=SHA_A)
    _artifact(conn, None, sha=SHA_B)


def test_same_bytes_at_the_same_uri_are_one_row(conn):
    _artifact(conn, source_uri="https://example.org/file/same")
    statement, params = _artifact_insert_sql(source_uri="https://example.org/file/same")
    _expect_violation(conn, UNIQUE_VIOLATION, statement, **params)


def test_replacement_keeps_both_versions(conn):
    """The old row is marked and the new one inserted in one transaction (deferred FK)."""
    document = _document(conn)
    old = _artifact(conn, document, sha=SHA_A, source_uri="https://example.org/file/x")
    new = str(uuid.uuid4())
    _sql(conn, "UPDATE source_artifacts SET superseded_by = :new WHERE id = :old", new=new, old=old)
    _artifact(conn, document, sha=SHA_B, source_uri="https://example.org/file/x", id=new)
    _sql(conn, "SET CONSTRAINTS ALL IMMEDIATE")
    rows = _sql(
        conn,
        "SELECT source_sha256, superseded_by FROM source_artifacts WHERE document_id = :d "
        "ORDER BY superseded_by NULLS LAST",
        d=document,
    ).all()
    assert [(r[0], r[1] and str(r[1])) for r in rows] == [(SHA_A, new), (SHA_B, None)]


SIG = "<signature artifact>"
NOT_MEASURED = {
    "content_bound": "not_measured",
    "signer_authority": "not_measured",
    "signer_observed": None,
}
SIGNER_RULE = "signature_checks_signer_observed_check"
NOT_SERVED_RULE = "signature_checks_not_served_not_measured_check"


@pytest.mark.parametrize(
    "overrides, constraint",
    [
        (
            {
                "signature_served": False,
                "content_bound": "content_bound",
                "signer_authority": "not_measured",
                "signer_observed": None,
            },
            NOT_SERVED_RULE,
        ),
        (
            {"signature_served": False, "content_bound": "not_measured"},
            NOT_SERVED_RULE,
        ),
        (
            {"signature_served": False, "signature_artifact_id": SIG, **NOT_MEASURED},
            NOT_SERVED_RULE,
        ),
        ({"signature_served": True}, "signature_checks_served_has_signature_check"),
        (
            {"signature_artifact_id": SIG, "content_bound": "valid"},
            "signature_checks_content_bound_check",
        ),
        (
            {"signature_artifact_id": SIG, "chain_validation": "valid"},
            "signature_checks_chain_validation_check",
        ),
        (
            {"signature_artifact_id": SIG, "signer_authority": "trusted"},
            "signature_checks_signer_authority_check",
        ),
        ({"signature_artifact_id": SIG, "signer_observed": None}, SIGNER_RULE),
        ({"signature_artifact_id": SIG, "signer_authority": "not_measured"}, SIGNER_RULE),
        (
            {"signature_artifact_id": "<content artifact>"},
            "signature_checks_distinct_artifacts_check",
        ),
    ],
    ids=[
        "not-served-but-content-bound",
        "not-served-but-signer-observed",
        "not-served-with-signature-artifact",
        "served-without-signature-artifact",
        "bad-content-bound",
        "bad-chain-validation",
        "bad-signer-authority",
        "observed-without-signer-fields",
        "signer-fields-but-not-measured",
        "signature-is-the-content",
    ],
)
def test_signature_check_rejects(conn, overrides, constraint):
    content = _artifact(conn, sha=SHA_A)
    signature = _artifact(conn, artifact_type="detached_signature", sha=SHA_B)
    values = {"content_artifact_id": content, **overrides}
    if values.get("signature_artifact_id") == SIG:
        values["signature_artifact_id"] = signature
    elif values.get("signature_artifact_id") == "<content artifact>":
        values["signature_artifact_id"] = content
    statement, params = _check_sql(**values)
    _expect_violation(conn, CHECK_VIOLATION, statement, constraint=constraint, **params)


def test_signature_check_not_served_and_uniqueness(conn):
    content = _artifact(conn, sha=SHA_A)
    signature = _artifact(conn, artifact_type="detached_signature", sha=SHA_B)
    not_served = {"content_artifact_id": content, "signature_served": False, **NOT_MEASURED}
    statement, params = _check_sql(**not_served)
    _sql(conn, statement, **params)
    # NULLS NOT DISTINCT: a second "not served" row for the same verifier version is a duplicate.
    statement, params = _check_sql(**not_served)
    _expect_violation(conn, UNIQUE_VIOLATION, statement, **params)
    # A new verifier version checks again in a new row.
    statement, params = _check_sql(**not_served, verifier_version="0.0.1-test")
    _sql(conn, statement, **params)
    served = {"content_artifact_id": content, "signature_artifact_id": signature}
    statement, params = _check_sql(**served)
    _sql(conn, statement, **params)
    statement, params = _check_sql(**served)
    _expect_violation(conn, UNIQUE_VIOLATION, statement, **params)


def test_retrieval_log(conn):
    artifact = _artifact(conn)
    insert = (
        "INSERT INTO source_retrievals (requested_uri, artifact_type, attempted_at, http_status, "
        "error, artifact_id) VALUES ('https://example.org/file/r', 'detached_signature', "
        "'2026-12-17T00:00:00Z', :status, :error, :artifact)"
    )
    _sql(conn, insert, status=404, error=None, artifact=None)  # tried: not served
    _sql(conn, insert, status=None, error="timeout", artifact=None)  # tried: no answer
    _sql(conn, insert, status=200, error=None, artifact=artifact)  # success
    on_success = "source_retrievals_artifact_on_success_check"
    _expect_violation(
        conn,
        CHECK_VIOLATION,
        insert,
        constraint=on_success,
        status=404,
        error=None,
        artifact=artifact,
    )
    # A 200 whose download was cut short is a failed attempt: it links to no artifact.
    _sql(conn, insert, status=200, error="truncated", artifact=None)
    _expect_violation(
        conn,
        CHECK_VIOLATION,
        insert,
        constraint=on_success,
        status=200,
        error="truncated",
        artifact=artifact,
    )
    _expect_violation(
        conn,
        CHECK_VIOLATION,
        insert,
        constraint="source_retrievals_outcome_check",
        status=None,
        error=None,
        artifact=None,
    )


# ---------------------------------------------------------------------------
# document_content provenance and its trigger
# ---------------------------------------------------------------------------


def _content_with_provenance(conn) -> tuple[str, str]:
    document = _document(conn)
    artifact = _artifact(conn, document)
    _sql(
        conn,
        "INSERT INTO document_content (document_id, full_text, raw_text, extractor_id, "
        "extractor_version, canonical_bytes_rule, normalization_profile, input_artifact_id, "
        "derived_sha256) VALUES (:d, 'text', 'raw', 'pdf_text', '1.0.0', 'lf-utf8-nobom-v1', "
        "'none', :a, :h)",
        d=document,
        a=artifact,
        h=SHA_A,
    )
    return document, artifact


def _provenance(conn, document: str) -> tuple:
    columns = ", ".join(PROVENANCE_COLUMNS)
    row = _sql(
        conn, f"SELECT {columns} FROM document_content WHERE document_id = :d", d=document
    ).one()
    return tuple(None if v is None else str(v) for v in row)


def test_derived_sha256_format_is_checked(conn):
    document = _document(conn)
    _expect_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO document_content (document_id, derived_sha256) VALUES (:d, :h)",
        d=document,
        h=SHA_A.upper(),
    )


def test_derived_sha256_requires_the_rule(conn):
    document = _document(conn)
    _expect_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO document_content (document_id, derived_sha256) VALUES (:d, :h)",
        d=document,
        h=SHA_A,
    )
    document, _ = _content_with_provenance(conn)
    _expect_violation(
        conn,
        CHECK_VIOLATION,
        "UPDATE document_content SET canonical_bytes_rule = NULL WHERE document_id = :d",
        d=document,
    )


@pytest.mark.parametrize("column", ["full_text", "raw_text"])
def test_text_change_without_new_input_clears_provenance(conn, column):
    document, _ = _content_with_provenance(conn)
    _sql(
        conn, f"UPDATE document_content SET {column} = 'changed' WHERE document_id = :d", d=document
    )
    assert _provenance(conn, document) == (None,) * len(PROVENANCE_COLUMNS)


def test_text_change_with_same_input_in_the_statement_clears_provenance(conn):
    document, artifact = _content_with_provenance(conn)
    _sql(
        conn,
        "UPDATE document_content SET full_text = 'changed', input_artifact_id = :a "
        "WHERE document_id = :d",
        d=document,
        a=artifact,
    )
    assert _provenance(conn, document) == (None,) * len(PROVENANCE_COLUMNS)


def test_text_change_with_null_input_clears_provenance(conn):
    """Setting input_artifact_id to NULL is not a new input: the old provenance must go."""
    document, _ = _content_with_provenance(conn)
    _sql(
        conn,
        "UPDATE document_content SET full_text = 'changed', input_artifact_id = NULL "
        "WHERE document_id = :d",
        d=document,
    )
    assert _provenance(conn, document) == (None,) * len(PROVENANCE_COLUMNS)


def test_text_change_with_first_input_keeps_provenance(conn):
    """NULL -> A1 together with the text: the new provenance is kept."""
    document = _document(conn)
    _sql(
        conn,
        "INSERT INTO document_content (document_id, full_text) VALUES (:d, 'unanchored')",
        d=document,
    )
    artifact = _artifact(conn, document)
    _sql(
        conn,
        "UPDATE document_content SET full_text = 'derived', input_artifact_id = :a, "
        "extractor_id = 'pdf_text', extractor_version = '1.0.0', "
        "canonical_bytes_rule = 'lf-utf8-nobom-v1', normalization_profile = 'none', "
        "derived_sha256 = :h WHERE document_id = :d",
        d=document,
        a=artifact,
        h=SHA_A,
    )
    assert _provenance(conn, document) == (
        "pdf_text",
        "1.0.0",
        "lf-utf8-nobom-v1",
        "none",
        artifact,
        SHA_A,
    )


def test_same_input_reextraction_in_two_statements_keeps_provenance(conn):
    """The ADR's two-step path: change the text, then record provenance without a text change."""
    document, artifact = _content_with_provenance(conn)
    _sql(conn, "UPDATE document_content SET full_text = 'v2' WHERE document_id = :d", d=document)
    assert _provenance(conn, document) == (None,) * len(PROVENANCE_COLUMNS)
    _sql(
        conn,
        "UPDATE document_content SET input_artifact_id = :a, extractor_id = 'pdf_text', "
        "extractor_version = '1.0.1', canonical_bytes_rule = 'lf-utf8-nobom-v1', "
        "normalization_profile = 'none', derived_sha256 = :h WHERE document_id = :d",
        d=document,
        a=artifact,
        h=SHA_B,
    )
    assert _provenance(conn, document) == (
        "pdf_text",
        "1.0.1",
        "lf-utf8-nobom-v1",
        "none",
        artifact,
        SHA_B,
    )


def test_text_change_with_new_input_keeps_provenance(conn):
    """A1 -> A2 together with the text: the new provenance is kept."""
    document, _ = _content_with_provenance(conn)
    newer = _artifact(conn, None, sha=SHA_B)
    _sql(
        conn,
        "UPDATE document_content SET full_text = 'changed', input_artifact_id = :a, "
        "extractor_version = '1.0.1', derived_sha256 = :h WHERE document_id = :d",
        d=document,
        a=newer,
        h=SHA_B,
    )
    assert _provenance(conn, document) == (
        "pdf_text",
        "1.0.1",
        "lf-utf8-nobom-v1",
        "none",
        newer,
        SHA_B,
    )


def test_update_without_text_change_keeps_provenance(conn):
    document, artifact = _content_with_provenance(conn)
    _sql(conn, "UPDATE document_content SET pdf_url = 'x' WHERE document_id = :d", d=document)
    _sql(conn, "UPDATE document_content SET full_text = 'text' WHERE document_id = :d", d=document)
    assert _provenance(conn, document) == (
        "pdf_text",
        "1.0.0",
        "lf-utf8-nobom-v1",
        "none",
        artifact,
        SHA_A,
    )


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------


def test_migration_is_idempotent(db):
    conn = db
    sql = MIGRATION.read_bytes().decode("utf-8")
    # The statements between the migration's own BEGIN; and COMMIT;, run inside the test's
    # transaction so the rollback undoes them.
    body = sql.split("\nBEGIN;\n", 1)[1].rsplit("\nCOMMIT;", 1)[0]

    def snapshot():
        return _sql(conn, SCHEMA_SNAPSHOT_SQL).scalars().all()

    conn.exec_driver_sql(body)
    first = snapshot()
    conn.exec_driver_sql(body)
    assert snapshot() == first
    assert any(line.startswith("con source_artifacts.") for line in first)
