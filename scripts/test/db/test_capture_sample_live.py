"""Live checks that capture_sample.py writes what migration 013 accepts (issue #104).

Opt-in, like scripts/test/db/test_source_provenance_live.py: the tests run only when
``LAW7_TEST_SCRATCH_DB`` names a scratch database with migration 013 applied, refuse the
working ``law7`` database, take host, port, user and password from the pipeline settings and
never ``DB_NAME``, and roll every test back. No network: the HTTP answers are the official
fixtures served by the fake session of scripts/test/tools/test_capture_sample.py.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRATCH_DB_VARIABLE = "LAW7_TEST_SCRATCH_DB"
WORKING_DB = "law7"

pytestmark = pytest.mark.skipif(
    not os.environ.get(SCRATCH_DB_VARIABLE, "").strip(),
    reason=f"opt-in: set {SCRATCH_DB_VARIABLE} to the name of a scratch database",
)


def _offline():
    """The offline test module, for its fakes (loaded by path: it is not a package import)."""
    name = "capture_sample_offline_tests"
    if name not in sys.modules:
        path = REPO_ROOT / "scripts" / "test" / "tools" / "test_capture_sample.py"
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


@pytest.fixture(scope="module")
def engine():
    name = os.environ.get(SCRATCH_DB_VARIABLE, "").strip()
    if name.lower() == WORKING_DB:
        pytest.fail(f"{SCRATCH_DB_VARIABLE}={name!r} names the working database", pytrace=False)
    try:
        from sqlalchemy import create_engine
        from sqlalchemy.engine import URL

        from core import config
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
def conn(engine):
    from sqlalchemy import text

    try:
        connection = engine.connect()
        current = connection.execute(text("SELECT current_database()")).scalar()
        connection.rollback()
    except Exception as exc:
        pytest.skip(f"scratch database not reachable: {exc}")
    if current.lower() == WORKING_DB:
        connection.close()
        pytest.fail(f"connected to {current!r}, refusing", pytrace=False)
    schema = connection.execute(text("SELECT to_regclass('public.source_artifacts')")).scalar()
    connection.rollback()
    if schema is None:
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


def _document_ids(conn, n):
    return [r[0] for r in _sql(conn, "SELECT id::text FROM documents ORDER BY id LIMIT :n", n=n)]


def _record(conn, eo, script, *, document_id):
    t = _offline()
    clock = t.Clock()
    session = t.Session(clock, script)
    doc = t.cs.SampleDocument(document_id, eo, eo[:4], int(eo[4:8]), 1)
    record, _ = t.cs.capture_document(
        doc, t.make_fetcher(clock, session), t.cs.Settings(base_url=t.BASE), clock
    )
    return record


def _ok(eo, *, pdf=None):
    t = _offline()
    sig_uri, pdf_uri = t.uris(eo)
    return {
        sig_uri: [t.Response(data=t.body(eo, "sig"))],
        pdf_uri: [t.Response(data=pdf if pdf is not None else t.body(eo, "pdf"))],
    }


def _counts(conn, document_id):
    return _sql(
        conn,
        "SELECT (SELECT count(*) FROM source_artifacts WHERE document_id = CAST(:d AS uuid)),"
        " (SELECT count(*) FROM source_retrievals WHERE document_id = CAST(:d AS uuid)),"
        " (SELECT count(*) FROM signature_checks c JOIN source_artifacts a"
        "   ON a.id = c.content_artifact_id WHERE a.document_id = CAST(:d AS uuid))",
        d=document_id,
    ).one()


def _store(conn):
    return _offline().cs.PostgresStore(conn, commit=False)


def _immediate(conn):
    """Check the deferred foreign key now: the test transaction is never committed."""
    _sql(conn, "SET CONSTRAINTS ALL IMMEDIATE")


def test_served_content_bound_document(conn):
    t = _offline()
    [doc] = _document_ids(conn, 1)
    _store(conn).write(_record(conn, t.EO_2012, _ok(t.EO_2012), document_id=doc))
    _immediate(conn)
    assert tuple(_counts(conn, doc)) == (2, 2, 1)
    row = _sql(
        conn,
        "SELECT c.signature_served, c.content_bound, c.chain_validation, c.signer_authority,"
        " c.signer_observed->>'source_encoding', c.verifier_id, c.verifier_version,"
        " s.raw_bytes IS NOT NULL, p.raw_bytes IS NULL, p.bytes_uri IS NULL"
        " FROM signature_checks c JOIN source_artifacts p ON p.id = c.content_artifact_id"
        " JOIN source_artifacts s ON s.id = c.signature_artifact_id"
        " WHERE p.document_id = CAST(:d AS uuid)",
        d=doc,
    ).one()
    assert tuple(row) == (
        True,
        "content_bound",
        "not_performed",
        "observed",
        "base64",
        "law7.verify_sig",
        "0.1.0",
        True,
        True,
        True,
    )


def test_not_served_and_failed_and_truncated(conn):
    t = _offline()
    a, b = _document_ids(conn, 2)
    sig_uri, pdf_uri = t.uris(t.EO_2012)
    not_served = {sig_uri: [t.Response(404)], pdf_uri: [t.Response(data=t.body(t.EO_2012, "pdf"))]}
    short = [t.Response(200, b"x" * 10, length=9482) for _ in range(3)]
    failed = {sig_uri: short, pdf_uri: [t.Response(data=t.body(t.EO_2012, "pdf"))]}
    store = _store(conn)
    store.write(_record(conn, t.EO_2012, not_served, document_id=a))
    store.write(_record(conn, t.EO_2012, failed, document_id=b))
    _immediate(conn)
    assert tuple(_counts(conn, a)) == (1, 2, 1)
    assert tuple(_counts(conn, b)) == (0, 4, 0)  # the PDF row already exists under a
    served = _sql(
        conn,
        "SELECT c.signature_served, c.content_bound, c.signer_authority, c.signature_artifact_id"
        " FROM signature_checks c JOIN source_artifacts p ON p.id = c.content_artifact_id"
        " WHERE p.document_id = CAST(:d AS uuid)",
        d=a,
    ).one()
    assert tuple(served) == (False, "not_measured", "not_measured", None)
    truncated = _sql(
        conn,
        "SELECT http_status, error, artifact_id FROM source_retrievals"
        " WHERE document_id = CAST(:d AS uuid) AND artifact_type = 'detached_signature'",
        d=b,
    ).all()
    assert len(truncated) == 3
    assert all(s == 200 and e.startswith("truncated") and aid is None for s, e, aid in truncated)


def test_rewrite_is_idempotent_and_a_replaced_pdf_supersedes(conn):
    t = _offline()
    [doc] = _document_ids(conn, 1)
    store = _store(conn)
    store.write(_record(conn, t.EO_2012, _ok(t.EO_2012), document_id=doc))
    store.write(_record(conn, t.EO_2012, _ok(t.EO_2012), document_id=doc))
    _immediate(conn)
    assert tuple(_counts(conn, doc)) == (2, 4, 1)  # same bytes: no new artifact, no new check
    changed = bytearray(t.body(t.EO_2012, "pdf"))
    changed[100] ^= 1
    store.write(_record(conn, t.EO_2012, _ok(t.EO_2012, pdf=bytes(changed)), document_id=doc))
    _immediate(conn)
    pdfs = _sql(
        conn,
        "SELECT superseded_by IS NULL FROM source_artifacts"
        " WHERE document_id = CAST(:d AS uuid) AND artifact_type = 'pdf_as_published'"
        " ORDER BY retrieved_at",
        d=doc,
    ).scalars()
    assert list(pdfs) == [False, True]
    bounds = _sql(
        conn,
        "SELECT c.content_bound FROM signature_checks c JOIN source_artifacts p"
        " ON p.id = c.content_artifact_id WHERE p.document_id = CAST(:d AS uuid)"
        " ORDER BY c.verified_at",
        d=doc,
    ).scalars()
    assert list(bounds) == ["content_bound", "not_bound"]
    assert store.checked([doc], "law7.verify_sig", "0.1.0") == {doc}


def test_strata_and_sample_from_the_documents_table(conn):
    cs = _offline().cs
    store = _store(conn)
    strata = store.strata()
    frame = _sql(
        conn,
        "SELECT count(*) FROM documents d WHERE d.eo_number ~ '^[0-9]{16}$'"
        " AND d.publish_date IS NOT NULL",
    ).scalar()
    assert sum(s.population for s in strata) == frame
    assert store.excluded() + frame == _sql(conn, "SELECT count(*) FROM documents").scalar()
    smallest = sorted(strata, key=lambda s: (s.population, s.key))[:3]
    alloc = {s.key: min(2, s.population) for s in smallest}
    docs = store.sample(alloc, "seed")
    assert len(docs) == sum(alloc.values())
    assert store.sample(alloc, "seed") == docs  # reproducible from the seed
    assert {(d.block, d.year) for d in docs} == set(alloc)
    assert all(d.eo_number[:4] == d.block for d in docs)
    outcomes = store.outcomes([d.document_id for d in docs], "law7.verify_sig", "0.1.0")
    classes = {"pending", "failed", "content_bound", "not_bound", "not_measured", "not_served"}
    assert set(outcomes) == {d.document_id for d in docs}
    assert set(outcomes.values()) <= classes  # the scratch database may hold earlier runs
    assert cs.capture_order(docs)[0].federal is False or all(d.federal for d in docs)
