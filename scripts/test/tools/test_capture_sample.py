"""Offline tests of the sample capture tool (scripts/tools/provenance/capture_sample.py).

No network and no database: HTTP is a scripted fake session whose bodies are the official
fixtures (scripts/test/fixtures/official/), time is a fake clock, and the store is an
in-memory one that applies the migration 013 constraints through ``validate_record``. The
same records are written to PostgreSQL in scripts/test/db/test_capture_sample_live.py (opt-in).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import requests

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES = REPO_ROOT / "scripts" / "test" / "fixtures" / "official"
TOOLS = REPO_ROOT / "scripts" / "tools" / "provenance"


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


vs = _load("verify_sig")
cs = _load("capture_sample")

BASE = "http://portal.test"
EO_2012 = "5000202407080004"
EO_94 = "8900201909060013"


def body(eo: str, kind: str) -> bytes:
    return (FIXTURES / f"{eo}.{kind}").read_bytes()


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class Response:
    def __init__(self, status=200, data=b"", *, length="auto", chunk=4096, fail_after=None):
        self.status_code = status
        self.headers = {"Content-Type": "application/octet-stream"}
        if length == "auto":
            self.headers["Content-Length"] = str(len(data))
        elif length is not None:
            self.headers["Content-Length"] = str(length)
        self.data = data
        self.chunk = chunk
        self.fail_after = fail_after
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True
        return False

    def iter_content(self, chunk_size):
        sent = 0
        for start in range(0, len(self.data), self.chunk):
            if self.fail_after is not None and sent >= self.fail_after:
                raise requests.exceptions.ConnectionError("Read timed out.")
            piece = self.data[start : start + self.chunk]
            sent += len(piece)
            yield piece


class Session:
    """Answers each URI from a script; an exception instance in the script is raised."""

    def __init__(self, clock: Clock, script: dict[str, list]) -> None:
        self.clock = clock
        self.script = {uri: list(answers) for uri, answers in script.items()}
        self.calls: list[tuple[float, str, dict]] = []
        self.headers: dict[str, str] = {}

    def get(self, uri, stream, timeout, headers):
        assert stream is True
        self.calls.append((self.clock(), uri, {"timeout": timeout, **headers}))
        answer = self.script[uri].pop(0)
        self.clock.now += 0.25  # time on the wire
        if isinstance(answer, Exception):
            raise answer
        return answer


def uris(eo: str) -> tuple[str, str]:
    return cs.document_uris(BASE, eo)


def document(eo: str, n: int = 1) -> object:
    return cs.SampleDocument(f"00000000-0000-0000-0000-{n:012d}", eo, eo[:4], int(eo[4:8]), 1)


class Store:
    """In memory, with the 013 checks of validate_record and the reuse rules of the real one."""

    def __init__(self, strata=(), documents=(), *, schema=True, name="law7_104_scratch"):
        self._strata = list(strata)
        self._documents = list(documents)
        self.schema = schema
        self.name = name
        self.artifacts: dict[tuple, object] = {}
        self.retrievals: list = []
        self.checks: dict[tuple, object] = {}
        self.writes = 0

    def database(self):
        return self.name

    def schema_present(self):
        return self.schema

    def strata(self):
        return self._strata

    def excluded(self):
        return 0

    def sample(self, alloc, seed):
        ranked = {}
        for d in sorted(
            self._documents, key=lambda d: hashlib.md5(f"{seed}:{d.eo_number}".encode()).hexdigest()
        ):
            ranked.setdefault((d.block, d.year), []).append(d)
        out = []
        for key, docs in ranked.items():
            for rank, d in enumerate(docs[: alloc.get(key, 0)], 1):
                out.append(cs.SampleDocument(d.document_id, d.eo_number, d.block, d.year, rank))
        return out

    def checked(self, ids, verifier_id, version):
        return {
            c.content_artifact.document_id
            for c in self.checks.values()
            if (c.verifier_id, c.verifier_version) == (verifier_id, version)
            and c.content_artifact.document_id in ids
        }

    def write(self, record):
        cs.validate_record(record)
        self.writes += 1
        for a in record.artifacts:
            self.artifacts.setdefault((a.source_uri, a.artifact_type, a.source_sha256), a)
        self.retrievals.extend(record.retrievals)
        c = record.check
        if c is not None:
            key = (c.content_artifact.source_sha256, c.verifier_id, c.verifier_version)
            self.checks.setdefault(key, c)

    def outcomes(self, ids, verifier_id, version):
        out = {}
        for i in ids:
            check = next(
                (c for c in self.checks.values() if c.content_artifact.document_id == i), None
            )
            tried = any(r.document_id == i for r in self.retrievals)
            out[i] = cs.classify(
                check.signature_served if check else None,
                check.content_bound if check else None,
                tried,
            )
        return out


def make_fetcher(clock: Clock, session: Session, delay: float = 2.0) -> object:
    return cs.Fetcher(
        session,
        pacer=cs.Pacer(delay, sleep=clock.sleep, clock=clock),
        timeout=30.0,
        backoff=lambda n: float(2**n),  # calculate_backoff_delay with its defaults
        clock=clock,
    )


def capture(eo: str, script: dict, *, keep_dir=None, n: int = 1):
    clock = Clock()
    session = Session(clock, script)
    settings = cs.Settings(base_url=BASE, keep_pdf_dir=keep_dir)
    record, log = cs.capture_document(
        document(eo, n), make_fetcher(clock, session), settings, clock
    )
    cs.validate_record(record)
    return record, log, session, clock


def by_type(record, artifact_type):
    return [a for a in record.artifacts if a.artifact_type == artifact_type]


# ---------------------------------------------------------------------------
# One document
# ---------------------------------------------------------------------------


def test_served_signature_gives_two_artifacts_and_a_content_bound_check():
    sig_uri, pdf_uri = uris(EO_2012)
    record, log, session, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(data=body(EO_2012, "sig"))],
            pdf_uri: [Response(data=body(EO_2012, "pdf"))],
        },
    )
    [sig] = by_type(record, cs.SIG)
    [pdf] = by_type(record, cs.PDF)
    assert [c[1] for c in session.calls] == [sig_uri, pdf_uri]  # the .sig first
    assert sig.raw_bytes == body(EO_2012, "sig") and sig.source_bytes_len == 9482
    assert pdf.raw_bytes is None and pdf.bytes_uri is None  # PDFs: hash only
    assert pdf.source_sha256 == hashlib.sha256(body(EO_2012, "pdf")).hexdigest()
    assert pdf.source_uri == pdf_uri and pdf.content_length == pdf.source_bytes_len
    assert [r.artifact for r in record.retrievals] == [sig, pdf]
    check = record.check
    assert check.signature_served is True
    assert check.content_artifact is pdf and check.signature_artifact is sig
    assert check.content_bound == "content_bound"
    assert check.chain_validation == "not_performed"
    assert check.signer_authority == "observed" and check.signer_observed
    assert (check.verifier_id, check.verifier_version) == ("law7.verify_sig", "0.1.0")
    assert log["content_bound"] == "content_bound" and log["source_encoding"] == "base64"


def test_every_request_names_the_project_and_asks_for_identity_encoding():
    sig_uri, pdf_uri = uris(EO_2012)
    _, _, session, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(data=body(EO_2012, "sig"))],
            pdf_uri: [Response(data=body(EO_2012, "pdf"))],
        },
    )
    for _, _, headers in session.calls:
        assert "github.com/mikhashev/law7" in headers["User-Agent"]
        assert headers["Accept-Encoding"] == "identity"
        assert headers["timeout"] == (30.0, 30.0)  # connect and per-read, not a total


def test_not_served_only_on_404():
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, session, _ = capture(
        EO_2012,
        {sig_uri: [Response(404, b"<html/>")], pdf_uri: [Response(data=body(EO_2012, "pdf"))]},
    )
    assert len(session.calls) == 2  # a 404 is an answer: no retry
    assert [a.artifact_type for a in record.artifacts] == [cs.PDF]
    assert [(r.http_status, r.artifact) for r in record.retrievals][0] == (404, None)
    check = record.check
    assert check.signature_served is False and check.signature_artifact is None
    assert check.content_bound == "not_measured" and check.signer_authority == "not_measured"
    assert check.signer_observed is None


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(lambda: Response(503, b""), id="503"),
        pytest.param(lambda: requests.exceptions.ReadTimeout("read timed out"), id="timeout"),
        pytest.param(lambda: requests.exceptions.ConnectionError("reset"), id="connection"),
        pytest.param(lambda: Response(200, b"x" * 100, length=9482), id="truncated-200"),
        pytest.param(lambda: Response(200, b"x" * 9000, fail_after=4096), id="cut-mid-body"),
        pytest.param(lambda: Response(429, b""), id="429"),
    ],
)
def test_failed_signature_retries_three_times_and_leaves_no_check(failure):
    sig_uri, pdf_uri = uris(EO_2012)
    record, log, session, clock = capture(
        EO_2012,
        {
            sig_uri: [failure(), failure(), failure()],
            pdf_uri: [Response(data=body(EO_2012, "pdf"))],
        },
    )
    sig_attempts = [r for r in record.retrievals if r.artifact_type == cs.SIG]
    assert len(sig_attempts) == 3
    assert all(r.artifact is None for r in sig_attempts)
    assert by_type(record, cs.SIG) == []
    assert by_type(record, cs.PDF)  # the PDF is still anchored (available)
    assert record.check is None  # 5xx, timeout, truncation: not a measurement
    assert log["sig"] == "failed"
    # backoff 1 s then 2 s on top of the 2 s delay
    assert clock.sleeps[:2] == [pytest.approx(3.0), pytest.approx(4.0)]


def test_truncated_200_is_a_retrieval_with_status_and_error_but_no_artifact():
    sig_uri, pdf_uri = uris(EO_2012)
    short = lambda: Response(200, body(EO_2012, "sig")[:100], length=9482)  # noqa: E731
    record, _, _, _ = capture(
        EO_2012,
        {sig_uri: [short(), short(), short()], pdf_uri: [Response(data=body(EO_2012, "pdf"))]},
    )
    first = record.retrievals[0]
    assert first.http_status == 200 and first.error.startswith("truncated: received 100 of 9482")
    assert first.artifact is None


def test_retry_then_success_logs_every_attempt():
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, _, _ = capture(
        EO_2012,
        {
            sig_uri: [
                Response(502),
                requests.exceptions.ReadTimeout("t"),
                Response(data=body(EO_2012, "sig")),
            ],
            pdf_uri: [Response(data=body(EO_2012, "pdf"))],
        },
    )
    statuses = [(r.artifact_type, r.http_status, r.error is not None) for r in record.retrievals]
    assert statuses == [
        (cs.SIG, 502, False),
        (cs.SIG, None, True),
        (cs.SIG, 200, False),
        (cs.PDF, 200, False),
    ]
    assert record.check.content_bound == "content_bound"


@pytest.mark.parametrize("status", [400, 403, 410])
def test_other_client_errors_are_not_retried_and_not_not_served(status):
    sig_uri, pdf_uri = uris(EO_2012)
    record, log, session, _ = capture(
        EO_2012, {sig_uri: [Response(status)], pdf_uri: [Response(data=body(EO_2012, "pdf"))]}
    )
    assert len(session.calls) == 2
    assert record.check is None and log["sig"] == "failed"


def test_failed_pdf_leaves_no_check_even_with_a_signature():
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, _, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(data=body(EO_2012, "sig"))],
            pdf_uri: [Response(500), Response(500), Response(500)],
        },
    )
    assert [a.artifact_type for a in record.artifacts] == [cs.SIG]
    assert record.check is None


def test_tampered_pdf_is_not_bound():
    sig_uri, pdf_uri = uris(EO_2012)
    pdf = bytearray(body(EO_2012, "pdf"))
    pdf[5000] ^= 1
    record, log, _, _ = capture(
        EO_2012,
        {sig_uri: [Response(data=body(EO_2012, "sig"))], pdf_uri: [Response(data=bytes(pdf))]},
    )
    assert record.check.content_bound == "not_bound"
    assert log["reason"] == "message_digest_mismatch"


def test_unparseable_signature_is_served_but_not_measured():
    sig_uri, pdf_uri = uris(EO_2012)
    record, log, _, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(data=body(EO_2012, "sig")[:500])],
            pdf_uri: [Response(data=body(EO_2012, "pdf"))],
        },
    )
    check = record.check
    assert check.signature_served is True and check.signature_artifact is not None
    assert check.content_bound == "not_measured" and check.signer_authority == "not_measured"
    assert log["reason"] == "signature_unparseable"


def test_gost_94_signature_skips_streebog_and_is_not_measured():
    sig_uri, pdf_uri = uris(EO_94)
    record, log, _, _ = capture(
        EO_94,
        {
            sig_uri: [Response(data=body(EO_94, "sig"))],
            pdf_uri: [Response(data=body(EO_94, "pdf"))],
        },
    )
    assert record.check.content_bound == "not_measured"
    assert record.check.signer_authority == "observed"
    assert log["reason"] == "digest_algorithm_unsupported"


def test_pdf_is_hashed_in_chunks_with_the_right_digests(monkeypatch):
    """Odd chunk sizes: the Streebog wrapper must still give the signed digest."""
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, _, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(data=body(EO_2012, "sig"), chunk=1000)],
            pdf_uri: [Response(data=body(EO_2012, "pdf"), chunk=777)],
        },
    )
    assert record.check.content_bound == "content_bound"


def test_keep_pdf_dir_stores_the_bytes_and_records_where(tmp_path):
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, _, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(data=body(EO_2012, "sig"))],
            pdf_uri: [Response(data=body(EO_2012, "pdf"))],
        },
        keep_dir=tmp_path,
    )
    [pdf] = by_type(record, cs.PDF)
    kept = list(tmp_path.iterdir())
    assert len(kept) == 1 and kept[0].read_bytes() == body(EO_2012, "pdf")
    assert pdf.bytes_uri == kept[0].resolve().as_uri() and pdf.raw_bytes is None


def test_keep_pdf_dir_leaves_nothing_behind_on_a_failed_download(tmp_path):
    sig_uri, pdf_uri = uris(EO_2012)
    cut = lambda: Response(200, body(EO_2012, "pdf"), fail_after=8192)  # noqa: E731
    capture(
        EO_2012,
        {sig_uri: [Response(data=body(EO_2012, "sig"))], pdf_uri: [cut(), cut(), cut()]},
        keep_dir=tmp_path,
    )
    assert list(tmp_path.iterdir()) == []


def test_requests_are_at_least_the_delay_apart():
    sig_uri, pdf_uri = uris(EO_2012)
    _, _, session, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(503), Response(data=body(EO_2012, "sig"))],
            pdf_uri: [Response(data=body(EO_2012, "pdf"))],
        },
    )
    starts = [t for t, _, _ in session.calls]
    ends = [t + 0.25 for t in starts]
    assert all(starts[i + 1] - ends[i] >= 2.0 - 1e-9 for i in range(len(starts) - 1))


# ---------------------------------------------------------------------------
# validate_record mirrors migration 013
# ---------------------------------------------------------------------------


def _good_record():
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, _, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(data=body(EO_2012, "sig"))],
            pdf_uri: [Response(data=body(EO_2012, "pdf"))],
        },
    )
    return record


@pytest.mark.parametrize(
    "corrupt,message",
    [
        (lambda r: setattr(r.artifacts[0], "content_length", 1), "length differs"),
        (lambda r: setattr(r.artifacts[1], "raw_bytes", b"x"), "raw length"),
        (lambda r: setattr(r.check, "signer_observed", None), "observed"),
        (lambda r: setattr(r.check, "signature_artifact", None), "served needs an artifact"),
        (lambda r: setattr(r.check, "chain_validation", "valid"), "chain_validation"),
        (lambda r: setattr(r.retrievals[0], "error", "boom"), "clean 200"),
        (
            lambda r: (
                setattr(r.retrievals[0], "http_status", None),
                setattr(r.retrievals[0], "artifact", None),
            ),
            "outcome",
        ),
        (lambda r: setattr(r.check, "signature_served", False), "not served has no artifact"),
    ],
)
def test_validate_record_rejects_what_013_rejects(corrupt, message):
    record = _good_record()
    corrupt(record)
    with pytest.raises(cs.ConstraintError, match=message):
        cs.validate_record(record)


def test_not_served_without_a_404_is_rejected():
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, _, _ = capture(
        EO_2012, {sig_uri: [Response(404)], pdf_uri: [Response(data=body(EO_2012, "pdf"))]}
    )
    record.retrievals[0].http_status = 503
    with pytest.raises(cs.ConstraintError, match="404"):
        cs.validate_record(record)


# ---------------------------------------------------------------------------
# Sample design
# ---------------------------------------------------------------------------


def strata_fixture():
    return [
        cs.Stratum("0001", 2019, 500),
        cs.Stratum("0001", 2024, 900),
        cs.Stratum("5000", 2019, 2),
        cs.Stratum("5000", 2024, 4000),
        cs.Stratum("8900", 2019, 1500),
        cs.Stratum("9200", 2020, 100),
    ]


@pytest.mark.parametrize(
    "total,minimum", [(0, 0), (12, 2), (100, 3), (1000, 3), (7002, 3), (9999, 5)]
)
def test_allocation_sums_to_the_sample_size_and_respects_minimum_and_caps(total, minimum):
    strata = strata_fixture()
    alloc = cs.allocate(strata, total, minimum)
    assert sum(alloc.values()) == min(total, sum(s.population for s in strata))
    for s in strata:
        assert alloc[s.key] <= s.population
        assert alloc[s.key] >= min(s.population, minimum)


def test_allocation_is_roughly_proportional_above_the_minimum():
    alloc = cs.allocate(strata_fixture(), 1000, 3)
    assert (
        alloc[("5000", 2024)]
        > alloc[("8900", 2019)]
        > alloc[("0001", 2024)]
        > alloc[("9200", 2020)]
    )
    assert alloc[("5000", 2019)] == 2  # smaller than the minimum: all of it


def test_allocation_refuses_a_minimum_the_sample_cannot_hold():
    with pytest.raises(ValueError):
        cs.allocate(strata_fixture(), 5, 3)


def test_capture_order_is_regional_oldest_first_then_federal():
    docs = [
        cs.SampleDocument("a", "0001201900000001", "0001", 2019, 1),
        cs.SampleDocument("b", "5000202400000001", "5000", 2024, 1),
        cs.SampleDocument("c", "8900201900000002", "8900", 2019, 2),
        cs.SampleDocument("d", "8900201900000001", "8900", 2019, 1),
        cs.SampleDocument("e", "5000201900000001", "5000", 2019, 1),
    ]
    order = [d.document_id for d in cs.capture_order(docs)]
    assert order == ["e", "d", "c", "b", "a"]  # 2019 rank 1 across blocks, then rank 2, ...


def test_wilson_interval_known_values():
    assert cs.wilson_interval(0, 10) == pytest.approx((0.0, 0.2775), abs=1e-4)
    assert cs.wilson_interval(5, 10) == pytest.approx((0.2366, 0.7634), abs=1e-4)
    assert cs.wilson_interval(30, 31) == pytest.approx((0.8381, 0.9943), abs=1e-4)
    assert cs.wilson_interval(0, 0) is None


def test_stratified_estimate_reduces_to_wilson_for_one_stratum_without_fpc():
    est = cs.stratified_estimate([(10**9, 50, 40)])
    assert est.proportion == pytest.approx(0.8)
    assert est.interval == pytest.approx(cs.wilson_interval(40, 50), abs=1e-6)


def test_stratified_estimate_weights_by_population_and_reports_coverage():
    est = cs.stratified_estimate([(900, 10, 10), (100, 10, 0), (500, 0, 0)])
    assert est.proportion == pytest.approx(0.9)
    assert est.population_covered == 1000 and est.population == 1500
    assert est.interval[0] < 0.9 < est.interval[1]


def test_design_summary_reports_precision_before_any_fetch():
    strata = strata_fixture()
    design = cs.design_summary(strata, cs.allocate(strata, 1000, 3))
    assert design["sample_size"] == 1000 and design["strata"] == 6
    assert design["regional_n"] + design["federal_n"] == 1000
    hw = design["overall_half_width_95"]
    assert hw["p=0.97"] < hw["p=0.9"] < hw["p=0.5"] < 0.1
    assert design["kish_design_effect"] >= 1.0


# ---------------------------------------------------------------------------
# The run: resumable, limit, report
# ---------------------------------------------------------------------------


def _run_store_and_session(clock):
    eos = [EO_2012, EO_94]
    docs = [document(eo, i) for i, eo in enumerate(eos, 1)]
    store = Store([cs.Stratum(d.block, d.year, 1) for d in docs], docs)
    script = {}
    for eo in eos:
        sig_uri, pdf_uri = uris(eo)
        script[sig_uri] = [Response(data=body(eo, "sig")) for _ in range(2)]
        script[pdf_uri] = [Response(data=body(eo, "pdf")) for _ in range(2)]
    return store, Session(clock, script)


def test_run_is_resumable_and_respects_the_limit():
    clock = Clock()
    store, session = _run_store_and_session(clock)
    settings = cs.Settings(base_url=BASE)
    _, _, documents = cs.plan(store, 10, 1, "seed")
    fetcher = make_fetcher(clock, session)
    lines = []
    first = cs.run(store, fetcher, settings, documents, limit=1, log_line=lines.append)
    assert first["attempted"] == 1 and len(session.calls) == 2
    second = cs.run(store, fetcher, settings, documents, limit=None, log_line=lines.append)
    assert second == {"sampled": 2, "already_checked": 1, "attempted": 1}
    third = cs.run(store, fetcher, settings, documents, limit=None, log_line=lines.append)
    assert third["attempted"] == 0 and len(session.calls) == 4  # nothing fetched again
    assert len(store.checks) == 2


def test_report_counts_per_stratum_with_intervals():
    clock = Clock()
    store, session = _run_store_and_session(clock)
    strata, _, documents = cs.plan(store, 10, 1, "seed")
    cs.run(
        store,
        make_fetcher(clock, session),
        cs.Settings(base_url=BASE),
        documents,
        limit=None,
        log_line=lambda _: None,
    )
    result = cs.report(store, strata, documents)
    assert result["verifier"] == "law7.verify_sig@0.1.0"
    rows = {(r["block"], r["year"]): r for r in result["strata"]}
    assert rows[("5000", 2024)]["content_bound"] == 1
    assert rows[("8900", 2019)]["not_measured"] == 1
    assert rows[("8900", 2019)]["served_wilson_95"] == pytest.approx(cs.wilson_interval(1, 1))
    assert result["totals"]["pending"] == 0
    json.dumps(result, default=str)


# ---------------------------------------------------------------------------
# Command line safety
# ---------------------------------------------------------------------------


class Engine:
    def __init__(self):
        self.connected = 0

    def connect(self):
        engine = self

        class Connection:
            def __enter__(self):
                engine.connected += 1
                return self

            def __exit__(self, *exc):
                return False

            def commit(self):
                pass

        return Connection()

    def dispose(self):
        pass


def _main(argv, store, monkeypatch, session=None):
    seen = {}

    def connect(database, config):
        seen["database"] = database
        return Engine(), f"postgresql://law7@localhost:5433/{database}"

    code = cs.main(argv, connect=connect, session=session, store_factory=lambda conn: store)
    return code, seen


def test_database_is_required(monkeypatch):
    with pytest.raises(SystemExit) as exc:
        cs.main([], connect=lambda *a: pytest.fail("connected"))
    assert exc.value.code == 2


def test_working_database_needs_yes(monkeypatch):
    with pytest.raises(SystemExit) as exc:
        cs.main(["--database", "LAW7"], connect=lambda *a: pytest.fail("connected"))
    assert exc.value.code == 2


def test_database_comes_only_from_the_argument(monkeypatch, capsys):
    monkeypatch.setenv("DB_NAME", "law7")
    store = Store(strata_fixture()[:1], [], name="law7_104_scratch")
    code, seen = _main(
        ["--database", "law7_104_scratch", "--dry-run", "--sample-size", "3"], store, monkeypatch
    )
    assert code == 0 and seen["database"] == "law7_104_scratch"
    assert (
        "target database: postgresql://law7@localhost:5433/law7_104_scratch"
        in capsys.readouterr().err
    )


def test_refuses_without_migration_013(monkeypatch, capsys):
    store = Store(schema=False)
    code, _ = _main(["--database", "law7_104_scratch"], store, monkeypatch, session=object())
    assert code == 2 and "migration 013" in capsys.readouterr().err


def test_refuses_when_connected_to_another_database(monkeypatch, capsys):
    store = Store(name="law7")
    code, _ = _main(["--database", "law7_104_scratch"], store, monkeypatch)
    assert code == 2 and "refusing" in capsys.readouterr().err


def test_dry_run_makes_no_request_and_no_write(monkeypatch, capsysbinary):
    class Exploding:
        headers: dict = {}

        def get(self, *a, **k):
            pytest.fail("a request in a dry run")

    docs = [document(EO_2012, 1), document(EO_94, 2)]
    store = Store([cs.Stratum(d.block, d.year, 1) for d in docs], docs)
    code, _ = _main(
        ["--database", "law7_104_scratch", "--dry-run", "--sample-size", "2"],
        store,
        monkeypatch,
        session=Exploding(),
    )
    assert code == 0 and store.writes == 0
    printed = json.loads(capsysbinary.readouterr().out.decode("utf-8"))
    assert printed["design"]["sample_size"] == 2 and len(printed["first"]) == 2


def test_request_delay_below_the_configured_minimum_is_refused():
    with pytest.raises(SystemExit) as exc:
        cs.main(
            ["--database", "x", "--request-delay", "0.5"],
            connect=lambda *a: pytest.fail("connected"),
        )
    assert exc.value.code == 2
