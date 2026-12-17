#!/usr/bin/env python
"""Capture a stratified sample of publication PDFs and their detached signatures (issue #104).

For each sampled document this tool fetches ``/file/sig?eoNumber=...`` and then
``/file/pdf?eoNumber=...`` from publication.pravo.gov.ru, records every attempt in
``source_retrievals``, every complete HTTP 200 download in ``source_artifacts`` and one
``signature_checks`` row per verifier version (migration 013_source_provenance.sql; statuses
in docs/SCOPE.md section 1.4; the sample design in docs/SCOPE.md section 3).

* **Sample.** Strata are the four-digit block prefix of ``eo_number`` times the publication
  year (``documents.publication_block_id`` is empty, so the prefix is the block). Each stratum
  gets ``--min-per-stratum`` documents (all of them when it is smaller), the rest of
  ``--sample-size`` goes to strata in proportion to their size. Inside a stratum documents are
  ranked by ``md5(seed:eo_number)``, so the sample is reproducible from ``--seed`` alone.
  Capture order: regional before federal (block ``0001``), oldest year first, and inside a
  year one document per stratum in turn, so a run cut short still spreads over the blocks.
* **Per document.** The ``.sig`` first: a served signature decides whether the PDF needs a
  Streebog-256 besides its sha256. Both are streamed in chunks and hashed on the fly; the
  PDF is never held in memory and only its hash is kept (``bytes_uri`` NULL) unless
  ``--keep-pdf-dir`` stores the file. The ``.sig`` bytes go to ``raw_bytes``. At least
  ``--request-delay`` seconds (default ``IMPORT_REQUEST_DELAY``) separate the end of one
  request from the start of the next. A 5xx, 429, timeout, connection error or truncated body
  is retried with ``calculate_backoff_delay`` on top of the delay, three attempts at most.
  ``signature_served = false`` only after a 404; any other failure leaves no check.
* **Resumable.** A document that already has a check by this verifier version is skipped.
* **Safety.** The database comes only from ``--database`` (never ``DB_NAME``); host, port,
  user and password come from the pipeline settings. The tool prints the target before it
  starts, refuses a database without migration 013, and refuses the working ``law7``
  database without ``--yes``. ``--dry-run`` prints the design and the first documents of the
  plan and makes no request and no write. ``--report`` prints per-stratum results.

Usage::

    python scripts/tools/provenance/capture_sample.py --database law7_104_scratch --dry-run
    python scripts/tools/provenance/capture_sample.py --database law7_104_scratch --limit 30
    python scripts/tools/provenance/capture_sample.py --database law7_104_scratch --report
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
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
CAPTURE_VERSION = "0.1.0"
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
    """Regional before federal, oldest year first, one document per stratum in turn."""
    return sorted(documents, key=lambda d: (d.federal, d.year, d.rank, d.block, d.eo_number))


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
    """One request as observed. ``complete`` only for an HTTP 200 whose body arrived in full."""

    uri: str
    artifact_type: str
    attempted_at: datetime
    http_status: int | None = None
    error: str | None = None
    complete: bool = False
    retrieved_at: datetime | None = None
    content_type: str | None = None
    content_length: int | None = None
    sha256: str | None = None
    nbytes: int = 0
    raw: bytes | None = None
    streebog256: bytes | None = None
    kept_path: Path | None = None
    seconds: float = 0.0

    @property
    def retryable(self) -> bool:
        if self.complete:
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
        keep_path: Path | None = None,
    ) -> Fetch:
        attempts: list[Attempt] = []
        for number in range(self.max_attempts):
            self.pacer.wait(extra=self.backoff(number - 1) if number else 0.0)
            started = self.clock()
            try:
                attempt = self._once(uri, artifact_type, keep_bytes, streebog, keep_path)
            finally:
                self.pacer.done()
            attempt.seconds = self.clock() - started
            attempts.append(attempt)
            if attempt.complete or not attempt.retryable:
                break
        return Fetch(attempts)

    def _once(self, uri, artifact_type, keep_bytes, streebog, keep_path) -> Attempt:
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
                if keep_path is not None:
                    keep_path.parent.mkdir(parents=True, exist_ok=True)
                    partial = keep_path.with_name(keep_path.name + ".part")
                    out = partial.open("wb")
                else:
                    out = None
                try:
                    for chunk in response.iter_content(CHUNK_SIZE):
                        if not chunk:
                            continue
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
                if encoded == "identity" and declared is not None and declared != attempt.nbytes:
                    attempt.error = f"truncated: received {attempt.nbytes} of {declared} bytes"
                    return attempt
                attempt.complete = True
                attempt.retrieved_at = utc_now()
                attempt.content_length = declared if encoded == "identity" else None
                attempt.sha256 = sha.hexdigest()
                attempt.raw = bytes(body) if body is not None else None
                attempt.streebog256 = gost.digest() if gost is not None else None
                if partial is not None:
                    final = keep_path.with_name(f"{keep_path.stem}-{attempt.sha256[:16]}.pdf")
                    os.replace(partial, final)
                    attempt.kept_path = final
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
        raw_bytes=attempt.raw if attempt.artifact_type == SIG else None,
        bytes_uri=attempt.kept_path.resolve().as_uri() if attempt.kept_path else None,
    )


def build_record(
    document: SampleDocument,
    sig: Fetch,
    pdf: Fetch,
    result: vs.SignatureCheck | None,
    verified_at: datetime,
) -> DocumentRecord:
    """The rows one document produces, following the 013 constraints (docs/SCOPE.md 1.4)."""
    record = DocumentRecord(document=document, result=result)
    by_fetch: dict[int, ArtifactRow] = {}
    for fetch in (sig, pdf):
        if fetch.outcome == "ok":
            row = _artifact(document, fetch.last)
            record.artifacts.append(row)
            by_fetch[id(fetch)] = row
        for attempt in fetch.attempts:
            record.retrievals.append(
                RetrievalRow(
                    requested_uri=attempt.uri,
                    artifact_type=attempt.artifact_type,
                    document_id=document.document_id,
                    attempted_at=attempt.attempted_at,
                    http_status=attempt.http_status,
                    error=attempt.error,
                    artifact=by_fetch.get(id(fetch)) if attempt.complete else None,
                )
            )
    content = by_fetch.get(id(pdf))
    if content is None or sig.outcome == "failed":
        return record  # nothing to check against, or the signature question is unmeasured
    if sig.outcome == "not_found":
        record.check = CheckRow(
            content_artifact=content,
            signature_artifact=None,
            signature_served=False,
            content_bound=vs.NOT_MEASURED,
            chain_validation=vs.CHAIN_NOT_PERFORMED,
            signer_authority=vs.NOT_MEASURED,
            signer_observed=None,
            verifier_id=vs.VERIFIER_ID,
            verifier_version=vs.VERIFIER_VERSION,
            verified_at=verified_at,
        )
        return record
    if result is None:
        raise ValueError("a served signature needs a verifier result")
    record.check = CheckRow(
        content_artifact=content,
        signature_artifact=by_fetch[id(sig)],
        signature_served=True,
        content_bound=result.content_bound,
        chain_validation=result.chain_validation,
        signer_authority=result.signer_authority,
        signer_observed=result.signer_observed,
        verifier_id=result.verifier_id,
        verifier_version=result.verifier_version,
        verified_at=verified_at,
    )
    return record


class ConstraintError(ValueError):
    """A record that migration 013 would reject."""


def validate_record(record: DocumentRecord) -> None:
    """The 013 constraints, checked before anything is written."""

    def need(condition: bool, message: str) -> None:
        if not condition:
            raise ConstraintError(f"{record.document.eo_number}: {message}")

    for a in record.artifacts:
        need(a.http_status == 200, "an artifact needs HTTP 200")
        need(a.artifact_type in {PDF, SIG}, "unknown artifact type")
        need(len(a.source_sha256) == 64 and a.source_sha256 == a.source_sha256.lower(), "sha256")
        need(a.source_bytes_len >= 0, "length")
        need(a.content_length is None or a.content_length == a.source_bytes_len, "length differs")
        need(a.raw_bytes is None or len(a.raw_bytes) == a.source_bytes_len, "raw length")
        need(a.artifact_type == SIG or a.raw_bytes is None, "PDF bytes are never kept in a row")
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
    need(c.content_artifact.artifact_type == PDF, "content must be the PDF")
    need(c.content_bound in {vs.CONTENT_BOUND, vs.NOT_BOUND, vs.NOT_MEASURED}, "content_bound")
    need(c.chain_validation == vs.CHAIN_NOT_PERFORMED, "chain_validation")
    need(c.signer_authority in {vs.OBSERVED, vs.NOT_MEASURED}, "signer_authority")
    need((c.signer_authority == vs.OBSERVED) == (c.signer_observed is not None), "observed")
    need(not c.signature_served or c.signature_artifact is not None, "served needs an artifact")
    need(c.signature_artifact is not c.content_artifact, "distinct artifacts")
    if not c.signature_served:
        need(c.signature_artifact is None, "not served has no artifact")
        need(c.content_bound == vs.NOT_MEASURED, "not served is not measured")
        need(c.signer_authority == vs.NOT_MEASURED, "not served has no signer")
        sig_attempts = [r for r in record.retrievals if r.artifact_type == SIG]
        need(bool(sig_attempts) and sig_attempts[-1].http_status == 404, "not served needs 404")


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


class Store(Protocol):
    def schema_present(self) -> bool: ...

    def strata(self) -> list[Stratum]: ...

    def excluded(self) -> int: ...

    def sample(self, alloc: dict[tuple[str, int], int], seed: str) -> list[SampleDocument]: ...

    def checked(self, document_ids: list[str], verifier_id: str, version: str) -> set[str]: ...

    def write(self, record: DocumentRecord) -> None: ...

    def outcomes(self, document_ids: list[str], verifier_id: str, version: str) -> dict: ...


FRAME_WHERE = "d.eo_number ~ '^[0-9]{16}$' AND d.publish_date IS NOT NULL"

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


class PostgresStore:
    """The 013 tables through one SQLAlchemy connection; ``write`` is one transaction."""

    def __init__(self, connection, *, commit: bool = True) -> None:
        self.conn = connection
        self.commit = commit

    def _sql(self, statement: str, **params):
        from sqlalchemy import text

        return self.conn.execute(text(statement), params)

    def database(self) -> str:
        return self._sql("SELECT current_database()").scalar()

    def schema_present(self) -> bool:
        return all(
            self._sql("SELECT to_regclass(:t)", t=f"public.{t}").scalar() is not None
            for t in PROVENANCE_TABLES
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

    def _artifact_id(self, a: ArtifactRow) -> str:
        """Insert the artifact, or reuse the row of identical bytes at the same URI.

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
            return existing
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
            "CAST(:d AS uuid), :t, :u, :at, :st, :ct, :cl, :h, :n, :raw, :buri)",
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
            raw=a.raw_bytes,
            buri=a.bytes_uri,
        )
        return a.id

    def write(self, record: DocumentRecord) -> None:
        validate_record(record)
        try:
            ids = {id(a): self._artifact_id(a) for a in record.artifacts}
            for r in record.retrievals:
                self._sql(
                    "INSERT INTO source_retrievals (requested_uri, artifact_type, document_id, "
                    "attempted_at, http_status, error, artifact_id) VALUES (:u, :t, "
                    "CAST(:d AS uuid), :at, :st, :err, CAST(:aid AS uuid))",
                    u=r.requested_uri,
                    t=r.artifact_type,
                    d=r.document_id,
                    at=r.attempted_at,
                    st=r.http_status,
                    err=r.error,
                    aid=ids[id(r.artifact)] if r.artifact is not None else None,
                )
            c = record.check
            if c is not None:
                self._sql(
                    "INSERT INTO signature_checks (content_artifact_id, signature_artifact_id, "
                    "signature_served, content_bound, chain_validation, signer_authority, "
                    "signer_observed, verifier_id, verifier_version, verified_at) VALUES ("
                    "CAST(:ca AS uuid), CAST(:sa AS uuid), :served, :cb, :chain, :auth, "
                    "CAST(:obs AS jsonb), :vid, :ver, :at) "
                    "ON CONFLICT ON CONSTRAINT uq_signature_checks_per_verifier DO NOTHING",
                    ca=ids[id(c.content_artifact)],
                    sa=ids[id(c.signature_artifact)] if c.signature_artifact else None,
                    served=c.signature_served,
                    cb=c.content_bound,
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
        except Exception:
            if self.commit:
                self.conn.rollback()
            raise
        if self.commit:
            self.conn.commit()

    def outcomes(self, document_ids: list[str], verifier_id: str, version: str) -> dict:
        """Per document: the check's statuses, or failed (tried, no check), or pending."""
        if not document_ids:
            return {}
        rows = self._sql(
            "SELECT i.id::text, sc.signature_served, sc.content_bound, "
            "EXISTS (SELECT 1 FROM source_retrievals r WHERE r.document_id = i.id) "
            "FROM unnest(CAST(:ids AS uuid[])) AS i(id) "
            "LEFT JOIN LATERAL (SELECT c.signature_served, c.content_bound "
            "  FROM signature_checks c JOIN source_artifacts sa ON sa.id = c.content_artifact_id "
            "  WHERE sa.document_id = i.id AND c.verifier_id = :vid AND c.verifier_version = :ver "
            "  ORDER BY c.verified_at DESC LIMIT 1) sc ON true",
            ids=document_ids,
            vid=verifier_id,
            ver=version,
        )
        return {i: classify(served, bound, tried) for i, served, bound, tried in rows}


def classify(served: bool | None, bound: str | None, tried: bool) -> str:
    if served is True:
        return bound
    if served is False:
        return "not_served"
    return "failed" if tried else "pending"


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------


@dataclass
class Settings:
    base_url: str = DEFAULT_BASE_URL
    request_delay: float = 2.0
    timeout: float = 30.0
    keep_pdf_dir: Path | None = None


def document_uris(base_url: str, eo_number: str) -> tuple[str, str]:
    base = base_url.rstrip("/")
    return (f"{base}/file/sig?eoNumber={eo_number}", f"{base}/file/pdf?eoNumber={eo_number}")


def capture_document(
    document: SampleDocument, fetcher: Fetcher, settings: Settings, clock=time.monotonic
) -> tuple[DocumentRecord, dict[str, Any]]:
    """Fetch, hash and check one document; returns the rows and a log line."""
    started = clock()
    sig_uri, pdf_uri = document_uris(settings.base_url, document.eo_number)
    sig = fetcher.fetch(sig_uri, SIG, keep_bytes=True)
    parsed = vs.parse_signature(sig.last.raw) if sig.outcome == "ok" else None
    needs_streebog = parsed is not None and parsed.content_digest_name == vs.Streebog256.name
    keep = settings.keep_pdf_dir / f"{document.eo_number}.pdf" if settings.keep_pdf_dir else None
    pdf = fetcher.fetch(pdf_uri, PDF, streebog=needs_streebog, keep_path=keep)
    result = None
    if parsed is not None and pdf.outcome == "ok":
        result = vs.check_parsed(parsed, pdf.last.streebog256 if needs_streebog else None)
    record = build_record(document, sig, pdf, result, utc_now())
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
        "content_bound": record.check.content_bound if record.check else None,
        "signature_served": record.check.signature_served if record.check else None,
        "reason": result.reason if result else None,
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


def report(store: Store, strata: list[Stratum], documents: list[SampleDocument]) -> dict[str, Any]:
    """Raw counts per stratum, Wilson intervals, and stratified overall shares."""
    outcomes = store.outcomes(
        [d.document_id for d in documents], vs.VERIFIER_ID, vs.VERIFIER_VERSION
    )
    population = {s.key: s.population for s in strata}
    classes = ("content_bound", "not_bound", "not_measured", "not_served", "failed", "pending")
    cells: dict[tuple[str, int], dict[str, int]] = {}
    for d in documents:
        cell = cells.setdefault((d.block, d.year), dict.fromkeys(classes, 0))
        cell[outcomes.get(d.document_id, "pending")] += 1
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
            }
            for k in keys
        }

    return {
        "verifier": vs.VERIFIER,
        "capture": f"{CAPTURE_ID}@{CAPTURE_VERSION}",
        "measured_at": utc_now().isoformat(timespec="seconds"),
        "strata": rows,
        "overall_served": overall(served),
        "overall_content_bound": overall(lambda r: r["content_bound"]),
        "by_class": by(lambda r: "federal" if r["block"] == FEDERAL_BLOCK else "regional"),
        "by_year": by(lambda r: r["year"]),
        "totals": {k: sum(r[k] for r in rows) for k in classes},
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
        help="target database name (never taken from DB_NAME); must have migration 013",
    )
    parser.add_argument(
        "--yes", action="store_true", help=f"allow the working {WORKING_DATABASE!r}"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the plan; no request, no write"
    )
    parser.add_argument("--report", action="store_true", help="print per-stratum results as JSON")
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
    parser.add_argument("--keep-pdf-dir", type=Path, default=None, help="also store the PDFs")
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
    writes = not (args.dry_run or args.report)
    if writes and args.database.strip().lower() == WORKING_DATABASE and not args.yes:
        parser.error(
            f"refusing to write to the working database {WORKING_DATABASE!r} without --yes"
        )

    engine, shown = (connect or _connect)(args.database, config)
    print(f"target database: {shown}", file=sys.stderr)
    print(
        f"verifier {vs.VERIFIER}, {CAPTURE_ID}@{CAPTURE_VERSION}, sample {args.sample_size}, "
        f"min/stratum {args.min_per_stratum}, seed {args.seed!r}, limit {args.limit}, "
        f"delay {args.request_delay}s, read timeout {args.timeout}s, "
        f"mode {'dry-run' if args.dry_run else 'report' if args.report else 'run'}",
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
                "migration 013 (source_artifacts, source_retrievals, signature_checks) is not "
                "applied to this database; refusing",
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
            keep_pdf_dir=args.keep_pdf_dir,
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

        try:
            summary = run(store, fetcher, settings, documents, limit=args.limit, log_line=log_line)
        finally:
            if sink is not None:
                sink.close()
        print(json.dumps(summary), file=sys.stderr)
    engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
