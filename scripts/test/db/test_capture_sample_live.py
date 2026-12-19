"""Live checks that capture_sample.py writes what migrations 013 and 014 accept (issue #104).

Opt-in, like scripts/test/db/test_source_provenance_live.py: the tests run only when
``LAW7_TEST_SCRATCH_DB`` names a scratch database with migrations 013 and 014 applied (they
skip without 014), refuse the
working ``law7`` database, take host, port, user and password from the pipeline settings and
never ``DB_NAME``, and roll every test back. No network: the HTTP answers are the official
synthetic fixtures served by the fake session of scripts/test/tools/test_capture_sample.py.
The scratch database must also hold some ``documents`` rows (up to three per test), because
``_document_ids`` takes existing ones: a database built only from ``init.sql`` has none and
must be seeded first.
"""

from __future__ import annotations

import importlib.util
import itertools
import os
import sys
from datetime import datetime, timedelta, timezone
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
    schema = connection.execute(
        text(
            "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'"
            " AND table_name = 'signature_checks' AND column_name = 'reason'"
        )
    ).scalar()
    connection.rollback()
    if schema is None:
        connection.close()
        pytest.skip("migrations 013 and 014 not applied to this database")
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


def _record(conn, eo, script, *, document_id, settings=None):
    t = _offline()
    clock = t.Clock()
    session = t.Session(clock, script)
    doc = t.cs.SampleDocument(document_id, eo, eo[:4], int(eo[4:8]), 1)
    settings = settings or t.cs.Settings(base_url=t.BASE)
    record, _ = t.cs.capture_document(doc, t.make_fetcher(clock, session), settings, clock)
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
        " s.raw_bytes IS NULL, p.raw_bytes IS NULL, p.bytes_uri IS NULL, c.reason IS NULL"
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
        "0.1.1",
        True,
        True,
        True,
        True,
    )


def test_kept_files_are_recorded_by_relative_key(conn, tmp_path):
    t = _offline()
    [doc] = _document_ids(conn, 1)
    record = _record(conn, t.EO_2012, _ok(t.EO_2012), document_id=doc, settings=t.stores(tmp_path))
    _store(conn).write(record)
    keys = _sql(
        conn,
        "SELECT artifact_type, bytes_uri, raw_bytes IS NULL FROM source_artifacts"
        " WHERE document_id = CAST(:d AS uuid) ORDER BY artifact_type",
        d=doc,
    ).all()
    assert [(k[0], k[1].split("/")[0], k[2]) for k in keys] == [
        ("detached_signature", "sig", True),
        ("pdf_as_published", "pdf", True),
    ]
    assert all(str(tmp_path) not in k[1] and not k[1].startswith("file:") for k in keys)


def test_the_reason_constraint_of_014(conn):
    t = _offline()
    [doc] = _document_ids(conn, 1)
    changed = bytearray(t.PDF_BYTES)
    changed[50] ^= 1
    _store(conn).write(
        _record(conn, t.EO_2012, _ok(t.EO_2012, pdf=bytes(changed)), document_id=doc)
    )
    reason = _sql(
        conn,
        "SELECT c.content_bound, c.reason FROM signature_checks c JOIN source_artifacts p"
        " ON p.id = c.content_artifact_id WHERE p.document_id = CAST(:d AS uuid)",
        d=doc,
    ).one()
    assert tuple(reason) == ("not_bound", "message_digest_mismatch")
    for statement in (
        "UPDATE signature_checks SET reason = NULL WHERE content_bound = 'not_bound'",
        "UPDATE signature_checks SET content_bound = 'content_bound'"
        " WHERE content_bound = 'not_bound'",
    ):
        _sql(conn, "SAVEPOINT reason_check")
        with pytest.raises(Exception) as exc:
            _sql(conn, statement)
        assert "signature_checks_reason_check" in str(exc.value)
        _sql(conn, "ROLLBACK TO SAVEPOINT reason_check")


def test_a_200_that_is_not_a_pdf_writes_a_failed_retrieval_only(conn):
    t = _offline()
    [doc] = _document_ids(conn, 1)
    sig_uri, pdf_uri = t.uris(t.EO_2012)
    script = {
        sig_uri: [t.Response(data=t.SIG_BYTES)],
        pdf_uri: [t.Response(data=b"<html>", content_type="text/html")],
    }
    _store(conn).write(_record(conn, t.EO_2012, script, document_id=doc))
    rows = _sql(
        conn,
        "SELECT artifact_type, http_status, error, artifact_id IS NULL FROM source_retrievals"
        " WHERE document_id = CAST(:d AS uuid) ORDER BY attempted_at",
        d=doc,
    ).all()
    assert [tuple(r) for r in rows][-1] == (
        "pdf_as_published",
        200,
        "not_a_pdf: content-type text/html",
        True,
    )
    assert tuple(_counts(conn, doc))[2] == 0


def test_not_served_and_failed_and_truncated(conn):
    t = _offline()
    a, b = _document_ids(conn, 2)
    sig_uri, pdf_uri = t.uris(t.EO_2012)
    not_served = {sig_uri: [t.Response(404)], pdf_uri: [t.Response(data=t.PDF_BYTES)]}
    short = [t.Response(200, b"x" * 10, length=9482) for _ in range(3)]
    failed = {sig_uri: short, pdf_uri: [t.Response(data=t.PDF_BYTES)]}
    store = _store(conn)
    store.write(_record(conn, t.EO_2012, not_served, document_id=a))
    store.write(_record(conn, t.EO_2012, failed, document_id=b))
    _immediate(conn)
    assert tuple(_counts(conn, a)) == (1, 2, 1)
    assert tuple(_counts(conn, b)) == (0, 4, 0)  # the PDF row already exists under a
    served = _sql(
        conn,
        "SELECT c.signature_served, c.content_bound, c.signer_authority, c.signature_artifact_id,"
        " c.reason"
        " FROM signature_checks c JOIN source_artifacts p ON p.id = c.content_artifact_id"
        " WHERE p.document_id = CAST(:d AS uuid)",
        d=a,
    ).one()
    assert tuple(served) == (False, "not_measured", "not_measured", None, "signature_not_served")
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
    changed = bytearray(t.PDF_BYTES)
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
    assert store.checked([doc], "law7.verify_sig", "0.1.1") == {doc}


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
    outcomes = store.outcomes([d.document_id for d in docs], "law7.verify_sig", "0.1.1")
    classes = {"pending", "failed", "content_bound", "not_bound", "not_measured", "not_served"}
    assert set(outcomes) == {d.document_id for d in docs}
    assert {kind for kind, _ in outcomes.values()} <= classes  # earlier runs may be there
    assert cs.capture_order(docs)[0].federal is False or all(d.federal for d in docs)


def test_recheck_writes_a_check_by_a_newer_version_from_the_kept_signature(
    conn, tmp_path, monkeypatch
):
    t = _offline()
    [doc_id] = _document_ids(conn, 1)
    settings = t.stores(tmp_path)
    store = _store(conn)
    store.write(_record(conn, t.EO_2012, _ok(t.EO_2012), document_id=doc_id, settings=settings))
    doc = t.cs.SampleDocument(doc_id, t.EO_2012, "5000", 2024, 1)
    monkeypatch.setattr(t.vs, "VERIFIER_VERSION", "0.1.2")
    clock = t.Clock()
    fetcher = t.make_fetcher(clock, t.Session(clock, {}))  # no request may be made
    summary = t.cs.recheck(store, fetcher, settings, [doc], limit=None, log_line=print)
    assert summary == {"candidates": 1, "rechecked": 1, "skipped": 0}
    versions = _sql(
        conn,
        "SELECT c.verifier_version, c.content_bound FROM signature_checks c"
        " JOIN source_artifacts p ON p.id = c.content_artifact_id"
        " WHERE p.document_id = CAST(:d AS uuid) ORDER BY c.verifier_version",
        d=doc_id,
    ).all()
    assert [tuple(v) for v in versions] == [("0.1.1", "content_bound"), ("0.1.2", "content_bound")]


def test_refetch_not_bound_reuses_identical_bytes_and_supersedes_new_ones(conn, monkeypatch):
    t = _offline()
    start = datetime(2026, 12, 19, tzinfo=timezone.utc)
    tick = itertools.count()
    monkeypatch.setattr(t.cs, "utc_now", lambda: start + timedelta(seconds=next(tick)))
    same, changed, bound = _document_ids(conn, 3)
    eos = {same: t.EO_2012, changed: t.EO_OTHER, bound: "5000202407080006"}
    first = {same: t.TAMPERED, changed: t.TAMPERED, bound: t.PDF_BYTES}
    store = _store(conn)
    for doc, eo in eos.items():
        sig_uri, pdf_uri = t.uris(eo)
        script = {sig_uri: [t.Response(data=t.SIG_BYTES)], pdf_uri: [t.Response(data=first[doc])]}
        store.write(_record(conn, eo, script, document_id=doc))
    documents = [t.cs.SampleDocument(d, eo, eo[:4], int(eo[4:8]), 1) for d, eo in eos.items()]
    found = t.cs.refetch_candidates(store, documents)
    assert sorted(c.document_id for c in found) == sorted([same, changed])  # not the bound one
    clock = t.Clock()
    script = {}
    for doc, pdf in ((same, t.TAMPERED), (changed, t.PDF_BYTES)):
        sig_uri, pdf_uri = t.uris(eos[doc])
        script[sig_uri] = [t.Response(data=t.SIG_BYTES)]
        script[pdf_uri] = [t.Response(data=pdf)]
    fetcher = t.make_fetcher(clock, t.Session(clock, script))
    lines = []
    summary = t.cs.refetch(
        store, fetcher, t.cs.Settings(base_url=t.BASE), documents, limit=None, log_line=lines.append
    )
    _immediate(conn)
    assert summary["attempted"] == 2
    by_eo = {line["eo_number"]: line for line in lines}
    assert [by_eo[t.EO_2012][k] for k in ("pdf_hash", "sig_hash", "pdf_row", "check")] == [
        "same", "same", "reused", "existing"
    ]  # fmt: skip
    assert [by_eo[t.EO_OTHER][k] for k in ("pdf_hash", "sig_hash", "pdf_row", "check")] == [
        "changed", "same", "new", "new"
    ]  # fmt: skip
    assert tuple(_counts(conn, same)) == (2, 4, 1)  # two more retrievals, nothing else
    assert tuple(_counts(conn, changed)) == (3, 4, 2)  # a new PDF row and its check
    pdfs = _sql(
        conn,
        "SELECT source_sha256, superseded_by IS NULL FROM source_artifacts"
        " WHERE document_id = CAST(:d AS uuid) AND artifact_type = 'pdf_as_published'"
        " ORDER BY retrieved_at",
        d=changed,
    ).all()
    assert [tuple(r) for r in pdfs] == [
        (by_eo[t.EO_OTHER]["pdf_sha256_before"], False),  # the first bytes, kept
        (by_eo[t.EO_OTHER]["pdf_sha256_after"], True),
    ]
    bounds = _sql(
        conn,
        "SELECT c.content_bound FROM signature_checks c JOIN source_artifacts p"
        " ON p.id = c.content_artifact_id WHERE p.document_id = CAST(:d AS uuid)"
        " ORDER BY c.verified_at",
        d=changed,
    ).scalars()
    assert list(bounds) == ["not_bound", "content_bound"]
    assert t.cs.refetch_candidates(store, documents) == []  # fetched once


# REFETCH_SQL against real tables: the offline tests run a fake store that mirrors the rule,
# so only these catch a change of the SQL itself. Each document is checked not_bound at
# REFETCH_START; the later runs are source_retrievals rows written with the module's own
# INSERT_RETRIEVAL_SQL at explicit times, each run fetching the .sig and then the PDF.
REFETCH_START = datetime(2026, 12, 19, tzinfo=timezone.utc)


def _not_bound(conn, monkeypatch, n):
    """``n`` documents whose only check (verifier 0.1.1) is not_bound, message_digest_mismatch,
    made within a minute of REFETCH_START; return the store and the sampled documents."""
    t = _offline()
    tick = itertools.count()
    monkeypatch.setattr(t.cs, "utc_now", lambda: REFETCH_START + timedelta(seconds=next(tick)))
    store = _store(conn)
    documents = []
    for doc, eo in zip(_document_ids(conn, n), (t.EO_2012, t.EO_OTHER), strict=False):
        sig_uri, pdf_uri = t.uris(eo)
        script = {sig_uri: [t.Response(data=t.SIG_BYTES)], pdf_uri: [t.Response(data=t.TAMPERED)]}
        store.write(_record(conn, eo, script, document_id=doc))
        documents.append(t.cs.SampleDocument(doc, eo, eo[:4], int(eo[4:8]), 1))
    _immediate(conn)
    assert len(documents) == n
    return store, documents


def _try(conn, doc, artifact_type, at, *, complete):
    """One retrieval of ``doc`` at ``at``: complete (the artifact row already there) or a
    truncated 200 with no artifact."""
    uri, artifact_id = _sql(
        conn,
        "SELECT source_uri, id::text FROM source_artifacts WHERE document_id = CAST(:d AS uuid)"
        " AND artifact_type = :t AND superseded_by IS NULL",
        d=doc,
        t=artifact_type,
    ).one()
    _sql(
        conn,
        _offline().cs.INSERT_RETRIEVAL_SQL,
        u=uri,
        t=artifact_type,
        d=doc,
        at=at,
        st=200,
        err=None if complete else "truncated: received 10 of 9482 bytes",
        aid=artifact_id if complete else None,
    )


def _run(hour, minute=0):
    return REFETCH_START + timedelta(hours=hour, minutes=minute)


def _selected(store, documents):
    return [c.document_id for c in _offline().cs.refetch_candidates(store, documents)]


def test_refetch_sql_selects_a_pair_split_across_two_runs_until_one_run_gets_both(
    conn, monkeypatch
):
    cs = _offline().cs
    store, documents = _not_bound(conn, monkeypatch, 1)
    [doc] = [d.document_id for d in documents]
    assert _selected(store, documents) == [doc]  # nothing fetched after the check
    _try(conn, doc, cs.SIG, _run(1), complete=True)
    _try(conn, doc, cs.PDF, _run(1, 1), complete=False)
    assert _selected(store, documents) == [doc]
    _try(conn, doc, cs.SIG, _run(2), complete=False)
    _try(conn, doc, cs.PDF, _run(2, 1), complete=True)
    assert _selected(store, documents) == [doc]  # a complete .sig and PDF, never in one run
    _try(conn, doc, cs.SIG, _run(3), complete=True)
    _try(conn, doc, cs.PDF, _run(3, 1), complete=True)
    assert _selected(store, documents) == []


def test_refetch_sql_settles_on_a_retry_inside_a_complete_run_and_reopens_on_a_later_failure(
    conn, monkeypatch
):
    cs = _offline().cs
    store, documents = _not_bound(conn, monkeypatch, 1)
    [doc] = [d.document_id for d in documents]
    _try(conn, doc, cs.SIG, _run(1), complete=True)
    _try(conn, doc, cs.PDF, _run(1, 1), complete=False)
    _try(conn, doc, cs.PDF, _run(1, 2), complete=True)  # the retry of the same run
    assert _selected(store, documents) == []
    _try(conn, doc, cs.SIG, _run(2), complete=True)
    _try(conn, doc, cs.PDF, _run(2, 1), complete=False)
    assert _selected(store, documents) == [doc]


def test_refetch_sql_counts_a_tie_of_complete_and_incomplete_as_incomplete(conn, monkeypatch):
    cs = _offline().cs
    store, documents = _not_bound(conn, monkeypatch, 2)
    first, second = (d.document_id for d in documents)
    for doc, order in ((first, (True, False)), (second, (False, True))):  # both insert orders
        _try(conn, doc, cs.SIG, _run(1), complete=True)
        for complete in order:
            _try(conn, doc, cs.PDF, _run(1, 1), complete=complete)
    assert sorted(_selected(store, documents)) == sorted([first, second])
    for doc in (first, second):  # the neighbour: the complete PDF one minute later settles
        _try(conn, doc, cs.PDF, _run(1, 2), complete=True)
    assert _selected(store, documents) == []
