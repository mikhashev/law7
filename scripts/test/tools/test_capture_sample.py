"""Offline tests of the sample capture tool (scripts/tools/provenance/capture_sample.py).

No network and no database: HTTP is a scripted fake session whose bodies are the synthetic
fixtures (scripts/test/fixtures/synthetic/), time is a fake clock, and the store is an
in-memory one that applies the migration 013 and 014 constraints through ``validate_record``.
The same records are written to PostgreSQL in scripts/test/db/test_capture_sample_live.py
(opt-in).
"""

from __future__ import annotations

import hashlib
import importlib.util
import itertools
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES = REPO_ROOT / "scripts" / "test" / "fixtures" / "synthetic"
TOOLS = REPO_ROOT / "scripts" / "tools" / "provenance"


def _load(name: str):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


vs = _load("verify_sig")
synth = _load("synthetic_sig")
cs = _load("capture_sample")

BASE = "http://portal.test"
# Document numbers only shape the URIs; every body is synthetic.
EO_2012 = "5000202407080004"
EO_94 = "8900201909060013"

PDF_BYTES = (FIXTURES / "synthetic.pdf").read_bytes()
SIG_BYTES = (FIXTURES / "synthetic.base64.sig").read_bytes()
SIG_94 = (FIXTURES / "synthetic-gost94.pem.sig").read_bytes()
BODIES = {EO_2012: {"sig": SIG_BYTES, "pdf": PDF_BYTES}, EO_94: {"sig": SIG_94, "pdf": PDF_BYTES}}


def body(eo: str, kind: str) -> bytes:
    return BODIES[eo][kind]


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
    def __init__(
        self,
        status=200,
        data=b"",
        *,
        length="auto",
        chunk=4096,
        fail_after=None,
        content_type="application/octet-stream",
    ):
        self.status_code = status
        self.headers = {"Content-Type": content_type}
        if length == "auto":
            self.headers["Content-Length"] = str(len(data))
        elif length is not None:
            self.headers["Content-Length"] = str(length)
        self.data = data
        self.chunk = chunk
        self.fail_after = fail_after

    def __enter__(self):
        return self

    def __exit__(self, *exc):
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


def document(eo: str, n: int = 1):
    return cs.SampleDocument(f"00000000-0000-0000-0000-{n:012d}", eo, eo[:4], int(eo[4:8]), 1)


def ok(eo: str, *, pdf=None, sig=None) -> dict:
    sig_uri, pdf_uri = uris(eo)
    return {
        sig_uri: [Response(data=sig if sig is not None else body(eo, "sig"))],
        pdf_uri: [Response(data=pdf if pdf is not None else body(eo, "pdf"))],
    }


class Store:
    """In memory, with the 013/014 checks of validate_record and the reuse rules of the
    real one: an artifact is unique on (URI, type, sha256), new bytes supersede the current
    row of that document and type, and a check is unique on (content row, signature row,
    verifier version)."""

    def __init__(self, strata=(), documents=(), *, schema=True, name="law7_104_scratch"):
        self._strata = list(strata)
        self._documents = list(documents)
        self.schema = schema
        self.name = name
        self.artifacts: dict[tuple, object] = {}
        self.retrievals: list = []
        self.checks: list = []  # (document_id, content row, signature row, CheckRow)
        self.superseded: dict[str, str] = {}  # artifact id -> the id of the row that replaced it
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
        key = lambda d: hashlib.md5(f"{seed}:{d.eo_number}".encode()).hexdigest()  # noqa: E731
        for d in sorted(self._documents, key=key):
            ranked.setdefault((d.block, d.year), []).append(d)
        out = []
        for k, docs in ranked.items():
            for rank, d in enumerate(docs[: alloc.get(k, 0)], 1):
                out.append(cs.SampleDocument(d.document_id, d.eo_number, d.block, d.year, rank))
        return out

    def _has(self, doc_id, verifier_id, version):
        return any(
            d == doc_id and (c.verifier_id, c.verifier_version) == (verifier_id, version)
            for d, _, _, c in self.checks
        )

    def checked(self, ids, verifier_id, version):
        return {i for i in ids if self._has(i, verifier_id, version)}

    def _artifact(self, a):
        key = (a.source_uri, a.artifact_type, a.source_sha256)
        if key in self.artifacts:
            return self.artifacts[key], False
        for old in self.artifacts.values():
            current = old.id not in self.superseded
            if current and (old.document_id, old.artifact_type) == (a.document_id, a.artifact_type):
                self.superseded[old.id] = a.id
        self.artifacts[key] = a
        return a, True

    def write(self, record):
        cs.validate_record(record)
        self.writes += 1
        result = cs.WriteResult()
        stored = {}
        for a in record.artifacts:
            stored[id(a)], inserted = self._artifact(a)
            result.artifacts[a.artifact_type] = "new" if inserted else "reused"
        self.retrievals.extend(record.retrievals)
        c = record.check
        if c is not None:
            content = stored[id(c.content_artifact)]
            sig = stored[id(c.signature_artifact)] if c.signature_artifact else None
            pair = (content.id, sig.id if sig else None, c.verifier_id, c.verifier_version)
            exists = any(
                (p.id, s.id if s else None, k.verifier_id, k.verifier_version) == pair
                for _, p, s, k in self.checks
            )
            if not exists:
                self.checks.append((record.document.document_id, content, sig, c))
            result.check = "existing" if exists else "new"
        return result

    def outcomes(self, ids, verifier_id, version):
        out = {}
        for i in ids:
            found = [c for d, _, _, c in self.checks if d == i and c.verifier_id == verifier_id]
            found = [c for c in found if c.verifier_version == version]
            tried = any(r.document_id == i for r in self.retrievals)
            check = found[-1] if found else None
            digest = (check.signer_observed or {}).get("digest_algorithm") if check else None
            out[i] = (
                cs.classify(
                    check.signature_served if check else None,
                    check.content_bound if check else None,
                    tried,
                ),
                cs.reason_label(check.reason, digest) if check else None,
            )
        return out

    def recheck_candidates(self, ids, verifier_id, version):
        out = []
        for i in ids:
            if self._has(i, verifier_id, version):
                continue
            earlier = [(p, s) for d, p, s, c in self.checks if d == i and s is not None]
            if earlier:
                p, s = earlier[-1]
                out.append(
                    cs.RecheckCandidate(
                        i, p.id, p.source_uri, p.source_sha256, p.bytes_uri,
                        s.id, s.source_sha256, s.bytes_uri,
                    )  # fmt: skip
                )
        return out

    def write_recheck(self, candidate, retrievals, check):
        cs.validate_recheck(candidate, retrievals, check)
        self.retrievals.extend(retrievals)
        if check is not None:
            p = next(a for a in self.artifacts.values() if a.id == candidate.content_artifact_id)
            s = next(a for a in self.artifacts.values() if a.id == candidate.signature_artifact_id)
            self.checks.append((candidate.document_id, p, s, check))

    def refetch_candidates(self, ids, verifier_id, version, reasons):
        """As REFETCH_SQL: the latest check by this version, not yet fetched once more."""
        out = []
        for i in ids:
            mine = [
                (p, s, c)
                for d, p, s, c in self.checks
                if d == i and (c.verifier_id, c.verifier_version) == (verifier_id, version)
            ]
            if not mine:
                continue
            p, s, c = max(mine, key=lambda m: m[2].verified_at)
            if c.content_bound != "not_bound" or c.reason not in reasons or s is None:
                continue
            since = min(
                k.verified_at for _, _, k in mine
                if k.content_bound == "not_bound" and k.reason in reasons
            )  # fmt: skip

            def last_try(artifact_type, i=i, since=since):
                tries = [
                    r
                    for r in self.retrievals
                    if (r.document_id, r.artifact_type) == (i, artifact_type)
                    and r.attempted_at > since
                ]  # on a tie the incomplete one is the latest, as in REFETCH_SQL
                return max(tries, key=lambda r: (r.attempted_at, r.artifact is None), default=None)

            if all(
                (r := last_try(t)) is not None and r.artifact is not None for t in (cs.PDF, cs.SIG)
            ):
                continue  # settled: the latest PDF and .sig retrieval are both complete
            out.append(
                cs.RefetchCandidate(
                    i, c.content_bound, c.reason, c.verified_at,
                    p.id, p.source_uri, p.source_sha256, p.source_bytes_len,
                    s.id, s.source_uri, s.source_sha256, s.source_bytes_len,
                )  # fmt: skip
            )
        return out


def make_fetcher(clock: Clock, session: Session, delay: float = 2.0):
    return cs.Fetcher(
        session,
        pacer=cs.Pacer(delay, sleep=clock.sleep, clock=clock),
        timeout=30.0,
        backoff=lambda n: float(2**n),  # calculate_backoff_delay with its defaults
        clock=clock,
    )


def capture(eo: str, script: dict, *, settings=None, n: int = 1):
    clock = Clock()
    session = Session(clock, script)
    settings = settings or cs.Settings(base_url=BASE)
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
    record, log, session, _ = capture(EO_2012, ok(EO_2012))
    [sig] = by_type(record, cs.SIG)
    [pdf] = by_type(record, cs.PDF)
    assert [c[1] for c in session.calls] == [sig_uri, pdf_uri]  # the .sig first
    assert sig.raw_bytes is None and sig.bytes_uri is None  # no signature bytes in the database
    assert sig.source_sha256 == hashlib.sha256(SIG_BYTES).hexdigest()
    assert sig.source_bytes_len == len(SIG_BYTES)
    assert pdf.raw_bytes is None and pdf.bytes_uri is None
    assert pdf.source_sha256 == hashlib.sha256(PDF_BYTES).hexdigest()
    assert pdf.source_uri == pdf_uri and pdf.content_length == pdf.source_bytes_len
    assert [r.artifact for r in record.retrievals] == [sig, pdf]
    check = record.check
    assert check.signature_served is True
    assert check.content_artifact is pdf and check.signature_artifact is sig
    assert (check.content_bound, check.reason) == ("content_bound", None)
    assert check.chain_validation == "not_performed"
    assert check.signer_authority == "observed" and check.signer_observed
    assert vs.allowlist_violations(check.signer_observed) == []
    assert (check.verifier_id, check.verifier_version) == ("law7.verify_sig", "0.1.1")
    assert log["content_bound"] == "content_bound" and log["source_encoding"] == "base64"


def test_the_log_line_carries_no_signer_field():
    _, log, _, _ = capture(EO_2012, ok(EO_2012))
    text = json.dumps(log)
    assert "Test Organisation" not in text and "subject" not in text and "issuer" not in text


def test_every_request_names_the_project_and_asks_for_identity_encoding():
    _, _, session, _ = capture(EO_2012, ok(EO_2012))
    for _, _, headers in session.calls:
        assert "github.com/mikhashev/law7" in headers["User-Agent"]
        assert headers["Accept-Encoding"] == "identity"
        assert headers["timeout"] == (30.0, 30.0)  # connect and per-read, not a total


def test_not_served_only_on_404_with_its_reason():
    sig_uri, pdf_uri = uris(EO_2012)
    record, log, session, _ = capture(
        EO_2012, {sig_uri: [Response(404, b"<html/>")], pdf_uri: [Response(data=PDF_BYTES)]}
    )
    assert len(session.calls) == 2  # a 404 is an answer: no retry
    assert [a.artifact_type for a in record.artifacts] == [cs.PDF]
    assert [(r.http_status, r.artifact) for r in record.retrievals][0] == (404, None)
    check = record.check
    assert check.signature_served is False and check.signature_artifact is None
    assert check.content_bound == "not_measured" and check.signer_authority == "not_measured"
    assert check.reason == "signature_not_served" == log["reason"]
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
        {sig_uri: [failure(), failure(), failure()], pdf_uri: [Response(data=PDF_BYTES)]},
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
    short = lambda: Response(200, SIG_BYTES[:100], length=len(SIG_BYTES))  # noqa: E731
    record, _, _, _ = capture(
        EO_2012, {sig_uri: [short(), short(), short()], pdf_uri: [Response(data=PDF_BYTES)]}
    )
    first = record.retrievals[0]
    assert first.http_status == 200
    assert first.error == f"truncated: received 100 of {len(SIG_BYTES)} bytes"
    assert first.artifact is None


def test_retry_then_success_logs_every_attempt():
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, _, _ = capture(
        EO_2012,
        {
            sig_uri: [
                Response(502),
                requests.exceptions.ReadTimeout("t"),
                Response(data=SIG_BYTES),
            ],
            pdf_uri: [Response(data=PDF_BYTES)],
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
        EO_2012, {sig_uri: [Response(status)], pdf_uri: [Response(data=PDF_BYTES)]}
    )
    assert len(session.calls) == 2
    assert record.check is None and log["sig"] == "failed"


def test_failed_pdf_leaves_no_check_even_with_a_signature():
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, _, _ = capture(
        EO_2012,
        {sig_uri: [Response(data=SIG_BYTES)], pdf_uri: [Response(500)] * 3},
    )
    assert [a.artifact_type for a in record.artifacts] == [cs.SIG]
    assert record.check is None


@pytest.mark.parametrize(
    "page,content_type",
    [
        (b"<!DOCTYPE html><html><body>Error</body></html>", "text/html"),
        (b"<html>", "application/octet-stream"),  # the type alone proves nothing
        (b"%PD", "application/pdf"),  # too short to be a PDF
    ],
)
def test_a_200_that_is_not_a_pdf_is_a_failed_attempt_not_an_artifact(page, content_type):
    sig_uri, pdf_uri = uris(EO_2012)
    record, log, session, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(data=SIG_BYTES)],
            pdf_uri: [Response(data=page, content_type=content_type)],
        },
    )
    assert len(session.calls) == 2  # not retried within the run
    assert by_type(record, cs.PDF) == []
    last = record.retrievals[-1]
    assert (last.http_status, last.artifact) == (200, None)
    assert last.error == f"not_a_pdf: content-type {content_type}"
    assert record.check is None  # so a resumed run tries the document again
    assert log["pdf"] == "failed"


def test_a_pdf_served_as_octet_stream_is_accepted():
    record, _, _, _ = capture(EO_2012, ok(EO_2012))
    assert record.retrievals[-1].error is None and by_type(record, cs.PDF)


def test_tampered_pdf_is_not_bound():
    pdf = bytearray(PDF_BYTES)
    pdf[50] ^= 1
    record, log, _, _ = capture(EO_2012, ok(EO_2012, pdf=bytes(pdf)))
    assert record.check.content_bound == "not_bound"
    assert record.check.reason == "message_digest_mismatch" == log["reason"]


def test_unparseable_signature_is_served_but_not_measured():
    record, log, _, _ = capture(EO_2012, ok(EO_2012, sig=SIG_BYTES[:500]))
    check = record.check
    assert check.signature_served is True and check.signature_artifact is not None
    assert check.content_bound == "not_measured" and check.signer_authority == "not_measured"
    assert check.reason == "signature_unparseable"


def test_gost_94_signature_skips_streebog_and_is_not_measured():
    record, log, _, _ = capture(EO_94, ok(EO_94))
    assert record.check.content_bound == "not_measured"
    assert record.check.signer_authority == "observed"
    assert record.check.reason == "digest_algorithm_unsupported"
    assert log["digest_algorithm"] == vs.OID_GOST_R_34_11_94


def test_pdf_is_hashed_in_chunks_with_the_right_digests():
    """Odd chunk sizes: the Streebog wrapper must still give the signed digest."""
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, _, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(data=SIG_BYTES, chunk=100)],
            pdf_uri: [Response(data=PDF_BYTES, chunk=7)],
        },
    )
    assert record.check.content_bound == "content_bound"


def test_requests_are_at_least_the_delay_apart():
    sig_uri, pdf_uri = uris(EO_2012)
    _, _, session, _ = capture(
        EO_2012,
        {
            sig_uri: [Response(503), Response(data=SIG_BYTES)],
            pdf_uri: [Response(data=PDF_BYTES)],
        },
    )
    starts = [t for t, _, _ in session.calls]
    ends = [t + 0.25 for t in starts]
    assert all(starts[i + 1] - ends[i] >= 2.0 - 1e-9 for i in range(len(starts) - 1))


# ---------------------------------------------------------------------------
# Kept files: relative keys outside the repository
# ---------------------------------------------------------------------------


def stores(tmp_path):
    return cs.Settings(
        base_url=BASE,
        sig_store=cs.ByteStore(tmp_path / "keep"),
        pdf_store=cs.ByteStore(tmp_path / "keep"),
    )


def test_keep_dirs_store_files_by_key_and_record_only_the_key(tmp_path):
    record, _, _, _ = capture(EO_2012, ok(EO_2012), settings=stores(tmp_path))
    [sig] = by_type(record, cs.SIG)
    [pdf] = by_type(record, cs.PDF)
    assert sig.bytes_uri == f"sig/{hashlib.sha256(SIG_BYTES).hexdigest()}.sig"
    assert pdf.bytes_uri == f"pdf/{hashlib.sha256(PDF_BYTES).hexdigest()}.pdf"
    assert sig.raw_bytes is None and pdf.raw_bytes is None
    assert (tmp_path / "keep" / sig.bytes_uri).read_bytes() == SIG_BYTES
    assert (tmp_path / "keep" / pdf.bytes_uri).read_bytes() == PDF_BYTES
    assert str(tmp_path) not in json.dumps([sig.bytes_uri, pdf.bytes_uri])


def test_a_failed_or_rejected_download_leaves_nothing_in_the_store(tmp_path):
    sig_uri, pdf_uri = uris(EO_2012)
    cut = lambda: Response(200, PDF_BYTES, chunk=16, fail_after=32)  # noqa: E731
    capture(
        EO_2012,
        {sig_uri: [Response(data=SIG_BYTES)], pdf_uri: [cut(), cut(), cut()]},
        settings=stores(tmp_path),
    )
    capture(
        EO_2012,
        {sig_uri: [Response(data=SIG_BYTES)], pdf_uri: [Response(data=b"<html>")]},
        settings=stores(tmp_path),
    )
    assert list((tmp_path / "keep" / "pdf").iterdir()) == []


@pytest.mark.parametrize(
    "inside", [".", "scripts", "scripts/test/fixtures/synthetic", "docker/backups"]
)
def test_a_keep_dir_inside_the_repository_is_refused(inside):
    with pytest.raises(ValueError, match="inside the repository"):
        cs.ByteStore(REPO_ROOT / inside)


@pytest.mark.parametrize(
    "uri",
    [
        "file:///C:/keep/sig/" + "a" * 64 + ".sig",
        "file://host/keep/x.sig",
        "C:/keep/sig/" + "a" * 64 + ".sig",
        "C:\\keep\\sig\\" + "a" * 64 + ".sig",
        "/var/keep/sig/" + "a" * 64 + ".sig",
        "\\\\server\\share\\x.sig",
        "../sig/" + "a" * 64 + ".sig",
        "sig/../../etc/passwd",
        "sig/" + "a" * 64 + ".pdf",  # kind and extension disagree
        "sig/" + "A" * 64 + ".sig",  # not a lowercase sha256
        "https://example.test/x.sig",
    ],
)
def test_a_bytes_uri_that_is_not_a_store_key_is_refused(uri):
    with pytest.raises(cs.ConstraintError):
        cs.check_bytes_uri(uri)
    record, _, _, _ = capture(EO_2012, ok(EO_2012))
    record.artifacts[0].bytes_uri = uri
    with pytest.raises(cs.ConstraintError):
        cs.validate_record(record)


def test_store_keys_are_accepted():
    cs.check_bytes_uri("sig/" + "0" * 64 + ".sig")
    cs.check_bytes_uri("pdf/" + "f" * 64 + ".pdf")
    cs.check_bytes_uri(None)


def test_the_store_refuses_a_kept_file_whose_bytes_changed(tmp_path):
    store = cs.ByteStore(tmp_path)
    key = store.put(cs.SIG, SIG_BYTES)
    assert store.get(key, hashlib.sha256(SIG_BYTES).hexdigest()) == SIG_BYTES
    store.path(key).write_bytes(SIG_BYTES + b"x")
    with pytest.raises(ValueError, match="recorded sha256"):
        store.get(key, hashlib.sha256(SIG_BYTES).hexdigest())


# ---------------------------------------------------------------------------
# validate_record mirrors migrations 013 and 014 and the personal-data rules
# ---------------------------------------------------------------------------


def _good_record():
    record, _, _, _ = capture(EO_2012, ok(EO_2012))
    return record


@pytest.mark.parametrize(
    "corrupt,message",
    [
        (lambda r: setattr(r.artifacts[0], "content_length", 1), "length differs"),
        (lambda r: setattr(r.artifacts[0], "raw_bytes", SIG_BYTES), "no bytes are kept"),
        (lambda r: setattr(r.artifacts[1], "raw_bytes", PDF_BYTES), "no bytes are kept"),
        (lambda r: setattr(r.check, "signer_observed", None), "observed"),
        (lambda r: setattr(r.check, "signature_artifact", None), "served needs an artifact"),
        (lambda r: setattr(r.check, "chain_validation", "valid"), "chain_validation"),
        (lambda r: setattr(r.check, "reason", "signature_invalid"), "reason"),
        (lambda r: setattr(r.retrievals[0], "error", "boom"), "clean 200"),
        (
            lambda r: (
                setattr(r.retrievals[0], "http_status", None),
                setattr(r.retrievals[0], "artifact", None),
            ),
            "outcome",
        ),
        (lambda r: setattr(r.check, "signature_served", False), "not served has no artifact"),
        (
            lambda r: r.check.signer_observed["certificate"]["subject"].update(SNILS=["0" * 11]),
            "allowlist",
        ),
    ],
)
def test_validate_record_rejects_what_the_rules_reject(corrupt, message):
    record = _good_record()
    corrupt(record)
    with pytest.raises(cs.ConstraintError, match=message):
        cs.validate_record(record)


def test_a_not_bound_check_needs_its_reason():
    pdf = bytearray(PDF_BYTES)
    pdf[50] ^= 1
    record, _, _, _ = capture(EO_2012, ok(EO_2012, pdf=bytes(pdf)))
    record.check.reason = None
    with pytest.raises(cs.ConstraintError, match="reason"):
        cs.validate_record(record)


def test_not_served_without_a_404_is_rejected():
    sig_uri, pdf_uri = uris(EO_2012)
    record, _, _, _ = capture(
        EO_2012, {sig_uri: [Response(404)], pdf_uri: [Response(data=PDF_BYTES)]}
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


def test_capture_order_is_rank_first_then_regional_oldest_first_then_federal():
    docs = [
        cs.SampleDocument("a", "0001201900000001", "0001", 2019, 1),
        cs.SampleDocument("b", "5000202400000001", "5000", 2024, 1),
        cs.SampleDocument("c", "8900201900000002", "8900", 2019, 2),
        cs.SampleDocument("d", "8900201900000001", "8900", 2019, 1),
        cs.SampleDocument("e", "5000201900000001", "5000", 2019, 1),
    ]
    order = [d.document_id for d in cs.capture_order(docs)]
    # Rank 1 of every stratum (regional 2019, regional 2024, federal), then rank 2.
    assert order == ["e", "d", "b", "a", "c"]


# Six strata of 2 to 12 documents: regional and federal, three years. Numbers only shape the
# URIs; every body is synthetic.
ORDER_STRATA = {
    ("5000", 2019): 12,
    ("8900", 2019): 6,
    ("5000", 2022): 4,
    ("9200", 2024): 3,
    ("0001", 2019): 5,
    ("0001", 2024): 2,
}


def _order_frame():
    docs, n = [], 0
    for (block, year), size in ORDER_STRATA.items():
        for i in range(size):
            n += 1
            eo = f"{block}{year}{i:08d}"
            docs.append(cs.SampleDocument(f"00000000-0000-0000-0000-{n:012d}", eo, block, year, 0))
    strata = [cs.Stratum(block, year, size) for (block, year), size in ORDER_STRATA.items()]
    return strata, docs


def _not_served_script(docs) -> dict:
    """Each signature 404 (one attempt), each PDF the synthetic one: one check per document."""
    script = {}
    for d in docs:
        sig_uri, pdf_uri = uris(d.eo_number)
        script[sig_uri] = [Response(404, b"<html/>")]
        script[pdf_uri] = [Response(data=PDF_BYTES)]
    return script


@pytest.mark.parametrize("limit", [1, 3, 6, 7])
def test_a_limited_run_takes_one_document_per_stratum_before_a_second(limit):
    """Regression (issue #104): the order was (federal, year, rank, block), so a first run
    of 1,000 documents took only regional 2019-2020 strata."""
    strata, docs = _order_frame()
    store = Store(strata, docs)
    _, alloc, documents = cs.plan(store, 24, 1, "seed")
    assert len(documents) == 24 and len({d.document_id for d in documents}) == 24
    clock = Clock()
    fetcher = make_fetcher(clock, Session(clock, _not_served_script(documents)))
    summary = cs.run(
        store, fetcher, cs.Settings(base_url=BASE), documents, limit=limit, log_line=lambda _: None
    )
    assert summary["attempted"] == limit
    by_id = {d.document_id: d for d in documents}
    taken = [by_id[doc_id] for doc_id, _, _, _ in store.checks]
    assert len({(d.block, d.year) for d in taken}) == min(limit, len(strata))
    assert {d.rank for d in taken} == ({1} if limit <= len(strata) else {1, 2})
    if limit >= 5:  # five regional strata come first inside rank 1, then the federal ones
        assert {d.year for d in taken} == {2019, 2022, 2024}


def test_the_full_run_order_takes_every_sampled_document_exactly_once():
    """Neighbour of the limit test: resumed in pieces, the run still covers the sample once."""
    strata, docs = _order_frame()
    store = Store(strata, docs)
    _, alloc, documents = cs.plan(store, 24, 1, "seed")
    assert sum(alloc.values()) == len(documents) == 24
    ordered = cs.capture_order(documents)
    assert sorted(d.document_id for d in ordered) == sorted(d.document_id for d in documents)
    assert ordered == cs.capture_order(list(reversed(documents)))  # total, reproducible
    clock = Clock()
    session = Session(clock, _not_served_script(documents))
    fetcher = make_fetcher(clock, session)
    settings = cs.Settings(base_url=BASE)
    attempted = 0
    for limit in (5, 5, 1, None):
        attempted += cs.run(
            store, fetcher, settings, documents, limit=limit, log_line=lambda _: None
        )["attempted"]
    assert attempted == 24
    assert sorted(doc_id for doc_id, _, _, _ in store.checks) == sorted(
        d.document_id for d in documents
    )
    assert len(session.calls) == 2 * 24  # one .sig and one PDF request per document
    again = cs.run(store, fetcher, settings, documents, limit=None, log_line=print)
    assert again["attempted"] == 0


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
# The run: resumable, limit, report, recheck
# ---------------------------------------------------------------------------


def _run_store_and_session(clock, copies=2):
    eos = [EO_2012, EO_94]
    docs = [document(eo, i) for i, eo in enumerate(eos, 1)]
    store = Store([cs.Stratum(d.block, d.year, 1) for d in docs], docs)
    script = {}
    for eo in eos:
        sig_uri, pdf_uri = uris(eo)
        script[sig_uri] = [Response(data=body(eo, "sig")) for _ in range(copies)]
        script[pdf_uri] = [Response(data=body(eo, "pdf")) for _ in range(copies)]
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


def test_a_not_a_pdf_document_is_tried_again_on_the_next_run():
    clock = Clock()
    doc = document(EO_2012, 1)
    store = Store([cs.Stratum(doc.block, doc.year, 1)], [doc])
    sig_uri, pdf_uri = uris(EO_2012)
    session = Session(
        clock,
        {
            sig_uri: [Response(data=SIG_BYTES), Response(data=SIG_BYTES)],
            pdf_uri: [Response(data=b"<html>", content_type="text/html"), Response(data=PDF_BYTES)],
        },
    )
    _, _, documents = cs.plan(store, 10, 1, "seed")
    fetcher, settings = make_fetcher(clock, session), cs.Settings(base_url=BASE)
    cs.run(store, fetcher, settings, documents, limit=None, log_line=lambda _: None)
    assert store.checks == []
    again = cs.run(store, fetcher, settings, documents, limit=None, log_line=lambda _: None)
    assert again["attempted"] == 1 and len(store.checks) == 1


def test_report_splits_not_measured_by_reason_with_gost_94_on_its_own_line():
    clock = Clock()
    store, session = _run_store_and_session(clock)
    strata, _, documents = cs.plan(store, 10, 1, "seed")
    fetcher = make_fetcher(clock, session)
    cs.run(store, fetcher, cs.Settings(base_url=BASE), documents, limit=None, log_line=print)
    result = cs.report(store, strata, documents)
    assert result["verifier"] == "law7.verify_sig@0.1.1"
    rows = {(r["block"], r["year"]): r for r in result["strata"]}
    assert rows[("5000", 2024)]["content_bound"] == 1
    gost94 = "digest_algorithm_unsupported: GOST R 34.11-94 (1.2.643.2.2.9)"
    assert rows[("8900", 2019)]["not_measured"] == 1
    assert rows[("8900", 2019)]["not_measured_by_reason"] == {gost94: 1}
    assert result["not_measured_by_reason"] == {gost94: 1}
    assert rows[("8900", 2019)]["served_wilson_95"] == pytest.approx(cs.wilson_interval(1, 1))
    assert result["totals"]["pending"] == 0
    json.dumps(result, default=str)


class OutcomeStore(Store):
    """A store whose outcomes are given per document, for the arithmetic of the report."""

    def __init__(self, strata, outcomes):
        super().__init__(strata)
        self._outcomes = outcomes

    def outcomes(self, ids, verifier_id, version):
        return {i: self._outcomes[i] for i in ids if i in self._outcomes}


def _shares_fixture():
    # (block, year, population): outcomes of the sampled documents
    plan = {
        ("5000", 2024, 1000): [
            ("content_bound", None),
            ("content_bound", None),
            ("not_measured", "digest_algorithm_unsupported"),
            ("not_served", "signature_not_served"),
            ("failed", None),  # no outcome: in neither numerator nor denominator
        ],
        ("5000", 2025, 1000): [("content_bound", None), ("content_bound", None)],
        ("0001", 2024, 500): [("not_served", "signature_not_served")] * 2,
    }
    strata, documents, outcomes = [], [], {}
    for (block, year, population), kinds in plan.items():
        strata.append(cs.Stratum(block, year, population))
        for rank, outcome in enumerate(kinds, 1):
            doc_id = f"00000000-0000-0000-0000-{len(documents) + 1:012d}"
            eo = f"{block}{year}0101{len(documents) + 1:04d}"
            documents.append(cs.SampleDocument(doc_id, eo, block, year, rank))
            outcomes[doc_id] = outcome
    return OutcomeStore(strata, outcomes), strata, documents


def test_report_gives_not_served_and_not_measured_shares_over_the_measured_documents():
    store, strata, documents = _shares_fixture()
    result = cs.report(store, strata, documents)

    def share(estimate):
        return estimate["proportion"]

    # Population-weighted over the measured documents (served or 404); the failed one is out.
    assert share(result["overall_not_served"]) == pytest.approx((1000 / 4 + 500 * 1) / 2500)
    assert share(result["overall_not_measured"]) == pytest.approx((1000 / 4) / 2500)
    regional, federal = result["by_class"]["regional"], result["by_class"]["federal"]
    assert share(regional["not_served"]) == pytest.approx(0.125)
    assert share(regional["not_measured"]) == pytest.approx(0.125)
    assert share(federal["not_served"]) == pytest.approx(1.0)
    assert share(result["by_year"]["2024"]["not_served"]) == pytest.approx(750 / 1500)
    assert share(result["by_year"]["2024"]["not_measured"]) == pytest.approx(250 / 1500)
    # The same denominator as served: served and not served add up to the whole.
    assert share(result["overall_served"]) + share(result["overall_not_served"]) == (
        pytest.approx(1.0)
    )
    for est in (result["overall_not_served"], result["overall_not_measured"]):
        assert est["n"] == 8 and est["population_covered"] == 2500
        assert est["interval"][0] < est["proportion"] < est["interval"][1]

    rows = {(r["block"], r["year"]): r for r in result["strata"]}
    first = rows[("5000", 2024)]
    assert first["not_served_share"] == pytest.approx(0.25)
    assert first["not_served_wilson_95"] == pytest.approx(cs.wilson_interval(1, 4))
    assert first["not_measured_share"] == pytest.approx(0.25)
    assert first["not_measured_wilson_95"] == pytest.approx(cs.wilson_interval(1, 4))
    # A stratum where the two counts differ: each share is taken from its own count.
    federal_row = rows[("0001", 2024)]
    assert federal_row["not_served_share"] == 1.0
    assert federal_row["not_measured_share"] == 0.0
    assert federal_row["not_measured_wilson_95"] == pytest.approx(cs.wilson_interval(0, 2))

    # The existing keys keep their values.
    assert share(result["overall_served"]) == pytest.approx((750 + 1000 + 0) / 2500)
    assert share(result["overall_content_bound"]) == pytest.approx((500 + 1000 + 0) / 2500)
    assert share(regional["served"]) == pytest.approx(0.875)
    assert share(regional["content_bound"]) == pytest.approx(0.75)
    assert share(federal["served"]) == 0.0 and share(federal["content_bound"]) == 0.0
    assert first["served_share"] == pytest.approx(0.75)
    assert first["content_bound_of_measured"] == pytest.approx(0.5)
    assert first["served_wilson_95"] == pytest.approx(cs.wilson_interval(3, 4))
    assert result["totals"] == {
        "content_bound": 4, "not_bound": 0, "not_measured": 1, "not_served": 3,
        "failed": 1, "pending": 0,
    }  # fmt: skip
    assert set(result) == {
        "verifier", "capture", "measured_at", "strata", "overall_served",
        "overall_content_bound", "overall_not_served", "overall_not_measured", "by_class",
        "by_year", "totals", "not_measured_by_reason", "not_bound_by_reason",
    }  # fmt: skip
    for group in (*result["by_class"].values(), *result["by_year"].values()):
        assert set(group) == {"served", "content_bound", "not_served", "not_measured"}
    json.dumps(result, default=str)


def test_a_share_of_zero_has_a_valid_interval():
    store, strata, documents = _shares_fixture()
    result = cs.report(store, strata, documents)
    # 2025: one stratum with neither not served nor not_measured; federal: no not_measured.
    for est in (
        result["by_year"]["2025"]["not_served"],
        result["by_year"]["2025"]["not_measured"],
        result["by_class"]["federal"]["not_measured"],
    ):
        assert est["proportion"] == 0.0
        assert est["effective_n"] == 2.0  # zero variance: the measured documents
        assert est["interval"] == pytest.approx(cs.wilson_interval(0, 2))
        low, high = est["interval"]
        assert low == 0.0 and 0.0 < high < 1.0
    row = {(r["block"], r["year"]): r for r in result["strata"]}[("5000", 2025)]
    assert row["not_served_share"] == 0.0 and row["not_measured_share"] == 0.0
    assert row["not_served_wilson_95"] == pytest.approx(cs.wilson_interval(0, 2))


def test_reason_labels():
    assert cs.reason_label("signature_not_served", None) == "signature_not_served"
    assert cs.reason_label("digest_algorithm_unsupported", "1.2.643.7.1.1.2.3") == (
        "digest_algorithm_unsupported: GOST R 34.11-2012 (Streebog-512) (1.2.643.7.1.1.2.3)"
    )
    assert cs.reason_label(None, None) is None


def _captured_with_stores(tmp_path, clock):
    store, session = _run_store_and_session(clock, copies=3)
    settings = stores(tmp_path)
    _, _, documents = cs.plan(store, 10, 1, "seed")
    fetcher = make_fetcher(clock, session)
    cs.run(store, fetcher, settings, documents, limit=None, log_line=lambda _: None)
    return store, session, settings, documents, fetcher


def test_recheck_reads_the_kept_signature_by_key_and_fetches_nothing(tmp_path, monkeypatch):
    clock = Clock()
    store, session, settings, documents, fetcher = _captured_with_stores(tmp_path, clock)
    calls = len(session.calls)
    monkeypatch.setattr(vs, "VERIFIER_VERSION", "0.1.2")  # a newer verifier
    summary = cs.recheck(store, fetcher, settings, documents, limit=None, log_line=print)
    assert summary == {"candidates": 2, "rechecked": 2, "skipped": 0}
    assert len(session.calls) == calls  # signature and PDF both read from the stores
    new = [c for _, _, _, c in store.checks if c.verifier_version == "0.1.2"]
    assert sorted((c.content_bound, c.reason) for c in new) == [
        ("content_bound", None),
        ("not_measured", "digest_algorithm_unsupported"),
    ]
    again = cs.recheck(store, fetcher, settings, documents, limit=None, log_line=print)
    assert again["candidates"] == 0


def test_recheck_without_a_kept_pdf_fetches_it_and_needs_the_recorded_hash(tmp_path, monkeypatch):
    clock = Clock()
    store, session, settings, documents, fetcher = _captured_with_stores(tmp_path, clock)
    settings = cs.Settings(base_url=BASE, sig_store=settings.sig_store)  # PDFs not kept
    monkeypatch.setattr(vs, "VERIFIER_VERSION", "0.1.2")
    _, pdf_uri = uris(EO_2012)
    session.script[pdf_uri] = [Response(data=PDF_BYTES + b"% replaced\n")]  # the file changed
    summary = cs.recheck(store, fetcher, settings, documents, limit=None, log_line=print)
    # GOST-94 needs no PDF; the Streebog one is skipped because the PDF changed
    assert summary == {"candidates": 2, "rechecked": 1, "skipped": 1}
    changed = [r for r in store.retrievals if r.error and r.error.startswith("content_changed")]
    assert len(changed) == 1 and changed[0].artifact is None


def test_recheck_needs_the_signature_store(tmp_path):
    clock = Clock()
    store, session, _, documents, fetcher = _captured_with_stores(tmp_path, clock)
    with pytest.raises(ValueError, match="keep-sig-dir"):
        cs.recheck(store, fetcher, cs.Settings(), documents, limit=None, log_line=print)


def test_recheck_refuses_a_tampered_kept_signature(tmp_path, monkeypatch):
    clock = Clock()
    store, session, settings, documents, fetcher = _captured_with_stores(tmp_path, clock)
    for kept in (tmp_path / "keep" / "sig").iterdir():
        kept.write_bytes(kept.read_bytes() + b" ")
    monkeypatch.setattr(vs, "VERIFIER_VERSION", "0.1.2")
    lines = []
    summary = cs.recheck(store, fetcher, settings, documents, limit=None, log_line=lines.append)
    assert summary["rechecked"] == 0 and summary["skipped"] == 2
    assert all("recorded sha256" in line["skipped"] for line in lines)


# ---------------------------------------------------------------------------
# Fetched once more: --refetch-not-bound
# ---------------------------------------------------------------------------

TAMPERED = bytes(b ^ 1 if i == 50 else b for i, b in enumerate(PDF_BYTES))  # not_bound
EO_OTHER = "5000202407080005"  # a second document in the stratum of EO_2012


@pytest.fixture
def ticking(monkeypatch):
    """Wall-clock time that always moves on, so "after the check" never ties on a coarse
    system clock."""
    start = datetime(2026, 12, 19, tzinfo=timezone.utc)
    tick = itertools.count()
    monkeypatch.setattr(cs, "utc_now", lambda: start + timedelta(seconds=next(tick)))


def _captured(clock, bodies: dict[str, tuple[bytes, bytes]]):
    """A store holding one capture of each document: ``bodies`` maps eo to (sig, pdf)."""
    docs = [document(eo, i) for i, eo in enumerate(bodies, 1)]
    sizes = Counter((d.block, d.year) for d in docs)
    store = Store([cs.Stratum(b, y, n) for (b, y), n in sizes.items()], docs)
    script = {}
    for eo, (sig, pdf) in bodies.items():
        sig_uri, pdf_uri = uris(eo)
        script[sig_uri] = [Response(data=sig)]
        script[pdf_uri] = [Response(data=pdf)]
    session = Session(clock, script)
    _, _, documents = cs.plan(store, 10, 1, "seed")
    fetcher = make_fetcher(clock, session)
    cs.run(store, fetcher, cs.Settings(base_url=BASE), documents, limit=None, log_line=print)
    assert all(not answers for answers in session.script.values())
    return store, session, fetcher, documents


def _serve(session, eo, sig, pdf):
    """Script the next answers for one document; a bytes value is a clean 200."""
    sig_uri, pdf_uri = uris(eo)
    wrap = lambda a: a if isinstance(a, (list, tuple)) else [Response(data=a)]  # noqa: E731
    session.script[sig_uri] = list(wrap(sig))
    session.script[pdf_uri] = list(wrap(pdf))


def _refetch(store, fetcher, documents, settings=None, limit=None):
    lines = []
    summary = cs.refetch(
        store,
        fetcher,
        settings or cs.Settings(base_url=BASE),
        documents,
        limit=limit,
        log_line=lines.append,
    )
    return summary, lines


def _pdf_rows(store, doc_id):
    return [
        a for a in store.artifacts.values() if a.document_id == doc_id and a.artifact_type == cs.PDF
    ]


def test_refetch_of_unchanged_files_adds_retrievals_only(ticking):
    clock = Clock()
    store, session, fetcher, documents = _captured(clock, {EO_2012: (SIG_BYTES, TAMPERED)})
    [(doc_id, _, _, first)] = store.checks
    assert (first.content_bound, first.reason) == ("not_bound", "message_digest_mismatch")
    artifacts, retrievals, calls = dict(store.artifacts), len(store.retrievals), len(session.calls)
    _serve(session, EO_2012, SIG_BYTES, TAMPERED)
    summary, [line] = _refetch(store, fetcher, documents)
    assert len(session.calls) == calls + 2  # the .sig, then the PDF, once each
    assert [c[1] for c in session.calls[-2:]] == list(uris(EO_2012))
    assert store.artifacts == artifacts  # identical bytes: the same rows, no new artifact
    assert len(store.retrievals) == retrievals + 2  # every GET is a retrieval
    assert all(r.artifact is not None for r in store.retrievals[-2:])
    assert [c for _, _, _, c in store.checks] == [first]  # no duplicate, not overwritten
    assert (line["pdf_hash"], line["sig_hash"]) == ("same", "same")
    assert (line["pdf_row"], line["sig_row"], line["check"]) == ("reused", "reused", "existing")
    assert (line["content_bound"], line["reason"]) == ("not_bound", "message_digest_mismatch")
    assert line["pdf_sha256_before"] == line["pdf_sha256_after"]
    assert line["previous"]["content_bound"] == "not_bound"
    assert summary == {
        "candidates": 1,
        "attempted": 1,
        "pdf_hash": {"same": 1},
        "sig_hash": {"same": 1},
        "content_bound": {"not_bound": 1},
        "check": {"existing": 1},
    }
    # Fetched once: the next run selects nothing and makes no request.
    again, lines = _refetch(store, fetcher, documents)
    assert again["candidates"] == 0 and lines == [] and len(session.calls) == calls + 2


def test_refetch_of_a_changed_pdf_adds_an_artifact_keeps_the_old_one_and_checks_again(ticking):
    clock = Clock()
    store, session, fetcher, documents = _captured(clock, {EO_2012: (SIG_BYTES, TAMPERED)})
    [doc_id] = [d.document_id for d in documents]
    [old] = _pdf_rows(store, doc_id)
    [(_, _, old_sig, first)] = store.checks
    _serve(session, EO_2012, SIG_BYTES, PDF_BYTES)  # the portal now serves the signed bytes
    summary, [line] = _refetch(store, fetcher, documents)
    rows = _pdf_rows(store, doc_id)
    assert len(rows) == 2 and old in rows  # what was first served is kept
    [new] = [a for a in rows if a is not old]
    assert store.superseded == {old.id: new.id}  # the old row points at the new one
    assert old.source_sha256 == hashlib.sha256(TAMPERED).hexdigest()
    assert [(p, s, c.content_bound) for _, p, s, c in store.checks] == [
        (old, old_sig, "not_bound"),
        (new, old_sig, "content_bound"),
    ]
    assert store.checks[0][3] is first
    assert (line["pdf_hash"], line["sig_hash"]) == ("changed", "same")
    assert (line["pdf_row"], line["sig_row"], line["check"]) == ("new", "reused", "new")
    assert (line["content_bound"], line["reason"]) == ("content_bound", None)
    assert line["pdf_sha256_after"] == hashlib.sha256(PDF_BYTES).hexdigest()
    assert summary["pdf_hash"] == {"changed": 1} and summary["check"] == {"new": 1}
    assert _refetch(store, fetcher, documents)[0]["candidates"] == 0


def test_refetch_of_a_changed_signature_is_checked_and_still_fetched_only_once(ticking):
    """Neighbour: the .sig changes (another encoding of it), the PDF does not; the new pair
    is not_bound again and gets its own check, and the document is still not selected
    again, although its latest check is not_bound."""
    clock = Clock()
    store, session, fetcher, documents = _captured(clock, {EO_2012: (SIG_BYTES, TAMPERED)})
    der = (FIXTURES / "synthetic.der.sig").read_bytes()
    _serve(session, EO_2012, der, TAMPERED)
    _, [line] = _refetch(store, fetcher, documents)
    assert (line["pdf_hash"], line["sig_hash"]) == ("same", "changed")
    assert (line["pdf_row"], line["sig_row"], line["check"]) == ("reused", "new", "new")
    assert line["content_bound"] == "not_bound" and len(store.checks) == 2
    sigs = [a for a in store.artifacts.values() if a.artifact_type == cs.SIG]
    assert len(sigs) == 2 and len(store.superseded) == 1
    calls = len(session.calls)
    assert _refetch(store, fetcher, documents)[0]["candidates"] == 0
    assert len(session.calls) == calls


def test_refetch_selects_only_a_latest_not_bound_digest_mismatch(ticking):
    """Neighbouring inputs: content_bound, not_measured and not_bound for another reason
    are not selected; only the digest mismatch is."""
    clock = Clock()
    store, session, fetcher, documents = _captured(
        clock,
        {
            EO_2012: (SIG_BYTES, PDF_BYTES),  # content_bound
            EO_94: (SIG_94, PDF_BYTES),  # not_measured (GOST R 34.11-94)
            EO_OTHER: (SIG_BYTES, TAMPERED),  # not_bound, message_digest_mismatch
        },
    )
    bound = {d.eo_number: c.content_bound for d in documents for i, _, _, c in store.checks
             if i == d.document_id}  # fmt: skip
    assert bound == {EO_2012: "content_bound", EO_94: "not_measured", EO_OTHER: "not_bound"}
    found = cs.refetch_candidates(store, documents)
    assert [d.eo_number for d in documents if d.document_id in {c.document_id for c in found}] == [
        EO_OTHER
    ]
    store.checks[[d.eo_number for d in documents].index(EO_OTHER)][3].reason = "signature_invalid"
    assert cs.refetch_candidates(store, documents) == []


def test_refetch_ignores_checks_by_another_verifier_version(ticking, monkeypatch):
    clock = Clock()
    store, _, _, documents = _captured(clock, {EO_2012: (SIG_BYTES, TAMPERED)})
    monkeypatch.setattr(vs, "VERIFIER_VERSION", "0.1.2")  # the report's version: not yet checked
    assert cs.refetch_candidates(store, documents) == []


def test_a_failed_refetch_is_logged_and_tried_again(ticking):
    clock = Clock()
    store, session, fetcher, documents = _captured(clock, {EO_2012: (SIG_BYTES, TAMPERED)})
    artifacts, checks = dict(store.artifacts), list(store.checks)
    _serve(session, EO_2012, SIG_BYTES, [Response(503)] * 3)
    summary, [line] = _refetch(store, fetcher, documents)
    assert line["pdf"] == "failed" and line["pdf_hash"] is None and line["sig_hash"] == "same"
    assert line["check"] is None and line["content_bound"] is None
    assert store.artifacts == artifacts and store.checks == checks
    assert [r.http_status for r in store.retrievals[-4:]] == [200, 503, 503, 503]
    assert summary["pdf_hash"] == {"none": 1}
    _serve(session, EO_2012, SIG_BYTES, TAMPERED)
    again, [line] = _refetch(store, fetcher, documents)  # not a measurement: selected again
    assert again["candidates"] == 1 and line["pdf_hash"] == "same"


def test_a_pair_split_across_two_failed_runs_is_selected_again(ticking):
    """Run 1 gets the .sig and not the PDF, run 2 the PDF and not the .sig: each type was
    retrieved completely once, but never both in one run, so nothing was measured and the
    document stays selected; a run that gets both settles it."""
    clock = Clock()
    store, session, fetcher, documents = _captured(clock, {EO_2012: (SIG_BYTES, TAMPERED)})
    _serve(session, EO_2012, SIG_BYTES, [Response(503)] * 3)
    assert _refetch(store, fetcher, documents)[0]["candidates"] == 1
    _serve(session, EO_2012, [Response(503)] * 3, TAMPERED)
    second, [line] = _refetch(store, fetcher, documents)
    assert (line["sig"], line["pdf"], line["check"]) == ("failed", "ok", None)
    assert len(store.checks) == 1
    assert len(cs.refetch_candidates(store, documents)) == 1  # no pair yet: selected again
    _serve(session, EO_2012, SIG_BYTES, TAMPERED)
    third, [line] = _refetch(store, fetcher, documents)
    assert third["candidates"] == 1 and (line["pdf_hash"], line["sig_hash"]) == ("same", "same")
    assert cs.refetch_candidates(store, documents) == []


def test_a_retry_inside_a_complete_run_settles_and_a_later_failure_reopens(ticking):
    """Neighbours of the split pair: a run that gets both after a retry of the PDF settles
    the document; a later run that fails one of them makes it a candidate again."""
    clock = Clock()
    store, session, fetcher, documents = _captured(clock, {EO_2012: (SIG_BYTES, TAMPERED)})
    _serve(session, EO_2012, SIG_BYTES, [Response(503), Response(data=TAMPERED)])
    _, [line] = _refetch(store, fetcher, documents)
    assert line["pdf_status"] == [503, 200] and line["pdf_hash"] == "same"
    assert cs.refetch_candidates(store, documents) == []
    [doc] = documents
    _serve(session, EO_2012, SIG_BYTES, [Response(503)] * 3)
    record, _ = cs.capture_document(doc, fetcher, cs.Settings(base_url=BASE), uris=uris(EO_2012))
    store.write(record)  # a later attempt that got the .sig only
    assert [c.document_id for c in cs.refetch_candidates(store, documents)] == [doc.document_id]


def test_a_signature_no_longer_served_on_refetch_is_the_latest_observation(ticking):
    """A .sig that answers 404 on the refetch gives a not-served check; the latest check
    wins, as everywhere in --report: the document counts as not_served, not not_bound, its
    not_bound check is kept, and it is not selected again."""
    clock = Clock()
    store, session, fetcher, documents = _captured(clock, {EO_2012: (SIG_BYTES, TAMPERED)})
    [(_, _, _, first)] = store.checks
    _serve(session, EO_2012, [Response(404)], TAMPERED)
    _, [line] = _refetch(store, fetcher, documents)
    assert (line["sig"], line["sig_hash"], line["pdf_hash"]) == ("not_found", None, "same")
    assert (line["check"], line["content_bound"]) == ("new", "not_measured")
    assert line["reason"] == "signature_not_served"
    assert store.checks[0][3] is first and len(store.checks) == 2
    strata, _, _ = cs.plan(store, 10, 1, "seed")
    totals = cs.report(store, strata, documents)["totals"]
    assert (totals["not_served"], totals["not_bound"]) == (1, 0)
    assert cs.refetch_candidates(store, documents) == []


def test_refetch_honours_the_limit_and_resumes(ticking):
    clock = Clock()
    store, session, fetcher, documents = _captured(
        clock, {EO_2012: (SIG_BYTES, TAMPERED), EO_OTHER: (SIG_BYTES, TAMPERED)}
    )
    for eo in (EO_2012, EO_OTHER):
        _serve(session, eo, SIG_BYTES, TAMPERED)
    first, lines = _refetch(store, fetcher, documents, limit=1)
    assert (first["candidates"], first["attempted"]) == (2, 1)
    assert lines[0]["eo_number"] == documents[0].eo_number  # plan order
    second, lines = _refetch(store, fetcher, documents)
    assert (second["candidates"], second["attempted"]) == (1, 1)
    assert lines[0]["eo_number"] == documents[1].eo_number


def test_refetch_keeps_files_by_key_and_logs_no_signer_field(ticking, tmp_path):
    clock = Clock()
    store, session, fetcher, documents = _captured(clock, {EO_2012: (SIG_BYTES, TAMPERED)})
    _serve(session, EO_2012, SIG_BYTES, PDF_BYTES)
    _, [line] = _refetch(store, fetcher, documents, settings=stores(tmp_path))
    kept = tmp_path / "keep" / "pdf" / f"{hashlib.sha256(PDF_BYTES).hexdigest()}.pdf"
    assert kept.read_bytes() == PDF_BYTES
    text = json.dumps(line)
    assert "Test Organisation" not in text and "subject" not in text and "issuer" not in text
    assert hashlib.sha256(SIG_BYTES).hexdigest() not in text  # signature: same/changed only


# ---------------------------------------------------------------------------
# Command line safety
# ---------------------------------------------------------------------------


class Engine:
    def connect(self):
        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def commit(self):
                pass

        return Connection()

    def dispose(self):
        pass


def _main(argv, store, session=None):
    seen = {}

    def connect(database, config):
        seen["database"] = database
        return Engine(), f"postgresql://law7@localhost:5433/{database}"

    code = cs.main(argv, connect=connect, session=session, store_factory=lambda conn: store)
    return code, seen


def _never(*args):
    pytest.fail("connected")


def test_database_is_required():
    with pytest.raises(SystemExit) as exc:
        cs.main([], connect=_never)
    assert exc.value.code == 2


def test_working_database_needs_yes():
    with pytest.raises(SystemExit) as exc:
        cs.main(["--database", "LAW7"], connect=_never)
    assert exc.value.code == 2


def test_database_comes_only_from_the_argument(monkeypatch, capsys):
    monkeypatch.setenv("DB_NAME", "law7")
    store = Store(strata_fixture()[:1], [], name="law7_104_scratch")
    code, seen = _main(["--database", "law7_104_scratch", "--dry-run", "--sample-size", "3"], store)
    assert code == 0 and seen["database"] == "law7_104_scratch"
    assert "target database: postgresql://law7@localhost:5433/law7_104_scratch" in (
        capsys.readouterr().err
    )


def test_refuses_without_migrations_013_and_014(capsys):
    code, _ = _main(["--database", "law7_104_scratch"], Store(schema=False), session=object())
    assert code == 2 and "migrations 013" in capsys.readouterr().err


def test_refuses_when_connected_to_another_database(capsys):
    code, _ = _main(["--database", "law7_104_scratch"], Store(name="law7"))
    assert code == 2 and "refusing" in capsys.readouterr().err


def test_dry_run_makes_no_request_and_no_write(capsysbinary):
    class Exploding:
        headers: dict = {}

        def get(self, *a, **k):
            pytest.fail("a request in a dry run")

    docs = [document(EO_2012, 1), document(EO_94, 2)]
    store = Store([cs.Stratum(d.block, d.year, 1) for d in docs], docs)
    code, _ = _main(
        ["--database", "law7_104_scratch", "--dry-run", "--sample-size", "2"],
        store,
        session=Exploding(),
    )
    assert code == 0 and store.writes == 0
    printed = json.loads(capsysbinary.readouterr().out.decode("utf-8"))
    assert printed["design"]["sample_size"] == 2 and len(printed["first"]) == 2


def test_request_delay_below_the_configured_minimum_is_refused():
    with pytest.raises(SystemExit) as exc:
        cs.main(["--database", "x", "--request-delay", "0.5"], connect=_never)
    assert exc.value.code == 2


@pytest.mark.parametrize("flag", ["--keep-sig-dir", "--keep-pdf-dir"])
def test_a_keep_dir_inside_the_repository_is_refused_on_the_command_line(flag):
    with pytest.raises(SystemExit) as exc:
        cs.main(["--database", "x", flag, str(REPO_ROOT / "scripts" / "keep")], connect=_never)
    assert exc.value.code == 2


def test_recheck_needs_keep_sig_dir_on_the_command_line():
    with pytest.raises(SystemExit) as exc:
        cs.main(["--database", "x", "--recheck"], connect=_never)
    assert exc.value.code == 2


@pytest.mark.parametrize("other", ["--report", "--recheck"])
def test_refetch_not_bound_goes_alone_or_with_dry_run(other, tmp_path):
    argv = ["--database", "x", "--refetch-not-bound", other, "--keep-sig-dir", str(tmp_path)]
    with pytest.raises(SystemExit) as exc:
        cs.main(argv, connect=_never)
    assert exc.value.code == 2


def test_refetch_not_bound_on_the_working_database_needs_yes():
    with pytest.raises(SystemExit) as exc:
        cs.main(["--database", "law7", "--refetch-not-bound"], connect=_never)
    assert exc.value.code == 2


def test_refetch_dry_run_lists_candidates_and_makes_no_request_and_no_write(ticking, capsysbinary):
    class Exploding:
        headers: dict = {}

        def get(self, *a, **k):
            pytest.fail("a request in a dry run")

    clock = Clock()
    store, _, _, documents = _captured(
        clock, {EO_2012: (SIG_BYTES, TAMPERED), EO_94: (SIG_94, PDF_BYTES)}
    )
    store.name = "law7"
    writes, retrievals = store.writes, len(store.retrievals)
    capsysbinary.readouterr()
    code, _ = _main(
        ["--database", "law7", "--refetch-not-bound", "--dry-run", "--sample-size", "10"],
        store,
        session=Exploding(),
    )  # no --yes needed: a dry run writes nothing
    assert code == 0 and store.writes == writes and len(store.retrievals) == retrievals
    printed = json.loads(capsysbinary.readouterr().out.decode("utf-8"))
    assert printed["candidates"] == 1 and printed["reasons"] == ["message_digest_mismatch"]
    [listed] = printed["listed"]
    assert listed["eo_number"] == EO_2012 and listed["reason"] == "message_digest_mismatch"
    assert listed["pdf_uri"] == uris(EO_2012)[1]


def test_refetch_from_the_command_line_writes_one_jsonl_line_per_document(
    ticking, tmp_path, monkeypatch
):
    clock = Clock()
    store, session, _, _ = _captured(clock, {EO_2012: (SIG_BYTES, TAMPERED)})
    store.name = "law7"
    real = cs.Pacer  # the command line paces in real time; the fake session needs no pause
    monkeypatch.setattr(cs, "Pacer", lambda delay: real(delay, sleep=lambda _: None))
    _serve(session, EO_2012, SIG_BYTES, TAMPERED)
    out = tmp_path / "refetch.jsonl"
    code, _ = _main(
        [
            "--database", "law7", "--yes", "--refetch-not-bound", "--sample-size", "10",
            "--request-delay", "2", "--results-jsonl", str(out),
        ],
        store,
        session=session,
    )  # fmt: skip
    assert code == 0
    [line] = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert (line["pdf_hash"], line["sig_hash"], line["check"]) == ("same", "same", "existing")
    assert line["capture"] == "law7.capture_sample@0.1.3"
