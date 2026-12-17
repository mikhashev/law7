"""Offline tests of the detached signature verifier (scripts/tools/provenance/verify_sig.py).

Fixtures: scripts/test/fixtures/official/ (real portal responses, byte for byte; see its
MANIFEST.md). No network, no database. Every negative case is derived from those bytes at run
time: a tampered PDF, a tampered signature, truncated and garbled signatures.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES = REPO_ROOT / "scripts" / "test" / "fixtures" / "official"
MODULE = REPO_ROOT / "scripts" / "tools" / "provenance" / "verify_sig.py"


def _load():
    """By file path: the module is a script, not an installed package."""
    if "verify_sig" in sys.modules:
        return sys.modules["verify_sig"]
    spec = importlib.util.spec_from_file_location("verify_sig", MODULE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


vs = _load()

BASE64_EO = "5000202407080004"  # bare base64, Streebog-256
DER_EO = "9200202001270006"  # DER, Streebog-256
PEM_94_EO = "8900201909060013"  # non-standard PEM, GOST R 34.11-94
PEM_EO = "0300201912160014"  # non-standard PEM, Streebog-256


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def pair(eo: str) -> tuple[bytes, bytes]:
    return fixture(f"{eo}.pdf"), fixture(f"{eo}.sig")


def assert_schema_shape(result) -> None:
    """The invariants migration 013 enforces on a signature_checks row."""
    assert result.content_bound in {"content_bound", "not_bound", "not_measured"}
    assert result.chain_validation == "not_performed"
    assert result.signer_authority in {"observed", "not_measured"}
    assert (result.signer_authority == "observed") == (result.signer_observed is not None)
    assert result.verifier == f"{result.verifier_id}@{result.verifier_version}"
    assert (result.reason is None) == (result.content_bound == "content_bound")


# ---------------------------------------------------------------------------
# The fixtures themselves
# ---------------------------------------------------------------------------


def manifest_rows() -> list[tuple[str, int, str]]:
    text = (FIXTURES / "MANIFEST.md").read_text(encoding="utf-8")
    rows = re.findall(
        r"^\| `([0-9]{16}\.(?:pdf|sig))` \|[^|]*\|[^|]*\| (\d+) \| `([0-9a-f]{64})`", text, re.M
    )
    return [(name, int(size), sha) for name, size, sha in rows]


def test_manifest_lists_every_fixture_file():
    listed = {name for name, _, _ in manifest_rows()}
    present = {p.name for p in FIXTURES.iterdir() if p.suffix in {".pdf", ".sig"}}
    assert listed == present and len(listed) == 8


@pytest.mark.parametrize("name,size,sha", manifest_rows())
def test_fixture_bytes_match_manifest(name, size, sha):
    """A line-ending conversion on checkout would change these; .gitattributes forbids it."""
    data = fixture(name)
    assert len(data) == size
    assert hashlib.sha256(data).hexdigest() == sha


# ---------------------------------------------------------------------------
# Streebog-256
# ---------------------------------------------------------------------------


def test_streebog256_standard_vector():
    """GOST R 34.11-2012, appendix A, example 1 (63 bytes), in byte order."""
    message = b"012345678901234567890123456789012345678901234567890123456789012"
    expected = "9d151eefd8590b89daa6ba6cb74af9275dd051026bb149a452fd84e5e57b5500"
    assert vs.Streebog256(message).hexdigest() == expected


@pytest.mark.parametrize("chunk", [1, 7, 63, 64, 65, 1000, 4097, 1 << 16])
def test_streebog256_any_chunking_gives_the_one_shot_digest(chunk):
    """Regression: gostcrypto 1.2.5 alone is wrong for chunks not a multiple of 64 bytes."""
    data = fixture(f"{BASE64_EO}.pdf")
    hasher = vs.Streebog256()
    for start in range(0, len(data), chunk):
        hasher.update(data[start : start + chunk])
    assert hasher.digest() == vs.streebog256(data)


def test_streebog256_refuses_update_after_digest():
    hasher = vs.Streebog256(b"abc")
    hasher.digest()
    with pytest.raises(ValueError):
        hasher.update(b"d")


# ---------------------------------------------------------------------------
# Encodings
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "eo,encoding",
    [(BASE64_EO, "base64"), (DER_EO, "der"), (PEM_94_EO, "pem"), (PEM_EO, "pem")],
)
def test_each_real_encoding_is_recognised(eo, encoding):
    der, found = vs.normalise_signature(fixture(f"{eo}.sig"))
    assert found == encoding
    assert der[:1] == b"\x30"


def test_all_encodings_of_one_signature_give_the_same_der():
    der, _ = vs.normalise_signature(fixture(f"{DER_EO}.sig"))
    b64 = base64.b64encode(der)
    wrapped = b"\r\n".join(b64[i : i + 64] for i in range(0, len(b64), 64))
    for variant in (
        b64,
        wrapped,
        b"----- BEGIN PKCS7 SIGNED -----\r\n" + wrapped + b"\r\n----- END PKCS7 SIGNED -----\r\n",
        b"-----BEGIN PKCS7-----\n" + wrapped.replace(b"\r\n", b"\n") + b"\n-----END PKCS7-----\n",
    ):
        assert vs.normalise_signature(variant)[0] == der


def rearmour_as_portal_pem(sig: bytes) -> bytes:
    """The base64 fixture in the portal's non-standard PEM form (CRLF, spaced dashes)."""
    der, _ = vs.normalise_signature(sig)
    b64 = base64.b64encode(der)
    lines = [b64[i : i + 64] for i in range(0, len(b64), 64)]
    return b"\r\n".join(
        [b"----- BEGIN PKCS7 SIGNED -----", *lines, b"----- END PKCS7 SIGNED -----", b""]
    )


# ---------------------------------------------------------------------------
# content_bound
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("eo,encoding", [(BASE64_EO, "base64"), (DER_EO, "der"), (PEM_EO, "pem")])
def test_real_pair_is_content_bound(eo, encoding):
    pdf, sig = pair(eo)
    result = vs.verify_detached(pdf, sig)
    assert result.content_bound == "content_bound"
    assert result.reason is None
    assert result.message_digest_match is True
    assert result.signature_valid is True
    assert result.source_encoding == encoding
    assert result.digest_algorithm == vs.OID_STREEBOG_256
    assert result.signer_authority == "observed"
    assert_schema_shape(result)


def test_base64_rearmoured_as_portal_pem_is_content_bound():
    """The same signature in another encoding gives the same answer."""
    pdf, sig = pair(BASE64_EO)
    result = vs.verify_detached(pdf, rearmour_as_portal_pem(sig))
    assert result.content_bound == "content_bound"
    assert result.source_encoding == "pem"
    assert result.signer_observed["source_encoding"] == "pem"


def test_signer_fields_are_observed_not_judged():
    pdf, sig = pair(BASE64_EO)
    observed = vs.verify_detached(pdf, sig).signer_observed
    cert = observed["certificate"]
    assert observed["detached"] is True
    assert observed["digest_algorithm"] == "1.2.643.7.1.1.2.2"
    assert observed["signature_algorithm"] == "1.2.643.7.1.1.1.1"
    assert observed["signing_time"] == "2024-07-08T07:53:21Z"
    assert observed["certificates_in_signature"] == 3
    assert vs.OID_SIGNING_CERTIFICATE_V2 in observed["signed_attributes"]
    assert re.fullmatch(r"[0-9a-f]+", cert["serial_number"])
    assert re.fullmatch(r"[0-9a-f]{64}", cert["sha256"])
    assert cert["not_before"] < observed["signing_time"] < cert["not_after"]
    assert cert["public_key_algorithm"] == "1.2.643.7.1.1.1.1"
    assert cert["public_key_param_set"] == "1.2.643.2.2.36.0"
    assert {a["oid"] for a in cert["subject"]} >= {"2.5.4.3"}
    assert all(set(a) == {"oid", "name", "value"} for a in cert["subject"] + cert["issuer"])
    assert not any(key in observed for key in ("trusted", "authorised", "valid_signer"))
    json.dumps(observed, ensure_ascii=False)  # storable as JSONB


def test_stream_and_bytes_give_the_same_result(tmp_path):
    pdf, sig = pair(DER_EO)
    path = tmp_path / "content.pdf"
    path.write_bytes(pdf)
    with path.open("rb") as stream:
        assert vs.verify_stream(stream, sig) == vs.verify_detached(pdf, sig)


# ---------------------------------------------------------------------------
# not_bound
# ---------------------------------------------------------------------------


def _flip(data: bytes, index: int) -> bytes:
    return data[:index] + bytes([data[index] ^ 0x01]) + data[index + 1 :]


@pytest.mark.parametrize(
    "tamper",
    [
        pytest.param(lambda b: _flip(b, len(b) // 2), id="one-bit-in-the-middle"),
        pytest.param(lambda b: _flip(b, 0), id="first-byte"),
        pytest.param(lambda b: b + b"\n", id="one-byte-appended"),
        pytest.param(lambda b: b[:-1], id="last-byte-dropped"),
        pytest.param(lambda b: b"", id="empty-content"),
    ],
)
@pytest.mark.parametrize("eo", [BASE64_EO, DER_EO])
def test_tampered_pdf_is_not_bound(eo, tamper):
    pdf, sig = pair(eo)
    result = vs.verify_detached(tamper(pdf), sig)
    assert result.content_bound == "not_bound"
    assert result.reason == "message_digest_mismatch"
    assert result.message_digest_match is False
    assert result.signature_valid is True  # the signature itself is intact
    assert result.signer_authority == "observed"
    assert_schema_shape(result)


def _der_with_flipped(eo: str, locate) -> bytes:
    der, _ = vs.normalise_signature(fixture(f"{eo}.sig"))
    needle = locate(der)
    index = der.find(needle)
    assert index > 0 and der.find(needle, index + 1) == -1
    return _flip(der, index + len(needle) // 2)


def test_tampered_signature_value_is_not_bound():
    from asn1crypto import cms

    def signature_value(der):
        return cms.ContentInfo.load(der)["content"]["signer_infos"][0]["signature"].native

    pdf, _ = pair(DER_EO)
    result = vs.verify_detached(pdf, _der_with_flipped(DER_EO, signature_value))
    assert result.content_bound == "not_bound"
    assert result.reason == "signature_invalid"
    assert result.message_digest_match is True
    assert result.signature_valid is False
    assert_schema_shape(result)


def test_tampered_signed_attribute_is_not_bound():
    """A changed signingTime keeps the digest but breaks the signature over the attributes."""
    pdf, _ = pair(DER_EO)
    result = vs.verify_detached(pdf, _der_with_flipped(DER_EO, lambda der: b"200123090336Z"))
    assert result.content_bound == "not_bound"
    assert result.reason == "signature_invalid"
    assert result.signer_observed["signing_time"] != "2020-01-23T09:03:36Z"


# ---------------------------------------------------------------------------
# not_measured
# ---------------------------------------------------------------------------


def test_gost_r_34_11_94_is_not_measured_not_failed():
    pdf, sig = pair(PEM_94_EO)
    result = vs.verify_detached(pdf, sig)
    assert result.content_bound == "not_measured"
    assert result.reason == "digest_algorithm_unsupported"
    assert "GOST R 34.11-94" in result.detail
    assert result.digest_algorithm == vs.OID_GOST_R_34_11_94
    assert result.message_digest_match is None and result.signature_valid is None
    # The certificate is still read: the signer is observed even though the check is not.
    assert result.signer_authority == "observed"
    assert result.signer_observed["source_encoding"] == "pem"
    assert result.signer_observed["signature_algorithm"] == "1.2.643.2.2.19"
    assert_schema_shape(result)


def test_gost_r_34_11_94_needs_no_content_digest():
    """The sampler hashes a PDF with Streebog only when the signature can use it."""
    parsed = vs.parse_signature(fixture(f"{PEM_94_EO}.sig"))
    assert parsed.content_digest_name is None
    assert vs.check_parsed(parsed, None).content_bound == "not_measured"


def _truncations():
    der, _ = vs.normalise_signature(fixture(f"{DER_EO}.sig"))
    b64 = fixture(f"{BASE64_EO}.sig")
    pem = fixture(f"{PEM_94_EO}.sig")
    return [
        pytest.param(der[: len(der) // 2], id="der-half"),
        pytest.param(der[:-1], id="der-last-byte-dropped"),
        pytest.param(der[:4], id="der-header-only"),
        pytest.param(der + b"\x00", id="der-trailing-byte"),
        pytest.param(b64[: len(b64) // 2], id="base64-half"),
        pytest.param(b64[:-4], id="base64-last-quantum-dropped"),
        pytest.param(pem[: len(pem) // 2], id="pem-without-end-line"),
        pytest.param(b"", id="empty"),
        pytest.param(b"<html>404</html>", id="html-page"),
        pytest.param(b"\x30\x03\x02\x01\x01", id="der-not-content-info"),
    ]


@pytest.mark.parametrize("sig", _truncations())
def test_truncated_or_garbled_signature_is_not_measured(sig):
    """Decision (docs/SCOPE.md 1.4): an unparseable .sig is not_measured, never not_bound."""
    pdf, _ = pair(DER_EO)
    result = vs.verify_detached(pdf, sig)
    assert result.content_bound == "not_measured"
    assert result.reason == "signature_unparseable"
    assert result.signer_authority == "not_measured"
    assert result.signer_observed is None
    assert result.detail
    assert_schema_shape(result)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "eo,status,code", [(BASE64_EO, "content_bound", 0), (PEM_94_EO, "not_measured", 3)]
)
def test_cli_prints_json_with_the_verifier_version(eo, status, code, capsysbinary):
    exit_code = vs.main([str(FIXTURES / f"{eo}.pdf"), str(FIXTURES / f"{eo}.sig")])
    printed = json.loads(capsysbinary.readouterr().out.decode("utf-8"))
    assert exit_code == code
    assert printed["content_bound"] == status
    assert printed["verifier"] == "law7.verify_sig@0.1.0"
    assert printed["chain_validation"] == "not_performed"


def test_cli_not_bound_exit_code(tmp_path, capsysbinary):
    pdf, sig = pair(DER_EO)
    (tmp_path / "a.pdf").write_bytes(_flip(pdf, 100))
    (tmp_path / "a.sig").write_bytes(sig)
    assert vs.main([str(tmp_path / "a.pdf"), str(tmp_path / "a.sig")]) == 1
    assert json.loads(capsysbinary.readouterr().out)["reason"] == "message_digest_mismatch"


def test_cli_missing_file_is_a_usage_error(tmp_path):
    with pytest.raises(SystemExit) as exc:
        vs.main([str(tmp_path / "missing.pdf"), str(FIXTURES / f"{DER_EO}.sig")])
    assert exc.value.code == 2
