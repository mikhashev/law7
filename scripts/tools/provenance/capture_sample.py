#!/usr/bin/env python
"""Capture a stratified sample of publication PDFs and their detached signatures (issue #104).

For each sampled document this tool fetches ``/file/sig?eoNumber=...`` and then
``/file/pdf?eoNumber=...`` from publication.pravo.gov.ru, records every attempt in
``source_retrievals``, every complete HTTP 200 download in ``source_artifacts`` and one
``signature_checks`` row per verifier version (migration 013_source_provenance.sql; statuses
in docs/SCOPE.md section 1.4; the sample design in docs/SCOPE.md section 3.1).

* **Sample.** Strata are the four-digit block prefix of ``eo_number`` times the publication
  year (``documents.publication_block_id`` is empty, so the prefix is the block). Each stratum
  gets ``--min-per-stratum`` documents (all of them when it is smaller), the rest of
  ``--sample-size`` goes to strata in proportion to their size. Inside a stratum documents are
  ranked by ``md5(seed:eo_number)``, so the sample is reproducible from ``--seed`` alone.
  Capture order: by rank first, so every stratum gives its first document before any
  stratum gives its second, and a run cut short (``--limit``) reaches as many strata as it
  has documents, up to all of them; inside one rank, regional before federal (block
  ``0001``), then oldest year first, then block and ``eo_number``.
* **Per document.** The ``.sig`` first: a served signature decides whether the PDF needs a
  Streebog-256 besides its sha256. Both are streamed in chunks and hashed on the fly; the
  PDF is never held in memory, and a 200 whose body does not start with ``%PDF-`` is a failed
  attempt (``not_a_pdf``), not an artifact. Neither the ``.sig`` nor the PDF bytes go into the
  database (``raw_bytes`` stays NULL: a signature's certificate names a person). With
  ``--keep-sig-dir`` / ``--keep-pdf-dir`` the files are kept in a local directory outside the
  repository, and ``bytes_uri`` records only their relative key (``sig/<sha256>.sig``). At
  least ``--request-delay`` seconds (default ``IMPORT_REQUEST_DELAY``) separate the end of one
  request from the start of the next. A 5xx, 429, timeout, connection error or truncated body
  is retried with ``calculate_backoff_delay`` on top of the delay, three attempts at most.
  ``signature_served = false`` only after a 404; any other failure leaves no check. Every
  check records its reason (migration 014).
* **Resumable.** A document that already has a check by this verifier version is skipped.
  ``--recheck`` checks documents again with a newer verifier version, reading the kept
  ``.sig`` by its key instead of fetching it.
* **Fetched once more.** ``--refetch-not-bound`` fetches the ``.sig`` and the PDF again, from
  the URIs recorded, for every sampled document whose latest check by this verifier version
  is ``not_bound`` with ``message_digest_mismatch``, and says per document whether each hash
  is the same as in that check or changed, and the new verdict. The rows are written as by a
  capture: every attempt a retrieval; identical bytes reuse their artifact row; new bytes are
  a new row, and the old row is kept and marked ``superseded_by`` it; a check is added only
  for a (PDF, signature) pair this verifier version has not checked. A document is fetched
  once: it is not selected again when, after its first such check, its latest PDF and its
  latest ``.sig`` retrieval are both complete. A run fetches the ``.sig`` and then the PDF,
  so that holds only after one run got both; a failed attempt is tried again by the next run.
* **Safety.** The database comes only from ``--database`` (never ``DB_NAME``); host, port,
  user and password come from the pipeline settings. The tool prints the target before it
  starts, refuses a database without migrations 013 and 014, refuses the working ``law7``
  database without ``--yes``, and refuses a keep directory inside the repository.
  ``--dry-run`` prints the design and the first documents of the plan and makes no request
  and no write. ``--report`` prints per-stratum results, ``not_measured`` split by reason.

Usage::

    python scripts/tools/provenance/capture_sample.py --database law7_104_scratch --dry-run
    python scripts/tools/provenance/capture_sample.py --database law7_104_scratch --limit 30
    python scripts/tools/provenance/capture_sample.py --database law7_104_scratch --report
    python scripts/tools/provenance/capture_sample.py --database law7_104_scratch \
        --refetch-not-bound --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Protocol

_HERE = Path(__file__).resolve().parent
for _path in (_HERE, _HERE.parents[1]):  # verify_sig, then scripts/ (for core.config)
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import verify_sig as vs  # noqa: E402

CAPTURE_ID = "law7.capture_sample"
CAPTURE_VERSION = "0.1.3"
USER_AGENT = f"{CAPTURE_ID}/{CAPTURE_VERSION} (+https://github.com/mikhashev/law7)"
DEFAULT_BASE_URL = "http://publication.pravo.gov.ru"
WORKING_DATABASE = "law7"
FEDERAL_BLOCK = "0001"
MAX_ATTEMPTS = 3
CHUNK_SIZE = 1 << 16
Z_95 = 1.959963984540054

PDF = "pdf_as_published"
SIG = "detached_signature"

PROVENANCE_TABLES = ("source_artifacts", "source_retrievals", "signature_checks")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Sample design
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Stratum:
    block: str
    year: int
    population: int

    @property
    def key(self) -> tuple[str, int]:
        return (self.block, self.year)

    @property
    def federal(self) -> bool:
        return self.block == FEDERAL_BLOCK


@dataclass(frozen=True)
class SampleDocument:
    document_id: str
    eo_number: str
    block: str
    year: int
    rank: int
    pdf_file_size: int | None = None

    @property
    def federal(self) -> bool:
        return self.block == FEDERAL_BLOCK


def allocate(strata: Iterable[Stratum], total: int, minimum: int) -> dict[tuple[str, int], int]:
    """Documents per stratum: ``minimum`` each (or all), the rest in proportion to size.

    Proportional shares are rounded by largest remainder and capped at the stratum size; what
    a cap frees goes round again, so the result sums to ``min(total, population)`` exactly.
    """
    strata = sorted(strata, key=lambda s: s.key)
    if total < 0 or minimum < 0:
        raise ValueError("sample size and minimum must not be negative")
    population = sum(s.population for s in strata)
    target = min(total, population)
    alloc = {s.key: min(s.population, minimum) for s in strata}
    if sum(alloc.values()) > target:
        raise ValueError(
            f"the minimum of {minimum} per stratum needs {sum(alloc.values())} documents, "
            f"more than the sample size {target}"
        )
    while True:
        remaining = target - sum(alloc.values())
        open_strata = [s for s in strata if alloc[s.key] < s.population]
        if remaining == 0 or not open_strata:
            return alloc
        weight = sum(s.population for s in open_strata)
        shares = {s.key: remaining * s.population / weight for s in open_strata}
        whole = {key: math.floor(share) for key, share in shares.items()}
        left = remaining - sum(whole.values())
        by_remainder = sorted(open_strata, key=lambda s: (-(shares[s.key] - whole[s.key]), s.key))
        for s in by_remainder[:left]:
            whole[s.key] += 1
        for s in open_strata:
            alloc[s.key] = min(s.population, alloc[s.key] + whole[s.key])


def capture_order(documents: Iterable[SampleDocument]) -> list[SampleDocument]:
    """Rank first: one document per stratum in turn, over all strata.

    Every stratum's rank-1 document comes before any stratum's rank-2 one, so the first N
    documents of the plan reach min(N, number of strata) strata, whatever their class or
    year. Inside one rank: regional before federal, oldest year first, then block and
    ``eo_number``, which makes the order total and reproducible.
    """
    return sorted(documents, key=lambda d: (d.rank, d.federal, d.year, d.block, d.eo_number))


def _wilson(p: float, n: float, z: float = Z_95) -> tuple[float, float]:
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return (max(0.0, centre - half), min(1.0, centre + half))


def wilson_interval(successes: int, n: int, z: float = Z_95) -> tuple[float, float] | None:
    """Wilson score interval for a binomial proportion; None when ``n`` is 0."""
    if n <= 0:
        return None
    if not 0 <= successes <= n:
        raise ValueError("successes must lie between 0 and n")
    return _wilson(successes / n, n, z)


@dataclass
class StratifiedEstimate:
    proportion: float | None
    interval: tuple[float, float] | None
    n: int
    effective_n: float | None
    population_covered: int
    population: int


def stratified_estimate(cells: Iterable[tuple[int, int, int]]) -> StratifiedEstimate:
    """Stratified proportion over ``(population, n, successes)`` cells, with a 95% interval.

    The point estimate weights each stratum's share by its population; the variance is the
    stratified one with the finite population correction. The interval is Wilson's on the
    effective sample size ``p(1-p)/Var`` (Kish), which stays inside [0, 1] and reduces to the
    plain Wilson interval for a single stratum or a proportional allocation. Strata with no
    measured document are left out and reported as uncovered population.
    """
    cells = list(cells)
    population = sum(N for N, _, _ in cells)
    measured = [(N, n, k) for N, n, k in cells if n > 0]
    covered = sum(N for N, _, _ in measured)
    n_total = sum(n for _, n, _ in measured)
    if not measured:
        return StratifiedEstimate(None, None, 0, None, 0, population)
    p = sum(N * k / n for N, n, k in measured) / covered
    variance = 0.0
    for N, n, k in measured:
        weight = N / covered
        ph = k / n
        fpc = (N - n) / (N - 1) if N > 1 else 0.0
        variance += weight * weight * ph * (1 - ph) / n * fpc
    if variance > 0 and 0 < p < 1:
        effective_n = p * (1 - p) / variance
    else:
        effective_n = float(n_total)
    effective_n = max(effective_n, 1.0)
    interval = _wilson(p, effective_n)
    return StratifiedEstimate(p, interval, n_total, effective_n, covered, population)


def design_summary(strata: list[Stratum], alloc: dict[tuple[str, int], int]) -> dict[str, Any]:
    """What a sample of this allocation can say, before any document is fetched."""
    population = sum(s.population for s in strata)
    sizes = sorted(alloc[s.key] for s in strata)
    n = sum(sizes)

    def half_width(p: float, cells: list[tuple[int, int]]) -> float | None:
        """Planned 95% half-width if the proportion were ``p`` in every stratum."""
        covered = sum(N for N, m in cells if m)
        if not covered:
            return None
        var = sum(
            (N / covered) ** 2 * p * (1 - p) / m * ((N - m) / (N - 1) if N > 1 else 0)
            for N, m in cells
            if m
        )
        return Z_95 * math.sqrt(var)

    cells = [(s.population, alloc[s.key]) for s in strata]
    kish = (
        n * sum((s.population / population) ** 2 / alloc[s.key] for s in strata if alloc[s.key])
        if n
        else None
    )
    median = sizes[len(sizes) // 2] if sizes else 0
    per_stratum = wilson_interval(median // 2, median) if median else None
    blocks = sorted({s.block for s in strata})
    years = sorted({s.year for s in strata})
    return {
        "population": population,
        "strata": len(strata),
        "blocks": len(blocks),
        "years": years,
        "sample_size": n,
        "per_stratum_n": {"min": sizes[0] if sizes else 0, "median": median, "max": sizes[-1]},
        "regional_n": sum(alloc[s.key] for s in strata if not s.federal),
        "federal_n": sum(alloc[s.key] for s in strata if s.federal),
        "kish_design_effect": kish,
        "overall_half_width_95": {
            "p=0.5": half_width(0.5, cells),
            "p=0.9": half_width(0.9, cells),
            "p=0.97": half_width(0.97, cells),
        },
        "median_stratum_wilson_95_at_p=0.5": per_stratum,
    }


def size_summary(documents: list[SampleDocument]) -> dict[str, Any]:
    """``documents.pdf_file_size`` of the sample: what a full run will download and hash."""
    sizes = sorted(d.pdf_file_size for d in documents if d.pdf_file_size is not None)
    if not sizes:
        return {"known": 0}

    def q(fraction: float) -> int:
        return sizes[min(len(sizes) - 1, int(fraction * len(sizes)))]

    return {
        "known": len(sizes),
        "unknown": len(documents) - len(sizes),
        "total_bytes": sum(sizes),
        "p50": q(0.5),
        "p90": q(0.9),
        "p99": q(0.99),
        "max": sizes[-1],
    }


# ---------------------------------------------------------------------------
# HTTP: one attempt, retries, pacing
# ---------------------------------------------------------------------------


@dataclass
class Attempt:
    """One request as observed. ``complete`` only for an HTTP 200 whose body arrived in full
    (and, for a PDF, starts with ``%PDF-``)."""

    uri: str
    artifact_type: str
    attempted_at: datetime
    http_status: int | None = None
    error: str | None = None
    complete: bool = False
    final: bool = False  # a failure that a retry in the same run would not change
    retrieved_at: datetime | None = None
    content_type: str | None = None
    content_length: int | None = None
    sha256: str | None = None
    nbytes: int = 0
    raw: bytes | None = None
    streebog256: bytes | None = None
    stored_key: str | None = None
    seconds: float = 0.0

    @property
    def retryable(self) -> bool:
        if self.complete or self.final:
            return False
        if self.http_status is None:  # timeout, connection error
            return True
        return self.http_status >= 500 or self.http_status == 429 or self.http_status == 200


@dataclass
class Fetch:
    """All attempts for one URI. ``outcome`` is ok, not_found (404) or failed."""

    attempts: list[Attempt]

    @property
    def last(self) -> Attempt:
        return self.attempts[-1]

    @property
    def outcome(self) -> str:
        if self.last.complete:
            return "ok"
        if self.last.http_status == 404 and self.last.error is None:
            return "not_found"
        return "failed"


class Pacer:
    """At least ``delay`` seconds between the end of one request and the start of the next."""

    def __init__(self, delay: float, sleep=time.sleep, clock=time.monotonic) -> None:
        self.delay = delay
        self.sleep = sleep
        self.clock = clock
        self._last_end: float | None = None

    def wait(self, extra: float = 0.0) -> None:
        if self._last_end is None and not extra:
            return
        due = (self._last_end if self._last_end is not None else self.clock()) + self.delay + extra
        pause = due - self.clock()
        if pause > 0:
            self.sleep(pause)

    def done(self) -> None:
        self._last_end = self.clock()


def _header_int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None and value.strip().isdigit() else None
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Kept files: outside the repository and the database, addressed by a relative key
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[3]
PDF_MAGIC = b"%PDF-"
# The only form a bytes_uri this tool writes may take: a key relative to a store whose
# base directory is a run parameter and never goes into the database.
STORE_KEY = re.compile(r"^(sig|pdf)/[0-9a-f]{64}\.(sig|pdf)$")
KIND_BY_TYPE = {SIG: "sig", PDF: "pdf"}


def check_bytes_uri(uri: str | None) -> None:
    """Refuse anything but a store key: no ``file://`` URI, no absolute or parent path."""
    if uri is None:
        return
    if not STORE_KEY.fullmatch(uri) or uri.split("/", 1)[0] != uri.rsplit(".", 1)[1]:
        raise ConstraintError(f"bytes_uri must be a store key such as sig/<sha256>.sig: {uri!r}")


class ByteStore:
    """Kept ``.sig`` or PDF files under a local base directory outside the repository.

    The database records only the key (``sig/<sha256>.sig``); the base directory is given to
    each run (``--keep-sig-dir``, ``--keep-pdf-dir``). A re-check reads a file back by key
    and refuses it unless its sha256 is the one recorded.
    """

    def __init__(self, base: Path, *, repo_root: Path = REPO_ROOT) -> None:
        base = Path(base).resolve()
        root = Path(repo_root).resolve()
        if base == root or root in base.parents:
            raise ValueError(f"{base} is inside the repository; keep the files outside it")
        self.base = base

    @staticmethod
    def key(artifact_type: str, sha256: str) -> str:
        kind = KIND_BY_TYPE[artifact_type]
        key = f"{kind}/{sha256}.{kind}"
        check_bytes_uri(key)
        return key

    def path(self, key: str) -> Path:
        check_bytes_uri(key)
        return self.base / key

    def partial(self, artifact_type: str) -> Path:
        folder = self.base / KIND_BY_TYPE[artifact_type]
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f".{uuid.uuid4().hex}.part"

    def commit(self, partial: Path, artifact_type: str, sha256: str) -> str:
        key = self.key(artifact_type, sha256)
        os.replace(partial, self.path(key))
        return key

    def put(self, artifact_type: str, data: bytes) -> str:
        partial = self.partial(artifact_type)
        partial.write_bytes(data)
        return self.commit(partial, artifact_type, hashlib.sha256(data).hexdigest())

    def get(self, key: str, sha256: str) -> bytes:
        data = self.path(key).read_bytes()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise ValueError(f"{key}: the kept file does not have the recorded sha256")
        return data


class Fetcher:
    def __init__(
        self,
        session,
        *,
        pacer: Pacer,
        timeout: float,
        backoff: Callable[[int], float],
        max_attempts: int = MAX_ATTEMPTS,
        clock=time.monotonic,
    ) -> None:
        self.session = session
        self.pacer = pacer
        self.timeout = timeout
        self.backoff = backoff
        self.max_attempts = max_attempts
        self.clock = clock

    def fetch(
        self,
        uri: str,
        artifact_type: str,
        *,
        keep_bytes: bool = False,
        streebog: bool = False,
        magic: bytes | None = None,
        store: ByteStore | None = None,
    ) -> Fetch:
        attempts: list[Attempt] = []
        for number in range(self.max_attempts):
            self.pacer.wait(extra=self.backoff(number - 1) if number else 0.0)
            started = self.clock()
            try:
                attempt = self._once(uri, artifact_type, keep_bytes, streebog, magic, store)
            finally:
                self.pacer.done()
            attempt.seconds = self.clock() - started
            attempts.append(attempt)
            if attempt.complete or not attempt.retryable:
                break
        return Fetch(attempts)

    def _once(self, uri, artifact_type, keep_bytes, streebog, magic, store) -> Attempt:
        import requests

        attempt = Attempt(uri=uri, artifact_type=artifact_type, attempted_at=utc_now())
        partial = None
        try:
            response = self.session.get(
                uri,
                stream=True,
                timeout=(self.timeout, self.timeout),  # the read timeout is per chunk
                headers={"Accept-Encoding": "identity", "User-Agent": USER_AGENT},
            )
            with response:
                attempt.http_status = response.status_code
                if response.status_code != 200:
                    return attempt
                attempt.content_type = response.headers.get("Content-Type")
                declared = _header_int(response.headers.get("Content-Length"))
                encoded = response.headers.get("Content-Encoding", "identity").lower()
                sha = hashlib.sha256()
                gost = vs.Streebog256() if streebog else None
                body = bytearray() if keep_bytes else None
                head = b""
                if store is not None and not keep_bytes:
                    partial = store.partial(artifact_type)
                out = partial.open("wb") if partial is not None else None
                try:
                    for chunk in response.iter_content(CHUNK_SIZE):
                        if not chunk:
                            continue
                        if magic is not None and len(head) < len(magic):
                            head += chunk[: len(magic) - len(head)]
                            if not magic.startswith(head[: len(magic)]):
                                break  # not the artifact asked for: stop reading
                        sha.update(chunk)
                        attempt.nbytes += len(chunk)
                        if gost is not None:
                            gost.update(chunk)
                        if body is not None:
                            body.extend(chunk)
                        if out is not None:
                            out.write(chunk)
                finally:
                    if out is not None:
                        out.close()
                if magic is not None and not head.startswith(magic):
                    # A 200 whose body is not a PDF (an error page, for example): not the
                    # official artifact, so a failed attempt. Content-Type is not used: the
                    # portal serves real PDFs as application/octet-stream.
                    attempt.error = f"not_a_pdf: content-type {attempt.content_type}"
                    attempt.final = True
                    return attempt
                if encoded == "identity" and declared is not None and declared != attempt.nbytes:
                    attempt.error = f"truncated: received {attempt.nbytes} of {declared} bytes"
                    return attempt
                attempt.complete = True
                attempt.retrieved_at = utc_now()
                attempt.content_length = declared if encoded == "identity" else None
                attempt.sha256 = sha.hexdigest()
                attempt.raw = bytes(body) if body is not None else None
                attempt.streebog256 = gost.digest() if gost is not None else None
                if store is not None:
                    if keep_bytes:
                        attempt.stored_key = store.put(artifact_type, attempt.raw)
                    else:
                        attempt.stored_key = store.commit(partial, artifact_type, attempt.sha256)
                        partial = None
                return attempt
        except requests.Timeout as exc:
            attempt.error = f"timeout after {attempt.nbytes} bytes: {type(exc).__name__}"
        except requests.RequestException as exc:
            attempt.error = f"{type(exc).__name__} after {attempt.nbytes} bytes: {exc}"[:500]
        finally:
            if partial is not None and partial.exists():
                partial.unlink()
        return attempt


# ---------------------------------------------------------------------------
# What to write for one document (pure: no network, no database)
# ---------------------------------------------------------------------------


@dataclass
class ArtifactRow:
    id: str
    document_id: str
    artifact_type: str
    source_uri: str
    retrieved_at: datetime
    content_type: str | None
    content_length: int | None
    source_sha256: str
    source_bytes_len: int
    raw_bytes: bytes | None
    bytes_uri: str | None
    http_status: int = 200


@dataclass
class RetrievalRow:
    requested_uri: str
    artifact_type: str
    document_id: str
    attempted_at: datetime
    http_status: int | None
    error: str | None
    artifact: ArtifactRow | None


@dataclass
class CheckRow:
    content_artifact: ArtifactRow
    signature_artifact: ArtifactRow | None
    signature_served: bool
    content_bound: str
    reason: str | None
    chain_validation: str
    signer_authority: str
    signer_observed: dict | None
    verifier_id: str
    verifier_version: str
    verified_at: datetime


@dataclass
class DocumentRecord:
    document: SampleDocument
    artifacts: list[ArtifactRow] = field(default_factory=list)
    retrievals: list[RetrievalRow] = field(default_factory=list)
    check: CheckRow | None = None
    result: vs.SignatureCheck | None = None


def _artifact(document: SampleDocument, attempt: Attempt) -> ArtifactRow:
    return ArtifactRow(
        id=str(uuid.uuid4()),
        document_id=document.document_id,
        artifact_type=attempt.artifact_type,
        source_uri=attempt.uri,
        retrieved_at=attempt.retrieved_at,
        content_type=attempt.content_type,
        content_length=attempt.content_length,
        source_sha256=attempt.sha256,
        source_bytes_len=attempt.nbytes,
        raw_bytes=None,  # never in the database: a signature's certificate names a person
        bytes_uri=attempt.stored_key,
    )


def _retrievals(document: SampleDocument, fetch: Fetch, artifact: ArtifactRow | None):
    return [
        RetrievalRow(
            requested_uri=a.uri,
            artifact_type=a.artifact_type,
            document_id=document.document_id,
            attempted_at=a.attempted_at,
            http_status=a.http_status,
            error=a.error,
            artifact=artifact if a.complete else None,
        )
        for a in fetch.attempts
    ]


def _check_row(content, signature, result, verified_at) -> CheckRow:
    if result is None:  # the source answered 404
        return CheckRow(
            content_artifact=content,
            signature_artifact=None,
            signature_served=False,
            content_bound=vs.NOT_MEASURED,
            reason=vs.REASON_NOT_SERVED,
            chain_validation=vs.CHAIN_NOT_PERFORMED,
            signer_authority=vs.NOT_MEASURED,
            signer_observed=None,
            verifier_id=vs.VERIFIER_ID,
            verifier_version=vs.VERIFIER_VERSION,
            verified_at=verified_at,
        )
    return CheckRow(
        content_artifact=content,
        signature_artifact=signature,
        signature_served=True,
        content_bound=result.content_bound,
        reason=result.reason,
        chain_validation=result.chain_validation,
        signer_authority=result.signer_authority,
        signer_observed=result.signer_observed,
        verifier_id=result.verifier_id,
        verifier_version=result.verifier_version,
        verified_at=verified_at,
    )


def build_record(
    document: SampleDocument,
    sig: Fetch,
    pdf: Fetch,
    result: vs.SignatureCheck | None,
    verified_at: datetime,
) -> DocumentRecord:
    """The rows one document produces, following migrations 013 and 014 (SCOPE.md 1.4)."""
    record = DocumentRecord(document=document, result=result)
    artifacts: dict[int, ArtifactRow] = {}
    for fetch in (sig, pdf):
        if fetch.outcome == "ok":
            artifacts[id(fetch)] = _artifact(document, fetch.last)
            record.artifacts.append(artifacts[id(fetch)])
        record.retrievals += _retrievals(document, fetch, artifacts.get(id(fetch)))
    content = artifacts.get(id(pdf))
    if content is None or sig.outcome == "failed":
        return record  # nothing to check against, or the signature question is unmeasured
    if sig.outcome == "ok" and result is None:
        raise ValueError("a served signature needs a verifier result")
    record.check = _check_row(content, artifacts.get(id(sig)), result, verified_at)
    return record


class ConstraintError(ValueError):
    """A record that migrations 013 and 014, or the personal-data rules, would reject."""


def validate_check(c: CheckRow, need) -> None:
    need(c.content_artifact.artifact_type == PDF, "content must be the PDF")
    need(c.content_bound in {vs.CONTENT_BOUND, vs.NOT_BOUND, vs.NOT_MEASURED}, "content_bound")
    need((c.content_bound == vs.CONTENT_BOUND) == (c.reason is None), "reason")
    need(c.chain_validation == vs.CHAIN_NOT_PERFORMED, "chain_validation")
    need(c.signer_authority in {vs.OBSERVED, vs.NOT_MEASURED}, "signer_authority")
    need((c.signer_authority == vs.OBSERVED) == (c.signer_observed is not None), "observed")
    need(not vs.allowlist_violations(c.signer_observed), "signer_observed outside the allowlist")
    need(not c.signature_served or c.signature_artifact is not None, "served needs an artifact")
    need(c.signature_artifact is not c.content_artifact, "distinct artifacts")
    if not c.signature_served:
        need(c.signature_artifact is None, "not served has no artifact")
        need(c.content_bound == vs.NOT_MEASURED, "not served is not measured")
        need(c.signer_authority == vs.NOT_MEASURED, "not served has no signer")


def validate_record(record: DocumentRecord) -> None:
    """The 013 and 014 constraints and the personal-data rules, checked before any write."""

    def need(condition: bool, message: str) -> None:
        if not condition:
            raise ConstraintError(f"{record.document.eo_number}: {message}")

    for a in record.artifacts:
        need(a.http_status == 200, "an artifact needs HTTP 200")
        need(a.artifact_type in {PDF, SIG}, "unknown artifact type")
        need(len(a.source_sha256) == 64 and a.source_sha256 == a.source_sha256.lower(), "sha256")
        need(a.source_bytes_len >= 0, "length")
        need(a.content_length is None or a.content_length == a.source_bytes_len, "length differs")
        need(a.raw_bytes is None, "no bytes are kept in the database")
        check_bytes_uri(a.bytes_uri)
        need(a.retrieved_at is not None and a.retrieved_at.tzinfo is not None, "retrieved_at")
    for r in record.retrievals:
        need(r.http_status is not None or r.error is not None, "a retrieval needs an outcome")
        need(
            r.artifact is None or (r.http_status == 200 and r.error is None),
            "an artifact only on a clean 200",
        )
    c = record.check
    if c is None:
        return
    need(c.content_artifact in record.artifacts, "the content artifact must be captured")
    validate_check(c, need)
    if not c.signature_served:
        sig_attempts = [r for r in record.retrievals if r.artifact_type == SIG]
        need(bool(sig_attempts) and sig_attempts[-1].http_status == 404, "not served needs 404")


def validate_recheck(candidate, retrievals: list[RetrievalRow], check: CheckRow | None) -> None:
    """What a re-check writes: retrievals of the recorded PDF, and a served-signature check."""

    def need(condition: bool, message: str) -> None:
        if not condition:
            raise ConstraintError(f"{candidate.document_id}: {message}")

    for r in retrievals:
        need(r.http_status is not None or r.error is not None, "a retrieval needs an outcome")
        need(
            r.artifact is None or (r.http_status == 200 and r.error is None),
            "an artifact only on a clean 200",
        )
    if check is not None:
        need(check.signature_served, "a re-check is of a served signature")
        validate_check(check, need)


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


@dataclass
class RecheckCandidate:
    """A document checked by another verifier version, whose artifacts are recorded."""

    document_id: str
    content_artifact_id: str
    content_uri: str
    content_sha256: str
    content_key: str | None
    signature_artifact_id: str
    signature_sha256: str
    signature_key: str | None


@dataclass
class RefetchCandidate:
    """A document whose latest check by this verifier version is ``not_bound`` with one of
    the reasons asked for, with the artifacts that check was made on."""

    document_id: str
    content_bound: str
    reason: str
    verified_at: datetime
    content_artifact_id: str
    content_uri: str
    content_sha256: str
    content_bytes_len: int
    signature_artifact_id: str
    signature_uri: str
    signature_sha256: str
    signature_bytes_len: int


@dataclass
class WriteResult:
    """What a write changed, as the database answered: per artifact type ``new`` (a row was
    inserted) or ``reused`` (a row of the same URI, type and sha256 was there); the check
    ``new``, ``existing`` (this pair and verifier version were checked before) or None."""

    artifacts: dict[str, str] = field(default_factory=dict)
    check: str | None = None


class Store(Protocol):
    def schema_present(self) -> bool: ...

    def strata(self) -> list[Stratum]: ...

    def excluded(self) -> int: ...

    def sample(self, alloc: dict[tuple[str, int], int], seed: str) -> list[SampleDocument]: ...

    def checked(self, document_ids: list[str], verifier_id: str, version: str) -> set[str]: ...

    def write(self, record: DocumentRecord) -> WriteResult: ...

    def outcomes(self, document_ids: list[str], verifier_id: str, version: str) -> dict: ...

    def recheck_candidates(
        self, document_ids: list[str], verifier_id: str, version: str
    ) -> list[RecheckCandidate]: ...

    def write_recheck(
        self,
        candidate: RecheckCandidate,
        retrievals: list[RetrievalRow],
        check: CheckRow | None,
    ) -> None: ...

    def refetch_candidates(
        self, document_ids: list[str], verifier_id: str, version: str, reasons: tuple[str, ...]
    ) -> list[RefetchCandidate]: ...


FRAME_WHERE = "d.eo_number ~ '^[0-9]{16}$' AND d.publish_date IS NOT NULL"
PROVENANCE_COLUMNS = (("signature_checks", "reason"),)  # migration 014

SAMPLE_SQL = f"""
WITH alloc AS (
  SELECT * FROM unnest(CAST(:blocks AS text[]), CAST(:years AS int[]), CAST(:ns AS int[]))
    AS a(block, year, n)
), frame AS (
  SELECT d.id::text AS id, d.eo_number, left(d.eo_number, 4) AS block,
         extract(year FROM d.publish_date)::int AS year, d.pdf_file_size,
         row_number() OVER (
           PARTITION BY left(d.eo_number, 4), extract(year FROM d.publish_date)
           ORDER BY md5(:seed || ':' || d.eo_number), d.eo_number
         ) AS rank
  FROM documents d
  WHERE {FRAME_WHERE}
)
SELECT f.id, f.eo_number, f.block, f.year, f.rank, f.pdf_file_size
FROM frame f JOIN alloc a USING (block, year)
WHERE f.rank <= a.n
"""

INSERT_CHECK_SQL = (
    "INSERT INTO signature_checks (content_artifact_id, signature_artifact_id, "
    "signature_served, content_bound, reason, chain_validation, signer_authority, "
    "signer_observed, verifier_id, verifier_version, verified_at) VALUES ("
    "CAST(:ca AS uuid), CAST(:sa AS uuid), :served, :cb, :reason, :chain, :auth, "
    "CAST(:obs AS jsonb), :vid, :ver, :at) "
    "ON CONFLICT ON CONSTRAINT uq_signature_checks_per_verifier DO NOTHING"
)

# The latest check by this verifier version per document; selected when it is not_bound with
# one of the reasons, unless a complete PDF and a complete .sig retrieval both came after the
# document's first such check (the document was fetched once more already).
REFETCH_SQL = """
WITH checks AS (
  SELECT p.document_id, c.content_bound, c.reason, c.verified_at,
         p.id AS pid, p.source_uri AS puri, p.source_sha256 AS psha, p.source_bytes_len AS plen,
         s.id AS sid, s.source_uri AS suri, s.source_sha256 AS ssha, s.source_bytes_len AS slen
  FROM signature_checks c
  JOIN source_artifacts p ON p.id = c.content_artifact_id
  LEFT JOIN source_artifacts s ON s.id = c.signature_artifact_id
  WHERE p.document_id = ANY(CAST(:ids AS uuid[]))
    AND c.verifier_id = :vid AND c.verifier_version = :ver
), latest AS (
  SELECT DISTINCT ON (document_id) * FROM checks ORDER BY document_id, verified_at DESC
), since AS (
  SELECT document_id, min(verified_at) AS since FROM checks
  WHERE content_bound = 'not_bound' AND reason = ANY(CAST(:reasons AS text[]))
  GROUP BY document_id
), last_try AS (
  -- per document and type, the latest retrieval after ``since``; on a tie the incomplete one
  SELECT DISTINCT ON (r.document_id, r.artifact_type)
         r.document_id, r.artifact_type, r.artifact_id IS NOT NULL AS complete
  FROM source_retrievals r JOIN since f USING (document_id)
  WHERE r.attempted_at > f.since
    AND r.artifact_type IN ('pdf_as_published', 'detached_signature')
  ORDER BY r.document_id, r.artifact_type, r.attempted_at DESC, (r.artifact_id IS NULL) DESC
), settled AS (
  -- fetched once more: the latest PDF and the latest .sig retrieval are both complete
  SELECT document_id FROM last_try GROUP BY document_id
  HAVING count(*) FILTER (WHERE complete) = 2
)
SELECT l.document_id::text, l.content_bound, l.reason, l.verified_at,
       l.pid::text, l.puri, l.psha, l.plen, l.sid::text, l.suri, l.ssha, l.slen
FROM latest l JOIN since f USING (document_id)
WHERE l.content_bound = 'not_bound' AND l.reason = ANY(CAST(:reasons AS text[]))
  AND l.sid IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM settled s WHERE s.document_id = l.document_id)
ORDER BY l.document_id
"""

INSERT_RETRIEVAL_SQL = (
    "INSERT INTO source_retrievals (requested_uri, artifact_type, document_id, "
    "attempted_at, http_status, error, artifact_id) VALUES (:u, :t, "
    "CAST(:d AS uuid), :at, :st, :err, CAST(:aid AS uuid))"
)


class PostgresStore:
    """The provenance tables through one SQLAlchemy connection; each write is a transaction."""

    def __init__(self, connection, *, commit: bool = True) -> None:
        self.conn = connection
        self.commit = commit

    def _sql(self, statement: str, **params):
        from sqlalchemy import text

        return self.conn.execute(text(statement), params)

    def database(self) -> str:
        return self._sql("SELECT current_database()").scalar()

    def schema_present(self) -> bool:
        tables = all(
            self._sql("SELECT to_regclass(:t)", t=f"public.{t}").scalar() is not None
            for t in PROVENANCE_TABLES
        )
        return tables and all(
            self._sql(
                "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' "
                "AND table_name = :t AND column_name = :c",
                t=t,
                c=c,
            ).scalar()
            is not None
            for t, c in PROVENANCE_COLUMNS
        )

    def strata(self) -> list[Stratum]:
        rows = self._sql(
            f"SELECT left(d.eo_number, 4), extract(year FROM d.publish_date)::int, count(*) "
            f"FROM documents d WHERE {FRAME_WHERE} GROUP BY 1, 2"
        )
        return [Stratum(block, int(year), int(n)) for block, year, n in rows]

    def excluded(self) -> int:
        return int(
            self._sql(f"SELECT count(*) FROM documents d WHERE NOT ({FRAME_WHERE})").scalar()
        )

    def sample(self, alloc: dict[tuple[str, int], int], seed: str) -> list[SampleDocument]:
        keys = [k for k, n in alloc.items() if n > 0]
        rows = self._sql(
            SAMPLE_SQL,
            blocks=[k[0] for k in keys],
            years=[k[1] for k in keys],
            ns=[alloc[k] for k in keys],
            seed=seed,
        )
        return [
            SampleDocument(str(i), eo, block, int(year), int(rank), size)
            for i, eo, block, year, rank, size in rows
        ]

    def checked(self, document_ids: list[str], verifier_id: str, version: str) -> set[str]:
        if not document_ids:
            return set()
        rows = self._sql(
            "SELECT DISTINCT sa.document_id::text FROM signature_checks sc "
            "JOIN source_artifacts sa ON sa.id = sc.content_artifact_id "
            "WHERE sc.verifier_id = :vid AND sc.verifier_version = :ver "
            "AND sa.document_id = ANY(CAST(:ids AS uuid[]))",
            vid=verifier_id,
            ver=version,
            ids=document_ids,
        )
        return {r[0] for r in rows}

    def _artifact_id(self, a: ArtifactRow) -> tuple[str, bool]:
        """Insert the artifact, or reuse the row of identical bytes at the same URI; the id
        and whether a row was inserted.

        New bytes for a document that already has a current artifact of this type mark the
        old row superseded_by the new one first (the foreign key is deferred, the partial
        unique index is not), then insert the new row.
        """
        existing = self._sql(
            "SELECT id::text FROM source_artifacts WHERE source_uri = :u AND artifact_type = :t "
            "AND source_sha256 = :h",
            u=a.source_uri,
            t=a.artifact_type,
            h=a.source_sha256,
        ).scalar()
        if existing:
            if a.bytes_uri is not None:  # kept now, perhaps not at the first retrieval
                self._sql(
                    "UPDATE source_artifacts SET bytes_uri = :k "
                    "WHERE id = CAST(:i AS uuid) AND bytes_uri IS NULL",
                    k=a.bytes_uri,
                    i=existing,
                )
            return existing, False
        # Deferred by the schema already; stated here so a caller's SET CONSTRAINTS cannot
        # turn the UPDATE before the INSERT into a violation.
        self._sql("SET CONSTRAINTS source_artifacts_superseded_by_fkey DEFERRED")
        self._sql(
            "UPDATE source_artifacts SET superseded_by = CAST(:new AS uuid) "
            "WHERE document_id = CAST(:d AS uuid) AND artifact_type = :t AND superseded_by IS NULL",
            new=a.id,
            d=a.document_id,
            t=a.artifact_type,
        )
        self._sql(
            "INSERT INTO source_artifacts (id, document_id, artifact_type, source_uri, "
            "retrieved_at, http_status, content_type, content_length, source_sha256, "
            "source_bytes_len, raw_bytes, bytes_uri) VALUES (CAST(:id AS uuid), "
            "CAST(:d AS uuid), :t, :u, :at, :st, :ct, :cl, :h, :n, NULL, :buri)",
            id=a.id,
            d=a.document_id,
            t=a.artifact_type,
            u=a.source_uri,
            at=a.retrieved_at,
            st=a.http_status,
            ct=a.content_type,
            cl=a.content_length,
            h=a.source_sha256,
            n=a.source_bytes_len,
            buri=a.bytes_uri,
        )
        return a.id, True

    def _insert_retrieval(self, r: RetrievalRow, artifact_id: str | None) -> None:
        self._sql(
            INSERT_RETRIEVAL_SQL,
            u=r.requested_uri,
            t=r.artifact_type,
            d=r.document_id,
            at=r.attempted_at,
            st=r.http_status,
            err=r.error,
            aid=artifact_id,
        )

    def _insert_check(self, c: CheckRow, content_id: str, signature_id: str | None) -> bool:
        """Insert the check; False when this pair and verifier version are already checked."""
        inserted = self._sql(
            INSERT_CHECK_SQL,
            ca=content_id,
            sa=signature_id,
            served=c.signature_served,
            cb=c.content_bound,
            reason=c.reason,
            chain=c.chain_validation,
            auth=c.signer_authority,
            obs=(
                json.dumps(c.signer_observed, ensure_ascii=False)
                if c.signer_observed is not None
                else None
            ),
            vid=c.verifier_id,
            ver=c.verifier_version,
            at=c.verified_at,
        )
        return inserted.rowcount == 1

    def _transaction(self, body: Callable[[], None]) -> None:
        try:
            body()
        except Exception:
            if self.commit:
                self.conn.rollback()
            raise
        if self.commit:
            self.conn.commit()

    def write(self, record: DocumentRecord) -> WriteResult:
        validate_record(record)
        result = WriteResult()

        def body() -> None:
            ids = {}
            for a in record.artifacts:
                ids[id(a)], inserted = self._artifact_id(a)
                result.artifacts[a.artifact_type] = "new" if inserted else "reused"
            for r in record.retrievals:
                self._insert_retrieval(r, ids[id(r.artifact)] if r.artifact is not None else None)
            c = record.check
            if c is not None:
                sig_id = ids[id(c.signature_artifact)] if c.signature_artifact else None
                inserted = self._insert_check(c, ids[id(c.content_artifact)], sig_id)
                result.check = "new" if inserted else "existing"

        self._transaction(body)
        return result

    def outcomes(self, document_ids: list[str], verifier_id: str, version: str) -> dict:
        """Per document: (class, reason label); class is a check status, failed or pending."""
        if not document_ids:
            return {}
        rows = self._sql(
            "SELECT i.id::text, sc.signature_served, sc.content_bound, sc.reason, sc.digest, "
            "EXISTS (SELECT 1 FROM source_retrievals r WHERE r.document_id = i.id) "
            "FROM unnest(CAST(:ids AS uuid[])) AS i(id) "
            "LEFT JOIN LATERAL (SELECT c.signature_served, c.content_bound, c.reason, "
            "  c.signer_observed->>'digest_algorithm' AS digest "
            "  FROM signature_checks c JOIN source_artifacts sa ON sa.id = c.content_artifact_id "
            "  WHERE sa.document_id = i.id AND c.verifier_id = :vid AND c.verifier_version = :ver "
            "  ORDER BY c.verified_at DESC LIMIT 1) sc ON true",
            ids=document_ids,
            vid=verifier_id,
            ver=version,
        )
        return {
            i: (classify(served, bound, tried), reason_label(reason, digest))
            for i, served, bound, reason, digest, tried in rows
        }

    def recheck_candidates(
        self, document_ids: list[str], verifier_id: str, version: str
    ) -> list[RecheckCandidate]:
        if not document_ids:
            return []
        rows = self._sql(
            "SELECT DISTINCT ON (p.document_id) p.document_id::text, p.id::text, p.source_uri, "
            "p.source_sha256, p.bytes_uri, s.id::text, s.source_sha256, s.bytes_uri "
            "FROM signature_checks c "
            "JOIN source_artifacts p ON p.id = c.content_artifact_id "
            "JOIN source_artifacts s ON s.id = c.signature_artifact_id "
            "WHERE p.document_id = ANY(CAST(:ids AS uuid[])) "
            "AND p.superseded_by IS NULL AND s.superseded_by IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM signature_checks n "
            "  JOIN source_artifacts np ON np.id = n.content_artifact_id "
            "  WHERE np.document_id = p.document_id AND n.verifier_id = :vid "
            "  AND n.verifier_version = :ver) "
            "ORDER BY p.document_id, c.verified_at DESC",
            ids=document_ids,
            vid=verifier_id,
            ver=version,
        )
        return [RecheckCandidate(*row) for row in rows]

    def write_recheck(
        self, candidate: RecheckCandidate, retrievals: list[RetrievalRow], check: CheckRow | None
    ) -> None:
        validate_recheck(candidate, retrievals, check)

        def body() -> None:
            for r in retrievals:
                aid = candidate.content_artifact_id if r.artifact is not None else None
                self._insert_retrieval(r, aid)
            if check is not None:
                self._insert_check(
                    check, candidate.content_artifact_id, candidate.signature_artifact_id
                )

        self._transaction(body)

    def refetch_candidates(
        self, document_ids: list[str], verifier_id: str, version: str, reasons: tuple[str, ...]
    ) -> list[RefetchCandidate]:
        if not document_ids:
            return []
        rows = self._sql(
            REFETCH_SQL, ids=document_ids, vid=verifier_id, ver=version, reasons=list(reasons)
        )
        return [RefetchCandidate(*row) for row in rows]


def classify(served: bool | None, bound: str | None, tried: bool) -> str:
    if served is True:
        return bound
    if served is False:
        return "not_served"
    return "failed" if tried else "pending"


def reason_label(reason: str | None, digest_oid: str | None) -> str | None:
    """The reason as a report line; an unsupported digest names its algorithm."""
    if reason == vs.REASON_DIGEST_ALGORITHM and digest_oid:
        name = vs.DIGEST_ALGORITHM_NAMES.get(digest_oid, "unknown algorithm")
        return f"{reason}: {name} ({digest_oid})"
    return reason


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------


@dataclass
class Settings:
    base_url: str = DEFAULT_BASE_URL
    request_delay: float = 2.0
    timeout: float = 30.0
    sig_store: ByteStore | None = None
    pdf_store: ByteStore | None = None


def document_uris(base_url: str, eo_number: str) -> tuple[str, str]:
    base = base_url.rstrip("/")
    return (f"{base}/file/sig?eoNumber={eo_number}", f"{base}/file/pdf?eoNumber={eo_number}")


def capture_document(
    document: SampleDocument,
    fetcher: Fetcher,
    settings: Settings,
    clock=time.monotonic,
    *,
    uris: tuple[str, str] | None = None,
) -> tuple[DocumentRecord, dict[str, Any]]:
    """Fetch, hash and check one document; returns the rows and a log line.

    ``uris`` is the (``.sig``, PDF) pair to request; by default the one built from
    ``settings.base_url``. The log line holds statuses, sizes, timings and the reason, never
    signer fields."""
    started = clock()
    sig_uri, pdf_uri = uris or document_uris(settings.base_url, document.eo_number)
    sig = fetcher.fetch(sig_uri, SIG, keep_bytes=True, store=settings.sig_store)
    parsed = vs.parse_signature(sig.last.raw) if sig.outcome == "ok" else None
    needs_streebog = parsed is not None and parsed.content_digest_name == vs.Streebog256.name
    pdf = fetcher.fetch(
        pdf_uri, PDF, streebog=needs_streebog, magic=PDF_MAGIC, store=settings.pdf_store
    )
    result = None
    if parsed is not None and pdf.outcome == "ok":
        result = vs.check_parsed(parsed, pdf.last.streebog256 if needs_streebog else None)
    record = build_record(document, sig, pdf, result, utc_now())
    check = record.check
    log = {
        "eo_number": document.eo_number,
        "block": document.block,
        "year": document.year,
        "sig": sig.outcome,
        "sig_status": [a.http_status for a in sig.attempts],
        "pdf": pdf.outcome,
        "pdf_status": [a.http_status for a in pdf.attempts],
        "errors": [a.error for a in sig.attempts + pdf.attempts if a.error],
        "pdf_bytes": pdf.last.nbytes if pdf.outcome == "ok" else None,
        "sig_bytes": sig.last.nbytes if sig.outcome == "ok" else None,
        "source_encoding": result.source_encoding if result else None,
        "content_bound": check.content_bound if check else None,
        "signature_served": check.signature_served if check else None,
        "reason": check.reason if check else None,
        "digest_algorithm": result.digest_algorithm if result else None,
        "sig_seconds": round(sum(a.seconds for a in sig.attempts), 3),
        "pdf_seconds": round(sum(a.seconds for a in pdf.attempts), 3),
        "verifier": vs.VERIFIER,
    }
    log["seconds"] = round(clock() - started, 3)
    return record, log


def plan(store: Store, sample_size: int, minimum: int, seed: str):
    strata = store.strata()
    alloc = allocate(strata, sample_size, minimum)
    documents = capture_order(store.sample(alloc, seed))
    return strata, alloc, documents


def run(
    store: Store,
    fetcher: Fetcher,
    settings: Settings,
    documents: list[SampleDocument],
    *,
    limit: int | None,
    log_line: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    done = store.checked([d.document_id for d in documents], vs.VERIFIER_ID, vs.VERIFIER_VERSION)
    todo = [d for d in documents if d.document_id not in done]
    if limit is not None:
        todo = todo[:limit]
    summary = {"sampled": len(documents), "already_checked": len(done), "attempted": 0}
    for document in todo:
        record, log = capture_document(document, fetcher, settings)
        store.write(record)
        summary["attempted"] += 1
        log_line(log)
    return summary


def _hash_file(path: Path, streebog: bool) -> tuple[str, bytes | None]:
    sha = hashlib.sha256()
    gost = vs.Streebog256() if streebog else None
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            sha.update(chunk)
            if gost is not None:
                gost.update(chunk)
    return sha.hexdigest(), gost.digest() if gost is not None else None


def recheck(
    store: Store,
    fetcher: Fetcher,
    settings: Settings,
    documents: list[SampleDocument],
    *,
    limit: int | None,
    log_line: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Check again, with this verifier version, documents checked by another one.

    The ``.sig`` is read from the signature store by its key (``bytes_uri``) and must have its
    recorded sha256; the signature is not fetched again. The PDF is read from the PDF store
    when it was kept, otherwise fetched again: a retrieval row is logged, and the check is
    made only if the bytes still have the recorded sha256. Otherwise the attempt is logged as
    ``content_changed`` and nothing else is written: a normal run records the new artifact.
    """
    if settings.sig_store is None:
        raise ValueError("--recheck needs --keep-sig-dir")
    by_id = {d.document_id: d for d in documents}
    candidates = store.recheck_candidates(list(by_id), vs.VERIFIER_ID, vs.VERIFIER_VERSION)
    if limit is not None:
        candidates = candidates[:limit]
    summary = {"candidates": len(candidates), "rechecked": 0, "skipped": 0}
    for c in candidates:
        document = by_id[c.document_id]
        line: dict[str, Any] = {"eo_number": document.eo_number, "verifier": vs.VERIFIER}
        content = ArtifactRow(
            c.content_artifact_id, c.document_id, PDF, c.content_uri, utc_now(), None, None,
            c.content_sha256, 0, None, c.content_key,
        )  # fmt: skip
        signature = ArtifactRow(
            c.signature_artifact_id, c.document_id, SIG, "", utc_now(), None, None,
            c.signature_sha256, 0, None, c.signature_key,
        )  # fmt: skip
        retrievals: list[RetrievalRow] = []
        skipped = None
        sig_bytes = None
        if c.signature_key is None:
            skipped = "signature not kept (captured without --keep-sig-dir)"
        else:
            try:
                sig_bytes = settings.sig_store.get(c.signature_key, c.signature_sha256)
            except (OSError, ValueError) as exc:
                skipped = f"kept signature unreadable: {exc}"
        parsed = vs.parse_signature(sig_bytes) if sig_bytes is not None else None
        needs = parsed is not None and parsed.content_digest_name == vs.Streebog256.name
        digest = None
        if needs and settings.pdf_store is not None and c.content_key is not None:
            sha, digest = _hash_file(settings.pdf_store.path(c.content_key), True)
            if sha != c.content_sha256:
                skipped = "kept PDF does not have the recorded sha256"
        elif needs:
            pdf = fetcher.fetch(c.content_uri, PDF, streebog=True, magic=PDF_MAGIC)
            last = pdf.last
            if last.complete and last.sha256 != c.content_sha256:
                last.complete = False
                last.error = f"content_changed: sha256 {last.sha256} is not the recorded one"
            retrievals = _retrievals(document, pdf, content)
            if last.complete:
                digest = last.streebog256
            else:
                skipped = last.error or f"PDF not retrieved (HTTP {last.http_status})"
        if skipped is not None:
            if retrievals:  # every attempt is logged, even when no check follows
                store.write_recheck(c, retrievals, None)
            summary["skipped"] += 1
            log_line(line | {"skipped": skipped})
            continue
        result = vs.check_parsed(parsed, digest)
        store.write_recheck(c, retrievals, _check_row(content, signature, result, utc_now()))
        summary["rechecked"] += 1
        log_line(line | {"content_bound": result.content_bound, "reason": result.reason})
    return summary


REFETCH_REASONS = (vs.REASON_DIGEST_MISMATCH,)


def refetch_candidates(store: Store, documents: list[SampleDocument]) -> list[RefetchCandidate]:
    """The candidates of ``--refetch-not-bound`` among the sampled documents, in plan order."""
    order = {d.document_id: i for i, d in enumerate(documents)}
    found = store.refetch_candidates(
        list(order), vs.VERIFIER_ID, vs.VERIFIER_VERSION, REFETCH_REASONS
    )
    return sorted(found, key=lambda c: order[c.document_id])


def _same(before: str, artifact: ArtifactRow | None) -> str | None:
    if artifact is None:
        return None  # not retrieved completely (or not served): the outcome says which
    return "same" if artifact.source_sha256 == before else "changed"


def refetch_line(
    candidate: RefetchCandidate,
    record: DocumentRecord,
    log: dict[str, Any],
    written: WriteResult,
) -> dict[str, Any]:
    """One document of ``--refetch-not-bound``: the hashes against the check that selected
    it, the new verdict and what was written. PDF hashes only; never a signer field."""
    pdf = next((a for a in record.artifacts if a.artifact_type == PDF), None)
    sig = next((a for a in record.artifacts if a.artifact_type == SIG), None)
    check = record.check
    return log | {
        "mode": "refetch_not_bound",
        "previous": {
            "content_bound": candidate.content_bound,
            "reason": candidate.reason,
            "verified_at": candidate.verified_at.isoformat(),
        },
        "pdf_hash": _same(candidate.content_sha256, pdf),
        "sig_hash": _same(candidate.signature_sha256, sig),
        "pdf_sha256_before": candidate.content_sha256,
        "pdf_sha256_after": pdf.source_sha256 if pdf else None,
        "pdf_bytes_before": candidate.content_bytes_len,
        "sig_bytes_before": candidate.signature_bytes_len,
        "pdf_row": written.artifacts.get(PDF),
        "sig_row": written.artifacts.get(SIG),
        "check": written.check,
        "content_bound": check.content_bound if check else None,
        "reason": check.reason if check else None,
        "capture": f"{CAPTURE_ID}@{CAPTURE_VERSION}",
    }


def refetch(
    store: Store,
    fetcher: Fetcher,
    settings: Settings,
    documents: list[SampleDocument],
    *,
    limit: int | None,
    log_line: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Fetch the ``.sig`` and the PDF once more for documents whose latest check is
    ``not_bound`` with ``message_digest_mismatch``, and record it as a new attempt.

    The URIs are the ones recorded on the artifacts of that check. The rows follow
    ``build_record`` and ``PostgresStore.write``, as in a capture: every attempt is a
    retrieval; bytes identical to a recorded artifact reuse its row; new bytes are a new
    row, and the current row of that document and type is kept, marked ``superseded_by`` the
    new one (migration 013, ADR 0001); the check is inserted only for a pair this verifier
    version has not checked, so an unchanged pair keeps its one check, never rewritten.
    """
    candidates = refetch_candidates(store, documents)
    by_id = {d.document_id: d for d in documents}
    todo = candidates if limit is None else candidates[:limit]
    summary: dict[str, Any] = {
        "candidates": len(candidates),
        "attempted": 0,
        "pdf_hash": {},
        "sig_hash": {},
        "content_bound": {},
        "check": {},
    }

    def count(key: str, value: str | None) -> None:
        label = value if value is not None else "none"
        summary[key][label] = summary[key].get(label, 0) + 1

    for c in todo:
        record, log = capture_document(
            by_id[c.document_id], fetcher, settings, uris=(c.signature_uri, c.content_uri)
        )
        written = store.write(record)
        line = refetch_line(c, record, log, written)
        summary["attempted"] += 1
        for key in ("pdf_hash", "sig_hash", "content_bound", "check"):
            count(key, line[key])
        log_line(line)
    return summary


def report(store: Store, strata: list[Stratum], documents: list[SampleDocument]) -> dict[str, Any]:
    """Raw counts per stratum, Wilson intervals, stratified shares, and reasons by line.

    Every share (served, ``content_bound``, not served, ``not_measured``) is taken over the
    measured documents, those whose ``.sig`` was served or answered 404.
    """
    outcomes = store.outcomes(
        [d.document_id for d in documents], vs.VERIFIER_ID, vs.VERIFIER_VERSION
    )
    population = {s.key: s.population for s in strata}
    classes = ("content_bound", "not_bound", "not_measured", "not_served", "failed", "pending")
    cells: dict[tuple[str, int], dict[str, Any]] = {}
    for d in documents:
        cell = cells.setdefault(
            (d.block, d.year),
            dict.fromkeys(classes, 0) | {"not_measured_by_reason": {}, "not_bound_by_reason": {}},
        )
        kind, reason = outcomes.get(d.document_id, ("pending", None))
        cell[kind] += 1
        if kind in ("not_measured", "not_bound"):
            by_reason = cell[f"{kind}_by_reason"]
            by_reason[reason or "not_recorded"] = by_reason.get(reason or "not_recorded", 0) + 1
    rows = []
    for key in sorted(cells, key=lambda k: (k[0] == FEDERAL_BLOCK, k[1], k[0])):
        c = cells[key]
        served = c["content_bound"] + c["not_bound"] + c["not_measured"]
        measured = served + c["not_served"]
        rows.append(
            {
                "block": key[0],
                "year": key[1],
                "population": population.get(key, 0),
                **c,
                "served_share": served / measured if measured else None,
                "served_wilson_95": wilson_interval(served, measured),
                "content_bound_of_measured": c["content_bound"] / measured if measured else None,
                "content_bound_wilson_95": wilson_interval(c["content_bound"], measured),
                "not_served_share": c["not_served"] / measured if measured else None,
                "not_served_wilson_95": wilson_interval(c["not_served"], measured),
                "not_measured_share": c["not_measured"] / measured if measured else None,
                "not_measured_wilson_95": wilson_interval(c["not_measured"], measured),
            }
        )

    def served(r) -> int:
        return r["content_bound"] + r["not_bound"] + r["not_measured"]

    def overall(select, subset=None) -> dict[str, Any]:
        chosen = rows if subset is None else [r for r in rows if subset(r)]
        cells = ((r["population"], served(r) + r["not_served"], select(r)) for r in chosen)
        return asdict(stratified_estimate(cells))

    def by(group) -> dict[str, Any]:
        keys = sorted({group(r) for r in rows}, key=str)
        return {
            str(k): {
                "served": overall(served, lambda r, k=k: group(r) == k),
                "content_bound": overall(
                    lambda r: r["content_bound"], lambda r, k=k: group(r) == k
                ),
                "not_served": overall(lambda r: r["not_served"], lambda r, k=k: group(r) == k),
                "not_measured": overall(lambda r: r["not_measured"], lambda r, k=k: group(r) == k),
            }
            for k in keys
        }

    def total_reasons(kind: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in rows:
            for reason, n in r[f"{kind}_by_reason"].items():
                out[reason] = out.get(reason, 0) + n
        return dict(sorted(out.items(), key=lambda item: (-item[1], item[0])))

    return {
        "verifier": vs.VERIFIER,
        "capture": f"{CAPTURE_ID}@{CAPTURE_VERSION}",
        "measured_at": utc_now().isoformat(timespec="seconds"),
        "strata": rows,
        "overall_served": overall(served),
        "overall_content_bound": overall(lambda r: r["content_bound"]),
        "overall_not_served": overall(lambda r: r["not_served"]),
        "overall_not_measured": overall(lambda r: r["not_measured"]),
        "by_class": by(lambda r: "federal" if r["block"] == FEDERAL_BLOCK else "regional"),
        "by_year": by(lambda r: r["year"]),
        "totals": {k: sum(r[k] for r in rows) for k in classes},
        "not_measured_by_reason": total_reasons("not_measured"),
        "not_bound_by_reason": total_reasons("not_bound"),
    }


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def build_parser(defaults: dict[str, Any]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Capture a stratified sample of PDFs and detached signatures (issue #104).",
    )
    parser.add_argument(
        "--database",
        required=True,
        help="target database name (never taken from DB_NAME); needs migrations 013 and 014",
    )
    parser.add_argument(
        "--yes", action="store_true", help=f"allow the working {WORKING_DATABASE!r}"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print the plan; no request, no write")
    mode.add_argument("--report", action="store_true", help="print per-stratum results as JSON")
    mode.add_argument(
        "--recheck",
        action="store_true",
        help="check again with this verifier version, reading kept signatures by key",
    )
    parser.add_argument(
        "--refetch-not-bound",
        action="store_true",
        help="fetch the .sig and the PDF once more where the latest check is not_bound "
        "(message_digest_mismatch); with --dry-run, list those documents only",
    )
    parser.add_argument("--limit", type=int, default=None, help="at most this many documents now")
    parser.add_argument("--sample-size", type=int, default=10_000)
    parser.add_argument("--min-per-stratum", type=int, default=3)
    parser.add_argument("--seed", default="law7-104", help="sampling seed (recorded in the report)")
    parser.add_argument(
        "--request-delay",
        type=float,
        default=defaults["request_delay"],
        help="seconds between requests; at least IMPORT_REQUEST_DELAY (%(default)s)",
    )
    parser.add_argument("--timeout", type=float, default=defaults["timeout"], help="per read")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument(
        "--keep-sig-dir",
        type=Path,
        default=None,
        help="keep the .sig files here, outside the repository (the database gets the key)",
    )
    parser.add_argument(
        "--keep-pdf-dir",
        type=Path,
        default=None,
        help="keep the PDFs here, outside the repository (the database gets the key)",
    )
    parser.add_argument("--results-jsonl", type=Path, default=None, help="append one line per doc")
    return parser


def _connect(database: str, config):
    from sqlalchemy import create_engine
    from sqlalchemy.engine import URL

    url = URL.create(
        "postgresql",
        username=config.DB_USER,
        password=config.DB_PASSWORD or None,
        host=config.DB_HOST,
        port=config.DB_PORT,
        database=database,
    )
    return create_engine(url), url.render_as_string(hide_password=True)


def main(argv: list[str] | None = None, *, connect=None, session=None, store_factory=None) -> int:
    from core import config

    defaults = {
        "request_delay": float(config.IMPORT_REQUEST_DELAY),
        "timeout": config.PRAVO_API_TIMEOUT,
    }
    parser = build_parser(defaults)
    args = parser.parse_args(argv)
    if args.request_delay < defaults["request_delay"]:
        parser.error(
            f"--request-delay must be at least IMPORT_REQUEST_DELAY ({defaults['request_delay']})"
        )
    if args.limit is not None and args.limit < 0:
        parser.error("--limit must not be negative")
    if args.refetch_not_bound and (args.report or args.recheck):
        parser.error("--refetch-not-bound goes alone or with --dry-run")
    if args.recheck and args.keep_sig_dir is None:
        parser.error("--recheck reads the kept signatures: give --keep-sig-dir")
    try:
        sig_store = ByteStore(args.keep_sig_dir) if args.keep_sig_dir else None
        pdf_store = ByteStore(args.keep_pdf_dir) if args.keep_pdf_dir else None
    except ValueError as exc:
        parser.error(str(exc))
    writes = not (args.dry_run or args.report)
    if writes and args.database.strip().lower() == WORKING_DATABASE and not args.yes:
        parser.error(
            f"refusing to write to the working database {WORKING_DATABASE!r} without --yes"
        )

    engine, shown = (connect or _connect)(args.database, config)
    mode = (
        "dry-run"
        if args.dry_run
        else "report" if args.report else "recheck" if args.recheck else "run"
    )
    if args.refetch_not_bound:
        mode = "refetch-not-bound" + (" dry-run" if args.dry_run else "")
    print(f"target database: {shown}", file=sys.stderr)
    print(
        f"verifier {vs.VERIFIER}, {CAPTURE_ID}@{CAPTURE_VERSION}, sample {args.sample_size}, "
        f"min/stratum {args.min_per_stratum}, seed {args.seed!r}, limit {args.limit}, "
        f"delay {args.request_delay}s, read timeout {args.timeout}s, mode {mode}",
        file=sys.stderr,
    )
    with engine.connect() as connection:
        store = (store_factory or PostgresStore)(connection)
        actual = store.database()
        if actual != args.database:
            print(f"connected to {actual!r}, not {args.database!r}; refusing", file=sys.stderr)
            return 2
        if not store.schema_present():
            print(
                "migrations 013 (source_artifacts, source_retrievals, signature_checks) and 014 "
                "(signature_checks.reason) are not both applied to this database; refusing",
                file=sys.stderr,
            )
            return 2
        strata, alloc, documents = plan(store, args.sample_size, args.min_per_stratum, args.seed)
        connection.commit()
        design = design_summary(strata, alloc) | {
            "excluded_from_frame": store.excluded(),
            "seed": args.seed,
            "min_per_stratum": args.min_per_stratum,
            "pdf_file_size": size_summary(documents),
        }
        connection.commit()
        if args.refetch_not_bound and args.dry_run:
            found = refetch_candidates(store, documents)
            connection.commit()
            by_id = {d.document_id: d for d in documents}
            listed = found if args.limit is None else found[: args.limit]
            plan_out = {
                "mode": "refetch-not-bound",
                "verifier": vs.VERIFIER,
                "reasons": list(REFETCH_REASONS),
                "candidates": len(found),
                "listed": [
                    {
                        "eo_number": by_id[c.document_id].eo_number,
                        "block": by_id[c.document_id].block,
                        "year": by_id[c.document_id].year,
                        "content_bound": c.content_bound,
                        "reason": c.reason,
                        "verified_at": c.verified_at.isoformat(),
                        "pdf_sha256": c.content_sha256,
                        "sig_uri": c.signature_uri,
                        "pdf_uri": c.content_uri,
                    }
                    for c in listed
                ],
            }
            text = json.dumps(plan_out, ensure_ascii=False, indent=2)
            sys.stdout.buffer.write((text + "\n").encode("utf-8"))
            return 0
        if args.dry_run:
            head = [asdict(d) for d in documents[: args.limit if args.limit is not None else 20]]
            text = json.dumps({"design": design, "first": head}, ensure_ascii=False, indent=2)
            sys.stdout.buffer.write((text + "\n").encode("utf-8"))
            return 0
        if args.report:
            result = report(store, strata, documents) | {"design": design}
            text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
            sys.stdout.buffer.write((text + "\n").encode("utf-8"))
            return 0

        import requests

        http = session or requests.Session()
        http.headers["User-Agent"] = USER_AGENT
        settings = Settings(
            base_url=args.base_url,
            request_delay=args.request_delay,
            timeout=args.timeout,
            sig_store=sig_store,
            pdf_store=pdf_store,
        )
        fetcher = Fetcher(
            http,
            pacer=Pacer(args.request_delay),
            timeout=args.timeout,
            backoff=lambda n: float(config.calculate_backoff_delay(max(n, 0))),
        )
        sink = args.results_jsonl.open("a", encoding="utf-8") if args.results_jsonl else None

        def log_line(line: dict[str, Any]) -> None:
            text = json.dumps(line, ensure_ascii=False)
            if sink is not None:
                sink.write(text + "\n")
                sink.flush()
            print(text, file=sys.stderr)

        action = refetch if args.refetch_not_bound else recheck if args.recheck else run
        try:
            summary = action(
                store, fetcher, settings, documents, limit=args.limit, log_line=log_line
            )
        finally:
            if sink is not None:
                sink.close()
        print(json.dumps(summary), file=sys.stderr)
    engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
