"""Opt-in check of the verifier against real portal pairs (issue #104).

Skipped unless ``LAW7_TEST_LIVE_PORTAL=1``. It downloads (PDF, .sig) pairs from
publication.pravo.gov.ru at run time into a temporary directory that it deletes, verifies
them, and commits and keeps nothing: real signatures carry the signer's personal identifiers
(AGENTS.md, "Personal data in official artifacts"), so they are never fixtures. It confirms
that the byte conventions the synthetic fixtures share with the verifier hold for the
portal's own files. No personal field is printed: assertions compare statuses and booleans.

Eight requests, at least 2.5 seconds apart, with a User-Agent that names the project.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLS = REPO_ROOT / "scripts" / "tools" / "provenance"
PORTAL = "http://publication.pravo.gov.ru"
USER_AGENT = "law7-live-portal-test/0.1 (+https://github.com/mikhashev/law7)"
DELAY = 2.5

pytestmark = pytest.mark.skipif(
    os.environ.get("LAW7_TEST_LIVE_PORTAL") != "1",
    reason="opt-in: set LAW7_TEST_LIVE_PORTAL=1 to download real pairs from the portal",
)

# (eoNumber, expected encoding, expected status), measured 2026-12-17.
PAIRS = [
    ("5000202407080004", "base64", "content_bound"),
    ("9200202001270006", "der", "content_bound"),
    ("0300201912160014", "pem", "content_bound"),
    ("8900201909060013", "pem", "not_measured"),  # GOST R 34.11-94
]


def _load(name: str):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


vs = _load("verify_sig")


@pytest.fixture(scope="module")
def downloads():
    import requests

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    with tempfile.TemporaryDirectory(prefix="law7-live-portal-") as folder:
        out = {}
        first = True
        for eo, _, _ in PAIRS:
            for kind in ("sig", "pdf"):
                if not first:
                    time.sleep(DELAY)
                first = False
                response = session.get(f"{PORTAL}/file/{kind}?eoNumber={eo}", timeout=(30, 30))
                assert response.status_code == 200, (eo, kind, response.status_code)
                path = Path(folder) / f"{eo}.{kind}"
                path.write_bytes(response.content)
                out[(eo, kind)] = path
        yield out
    # the directory and the signatures in it are gone here


def _excluded_attributes(sig: bytes) -> list[tuple[str, str]]:
    """(OID, value) of the signer's subject attributes outside the allowlist, in memory only.

    A value that is also the value of an allowlisted attribute (an organisation certificate
    whose CN repeats its O, for example) is not personal and is left out.
    """
    from asn1crypto import cms

    der, _ = vs.normalise_signature(sig)
    signed = cms.ContentInfo.load(der)["content"]
    cert = vs._find_signer_certificate(signed, signed["signer_infos"][0])
    attributes = [
        (a["type"].dotted, a["value"].native)
        for rdn in cert["tbs_certificate"]["subject"].chosen
        for a in rdn
    ]
    allowed = {v for oid, v in attributes if oid in vs.SUBJECT_ATTRIBUTES}
    allowed |= {v for oid, v in attributes if oid in vs.INN_ATTRIBUTES and len(v) == 10}
    return [
        (oid, v)
        for oid, v in attributes
        if isinstance(v, str)
        and len(v) > 3
        and not any(v in kept for kept in allowed)
        and oid not in vs.SUBJECT_ATTRIBUTES
    ]


@pytest.mark.parametrize("eo,encoding,status", PAIRS)
def test_a_real_pair_checks_as_measured_and_leaks_no_personal_field(
    downloads, eo, encoding, status
):
    sig = downloads[(eo, "sig")].read_bytes()
    with downloads[(eo, "pdf")].open("rb") as content:
        result = vs.verify_stream(content, sig)
    assert result.content_bound == status
    assert result.source_encoding == encoding
    assert result.signer_authority == "observed"
    assert vs.allowlist_violations(result.signer_observed) == []
    text = json.dumps(result.to_dict(), ensure_ascii=False)
    leaked = sorted({oid for oid, value in _excluded_attributes(sig) if value in text})
    assert leaked == [], "these subject attributes (OIDs only) reached the result"
    if status == "content_bound":
        assert result.message_digest_match is True and result.signature_valid is True
