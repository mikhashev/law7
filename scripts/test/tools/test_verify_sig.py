"""Offline tests of the detached signature verifier (scripts/tools/provenance/verify_sig.py).

Fixtures: scripts/test/fixtures/synthetic/ (synthetic signatures made with a public test key
by scripts/tools/provenance/synthetic_sig.py; see its MANIFEST.md). No real signature or
certificate is used: real ones carry the signer's personal identifiers. Every negative case
is derived from the synthetic bytes in memory. No network, no database. The check against
real portal pairs is opt-in: scripts/test/tools/test_verify_sig_live_portal.py.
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
FIXTURES = REPO_ROOT / "scripts" / "test" / "fixtures" / "synthetic"
TOOLS = REPO_ROOT / "scripts" / "tools" / "provenance"


def _load(name: str):
    """By file path: the modules are scripts, not an installed package."""
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


vs = _load("verify_sig")
synth = _load("synthetic_sig")

ENCODINGS = {
    "der": "synthetic.der.sig",
    "base64": "synthetic.base64.sig",
    "pem": "synthetic.pem.sig",
}
GOST94 = "synthetic-gost94.pem.sig"

# Fake personal attributes, assembled at run time: the values are obviously not real.
OID_SNILS = "1.2.643.100.3"
OID_INN = "1.2.643.3.131.1.1"
OID_INNLE = "1.2.643.100.4"
OID_OGRN = "1.2.643.100.1"
OID_OGRNIP = "1.2.643.100.5"
OID_EMAIL = "1.2.840.113549.1.9.1"
FAKE_SNILS = "0" * 11
FAKE_PERSONAL_INN = "0" * 11 + "9"
FAKE_LEGAL_INN = "7" * 10
FAKE_EMAIL = "test.signer" + "@" + "example.test"
PERSONAL = (
    (OID_SNILS, FAKE_SNILS),
    (OID_INN, FAKE_PERSONAL_INN),
    (OID_INNLE, FAKE_PERSONAL_INN),  # a 12-digit value under the legal-entity OID too
    (OID_OGRNIP, "3" * 15),
    (OID_EMAIL, FAKE_EMAIL),
    ("2.5.4.4", "Testova"),  # surname
    ("2.5.4.42", "Testa Testovna"),  # given name
    ("2.5.4.12", "Test Officer"),  # title
    ("2.5.4.9", "1 Test Street"),  # street
)
ORGANISATIONAL = ((OID_INN, FAKE_LEGAL_INN), (OID_OGRN, "1" * 13))


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


PDF = fixture("synthetic.pdf")


def oid_der(dotted: str) -> bytes:
    from asn1crypto import core

    return core.ObjectIdentifier(dotted).dump()


def assert_schema_shape(result) -> None:
    """The invariants migrations 013 and 014 enforce on a signature_checks row."""
    assert result.content_bound in {"content_bound", "not_bound", "not_measured"}
    assert result.chain_validation == "not_performed"
    assert result.signer_authority in {"observed", "not_measured"}
    assert (result.signer_authority == "observed") == (result.signer_observed is not None)
    assert result.verifier == f"{result.verifier_id}@{result.verifier_version}"
    assert (result.reason is None) == (result.content_bound == "content_bound")
    assert vs.allowlist_violations(result.signer_observed) == []


# ---------------------------------------------------------------------------
# The fixtures themselves
# ---------------------------------------------------------------------------


def manifest_rows() -> list[tuple[str, int, str]]:
    text = (FIXTURES / "MANIFEST.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `([\w.-]+)` \| (\d+) \| `([0-9a-f]{64})`", text, re.M)
    return [(name, int(size), sha) for name, size, sha in rows]


def test_manifest_lists_every_fixture_file():
    listed = {name for name, _, _ in manifest_rows()}
    present = {p.name for p in FIXTURES.iterdir() if p.name != "MANIFEST.md"}
    assert listed == present == set(synth.fixtures())


@pytest.mark.parametrize("name,size,sha", manifest_rows())
def test_fixture_bytes_match_manifest(name, size, sha):
    data = fixture(name)
    assert len(data) == size
    assert hashlib.sha256(data).hexdigest() == sha


def test_the_generator_rebuilds_the_fixtures_byte_for_byte():
    for name, data in synth.fixtures().items():
        assert fixture(name) == data, name


def test_the_synthetic_certificate_is_obviously_fake_and_impersonal():
    cert = synth.make_certificate()
    subject = {a["type"].dotted: a["value"].native for rdn in cert.subject.chosen for a in rdn}
    assert subject["2.5.4.10"] == "Test Organisation" and subject["2.5.4.3"] == "Test Signer"
    assert not {OID_SNILS, OID_INN, OID_INNLE, OID_EMAIL} & set(subject)
    for name in [*ENCODINGS.values(), GOST94]:
        der, _ = vs.normalise_signature(fixture(name))
        for oid in (OID_SNILS, OID_INN, OID_EMAIL):
            assert oid_der(oid) not in der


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
    data = bytes(range(256)) * 40 + b"tail"
    hasher = vs.Streebog256()
    for start in range(0, len(data), chunk):
        hasher.update(data[start : start + chunk])
    assert hasher.digest() == vs.streebog256(data)


def test_gostcrypto_alone_still_needs_the_wrapper():
    """Documents the library behaviour the wrapper exists for; if this fails, revisit it."""
    from gostcrypto import gosthash

    data = bytes(range(256)) * 4
    raw = gosthash.new("streebog256")
    for start in range(0, len(data), 65):
        raw.update(data[start : start + 65])
    assert bytes(raw.digest()) != vs.streebog256(data)


def test_streebog256_refuses_update_after_digest():
    hasher = vs.Streebog256(b"abc")
    hasher.digest()
    with pytest.raises(ValueError):
        hasher.update(b"d")


# ---------------------------------------------------------------------------
# Encodings
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("encoding,name", [*ENCODINGS.items(), ("pem", GOST94)])
def test_each_encoding_is_recognised(encoding, name):
    der, found = vs.normalise_signature(fixture(name))
    assert found == encoding
    assert der[:1] == b"\x30"


def test_all_encodings_of_one_signature_give_the_same_der():
    der, _ = vs.normalise_signature(fixture(ENCODINGS["der"]))
    b64 = base64.b64encode(der)
    wrapped = b"\r\n".join(b64[i : i + 64] for i in range(0, len(b64), 64))
    for variant in (
        *(fixture(n) for n in ENCODINGS.values()),
        wrapped,
        b"-----BEGIN PKCS7-----\n" + wrapped.replace(b"\r\n", b"\n") + b"\n-----END PKCS7-----\n",
    ):
        assert vs.normalise_signature(variant)[0] == der


# ---------------------------------------------------------------------------
# content_bound
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("encoding,name", ENCODINGS.items())
def test_each_encoding_is_content_bound(encoding, name):
    result = vs.verify_detached(PDF, fixture(name))
    assert result.content_bound == "content_bound"
    assert result.reason is None
    assert result.message_digest_match is True
    assert result.signature_valid is True
    assert result.source_encoding == encoding
    assert result.digest_algorithm == vs.OID_STREEBOG_256
    assert result.signer_authority == "observed"
    assert_schema_shape(result)


def test_stream_and_bytes_give_the_same_result(tmp_path):
    path = tmp_path / "content.pdf"
    path.write_bytes(PDF)
    sig = fixture(ENCODINGS["der"])
    with path.open("rb") as stream:
        assert vs.verify_stream(stream, sig) == vs.verify_detached(PDF, sig)


# ---------------------------------------------------------------------------
# signer_observed: the allowlist
# ---------------------------------------------------------------------------


def observed_for(extra=(), issuer=None) -> dict:
    cert = synth.make_certificate(extra, issuer=issuer)
    result = vs.verify_detached(PDF, synth.make_signature(PDF, certificate=cert))
    assert result.content_bound == "content_bound"
    return result.signer_observed


def test_signer_observed_holds_exactly_the_allowlisted_keys():
    observed = observed_for()
    cert = observed["certificate"]
    assert set(observed) == set(vs.SIGNER_OBSERVED_KEYS)
    assert set(cert) == set(vs.CERTIFICATE_KEYS)
    assert cert["subject"] == {
        "C": ["RU"],
        "ST": ["Test Region"],
        "L": ["Testville"],
        "O": ["Test Organisation"],
        "OU": ["Synthetic Fixtures"],
    }
    assert observed["detached"] is True
    assert observed["signing_time"] == "2026-02-03T04:05:06Z"
    assert observed["certificates_in_signature"] == 1
    assert vs.OID_SIGNING_CERTIFICATE_V2 in observed["signed_attributes"]
    assert cert["serial_number"] == "1a7"
    assert cert["public_key_param_set"] == "1.2.643.2.2.36.0"
    assert re.fullmatch(r"[0-9a-f]{64}", cert["cert_sha256"])
    json.dumps(observed, ensure_ascii=False)  # storable as JSONB


def test_the_subject_cn_is_never_stored_even_through_a_self_issued_issuer():
    observed = observed_for()
    assert "CN" not in observed["certificate"]["subject"]
    assert "CN" not in observed["certificate"]["issuer"]  # issuer == subject here
    assert "Test Signer" not in json.dumps(observed)


def test_a_distinct_issuer_keeps_its_common_name():
    issuer = (("2.5.4.6", "RU"), ("2.5.4.10", "Test CA Organisation"), ("2.5.4.3", "Test CA"))
    observed = observed_for(issuer=issuer)
    assert observed["certificate"]["issuer"] == {
        "C": ["RU"],
        "O": ["Test CA Organisation"],
        "CN": ["Test CA"],
    }


def test_personal_identifiers_are_never_stored():
    observed = observed_for(PERSONAL + ORGANISATIONAL)
    text = json.dumps(observed, ensure_ascii=False)
    for oid, value in PERSONAL:
        assert value not in text, oid
        assert not re.search(re.escape(oid) + r"(?![\d.])", text), oid
    assert observed["certificate"]["subject"]["INN_LE"] == [FAKE_LEGAL_INN]
    assert observed["certificate"]["subject"]["OGRN"] == ["1" * 13]
    assert vs.allowlist_violations(observed) == []


@pytest.mark.parametrize("oid", [OID_INN, OID_INNLE])
def test_inn_is_told_apart_by_the_length_of_its_value(oid):
    legal = observed_for(((oid, FAKE_LEGAL_INN),))["certificate"]["subject"]
    personal = observed_for(((oid, FAKE_PERSONAL_INN),))["certificate"]["subject"]
    padded = observed_for(((oid, "00" + FAKE_LEGAL_INN),))["certificate"]["subject"]
    assert legal["INN_LE"] == [FAKE_LEGAL_INN]
    assert "INN_LE" not in personal and "INN_LE" not in padded  # 12 digits: never


def test_the_printed_result_carries_no_personal_field(tmp_path, capsysbinary):
    sig = synth.make_signature(PDF, certificate=synth.make_certificate(PERSONAL))
    (tmp_path / "a.pdf").write_bytes(PDF)
    (tmp_path / "a.sig").write_bytes(sig)
    assert vs.main([str(tmp_path / "a.pdf"), str(tmp_path / "a.sig")]) == 0
    out = capsysbinary.readouterr().out.decode("utf-8")
    for _, value in PERSONAL:
        assert value not in out


@pytest.mark.parametrize(
    "mutate,expected",
    [
        (lambda o: o.update(subject_cn="x"), "signer_observed.subject_cn"),
        (lambda o: o["certificate"].update(sha256="x"), "certificate.sha256"),
        (lambda o: o["certificate"]["subject"].update(SNILS=["x"]), "subject.SNILS"),
        (lambda o: o["certificate"]["subject"].update(E=["x"]), "subject.E"),
        (lambda o: o["certificate"]["issuer"].update(SN=["x"]), "issuer.SN"),
        (
            lambda o: o["certificate"]["subject"].update(INN_LE=[FAKE_PERSONAL_INN]),
            "subject.INN_LE is not 10 digits",
        ),
    ],
)
def test_allowlist_violations_name_what_is_outside(mutate, expected):
    observed = observed_for()
    mutate(observed)
    assert vs.allowlist_violations(observed) == [expected]


# Ten "digits" that str.isdigit accepts but that are not 0-9: Arabic-Indic, superscript,
# fullwidth. The dump guard (^[0-9]{10}$) refuses them, so the verifier must too.
NON_ASCII_DIGITS = [
    "".join(chr(0x0660 + d) for d in (1, 2, 3, 4, 5, 6, 7, 8, 9, 0)),
    "\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u2070",
    "".join(chr(0xFF10 + d) for d in (7, 7, 7, 7, 7, 7, 7, 7, 7, 7)),
    "777777777\u0667",  # one non-ASCII digit is enough
]


@pytest.mark.parametrize("value", NON_ASCII_DIGITS)
def test_an_inn_of_non_ascii_digits_is_outside_the_allowlist(value):
    assert value.isdigit() and len(value) == 10
    observed = observed_for()
    observed["certificate"]["subject"]["INN_LE"] = [value]
    assert vs.allowlist_violations(observed) == ["subject.INN_LE is not 10 digits"]


@pytest.mark.parametrize("value", NON_ASCII_DIGITS)
@pytest.mark.parametrize("oid", [OID_INN, OID_INNLE])
def test_an_inn_of_non_ascii_digits_is_never_read_from_a_certificate(value, oid):
    from asn1crypto import core, x509

    def name(v):
        atv = x509.NameTypeAndValue({"type": oid, "value": core.UTF8String(v)})
        rdns = x509.RDNSequence([x509.RelativeDistinguishedName([atv])])
        return x509.Name.load(x509.Name(name="", value=rdns).dump())

    assert vs._allowlisted_name(name(value), vs.SUBJECT_ATTRIBUTES) == {}
    assert vs._allowlisted_name(name(FAKE_LEGAL_INN), vs.SUBJECT_ATTRIBUTES) == {
        "INN_LE": [FAKE_LEGAL_INN]
    }


def _signature_with_key(monkeypatch, payload: bytes) -> bytes:
    """A synthetic signature whose certificate's public key BIT STRING holds ``payload``."""
    from asn1crypto import core, keys

    def spki():
        parameters = vs._GostKeyParameters(
            {"public_key_param_set": synth.PARAM_SET, "digest_param_set": vs.OID_STREEBOG_256}
        )
        info = vs._SubjectPublicKeyInfo(
            {
                "algorithm": {
                    "algorithm": vs.OID_GOST_2012_256_KEY,
                    "parameters": core.Any.load(parameters.dump()),
                },
                "public_key": synth._bit_string(payload),
            }
        )
        return keys.PublicKeyInfo.load(info.dump())

    monkeypatch.setattr(synth, "_spki", spki)
    return synth.make_signature(PDF)


def _octet_string(data: bytes) -> bytes:
    from asn1crypto import core

    return core.OctetString(data).dump()


@pytest.mark.parametrize(
    "payload,reason",
    [
        pytest.param(
            lambda key: b"\x04\x7f" + key, "signature_unparseable", id="length-past-the-end"
        ),
        pytest.param(lambda key: b"\x04\x40" + key[:10], "signature_unparseable", id="truncated"),
        pytest.param(lambda key: b"\x05\x00", "signature_unparseable", id="null-not-octets"),
        pytest.param(lambda key: b"", "signature_unparseable", id="empty"),
        pytest.param(lambda key: _octet_string(key[:63]), "public_key_unsupported", id="63-bytes"),
        pytest.param(lambda key: _octet_string(key + b"\0"), "public_key_unsupported", id="65"),
    ],
)
def test_a_broken_public_key_is_not_measured_not_an_exception(monkeypatch, payload, reason):
    sig = _signature_with_key(monkeypatch, payload(synth.public_key_le()))
    result = vs.verify_detached(PDF, sig)
    assert (result.content_bound, result.reason) == ("not_measured", reason)
    assert result.signer_authority == "observed"  # the certificate itself was read
    assert result.signature_valid is None
    assert_schema_shape(result)


def test_the_unbroken_key_payload_is_content_bound(monkeypatch):
    sig = _signature_with_key(monkeypatch, _octet_string(synth.public_key_le()))
    assert vs.verify_detached(PDF, sig).content_bound == "content_bound"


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
@pytest.mark.parametrize("name", list(ENCODINGS.values()))
def test_tampered_content_is_not_bound(name, tamper):
    result = vs.verify_detached(tamper(PDF), fixture(name))
    assert result.content_bound == "not_bound"
    assert result.reason == "message_digest_mismatch"
    assert result.message_digest_match is False
    assert result.signature_valid is True  # the signature itself is intact
    assert_schema_shape(result)


def _der_with_flipped(locate) -> bytes:
    der, _ = vs.normalise_signature(fixture(ENCODINGS["der"]))
    needle = locate(der)
    index = der.find(needle)
    assert index > 0 and der.find(needle, index + 1) == -1
    return _flip(der, index + len(needle) // 2)


def test_tampered_signature_value_is_not_bound():
    from asn1crypto import cms

    def signature_value(der):
        return cms.ContentInfo.load(der)["content"]["signer_infos"][0]["signature"].native

    result = vs.verify_detached(PDF, _der_with_flipped(signature_value))
    assert result.content_bound == "not_bound"
    assert result.reason == "signature_invalid"
    assert result.message_digest_match is True
    assert result.signature_valid is False
    assert_schema_shape(result)


def test_tampered_signed_attribute_is_not_bound():
    """A changed signingTime keeps the digest but breaks the signature over the attributes."""
    result = vs.verify_detached(PDF, _der_with_flipped(lambda der: b"260203040506Z"))
    assert result.content_bound == "not_bound"
    assert result.reason == "signature_invalid"
    assert result.signer_observed["signing_time"] != "2026-02-03T04:05:06Z"


def test_a_digest_signed_for_other_content_is_not_bound():
    sig = synth.make_signature(PDF, message_digest=vs.streebog256(b"other content"))
    result = vs.verify_detached(PDF, sig)
    assert (result.content_bound, result.reason) == ("not_bound", "message_digest_mismatch")
    assert result.signature_valid is True


# ---------------------------------------------------------------------------
# not_measured
# ---------------------------------------------------------------------------


def test_gost_r_34_11_94_is_not_measured_not_failed():
    result = vs.verify_detached(PDF, fixture(GOST94))
    assert result.content_bound == "not_measured"
    assert result.reason == "digest_algorithm_unsupported"
    assert "GOST R 34.11-94" in result.detail
    assert result.digest_algorithm == vs.OID_GOST_R_34_11_94
    assert result.message_digest_match is None and result.signature_valid is None
    # The certificate is still read: the signer is observed even though the check is not.
    assert result.signer_authority == "observed"
    assert result.signer_observed["source_encoding"] == "pem"
    assert_schema_shape(result)


def test_gost_r_34_11_94_needs_no_content_digest():
    """The sampler hashes a PDF with Streebog only when the signature can use it."""
    parsed = vs.parse_signature(fixture(GOST94))
    assert parsed.content_digest_name is None
    assert vs.check_parsed(parsed, None).content_bound == "not_measured"


@pytest.mark.parametrize("oid", ["1.2.643.7.1.1.2.3", "2.16.840.1.101.3.4.2.1"])
def test_other_digest_algorithms_are_not_measured(oid):
    """Streebog-512 and SHA-256 are not implemented for these signatures: not measured."""
    result = vs.verify_detached(PDF, synth.make_signature(PDF, digest_oid=oid))
    assert (result.content_bound, result.reason) == (
        "not_measured",
        "digest_algorithm_unsupported",
    )


def _truncations():
    der, _ = vs.normalise_signature(fixture(ENCODINGS["der"]))
    b64 = fixture(ENCODINGS["base64"])
    pem = fixture(ENCODINGS["pem"])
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
    result = vs.verify_detached(PDF, sig)
    assert result.content_bound == "not_measured"
    assert result.reason == "signature_unparseable"
    assert result.signer_authority == "not_measured"
    assert result.signer_observed is None
    assert result.detail
    assert_schema_shape(result)


# ---------------------------------------------------------------------------
# Signature algorithm OIDs, and lengths whose last octet is 0x80 (issue #186)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "oid,status,reason",
    [
        pytest.param(vs.OID_GOST_2012_256_KEY, "content_bound", None, id="2012-256-key"),
        pytest.param(vs.OID_GOST_2012_256_WITH_STREEBOG, "content_bound", None, id="2012-256"),
        pytest.param(
            "1.2.643.7.1.1.1.2", "not_measured", "signature_algorithm_unsupported", id="512-key"
        ),
        pytest.param(
            "1.2.643.7.1.1.3.3", "not_measured", "signature_algorithm_unsupported", id="2012-512"
        ),
        pytest.param("1.2.3.4", "not_measured", "signature_algorithm_unsupported", id="unknown"),
    ],
)
def test_the_signer_info_signature_algorithm_oid(oid, status, reason):
    """The 256-bit key OID and the signature OID both name GOST R 34.10-2012-256 there; the
    512-bit pair (not implemented) and an unknown OID are not measured, with their reason."""
    result = vs.verify_detached(PDF, synth.make_signature(PDF, signature_oid=oid))
    assert (result.content_bound, result.reason) == (status, reason)
    assert result.signer_observed["signature_algorithm"] == oid  # recorded as carried
    assert_schema_shape(result)


# asn1crypto 1.5.1 takes a header whose last octet is 0x80 for an indefinite length, even
# when it ends a definite one such as 0x0180, and then re-encodes the value. The two real
# signatures of issue #186 carry a signer certificate 0x0980 bytes long. asn1crypto cannot
# build such a signature either (its dump() fails the same way), so the tests build a normal
# one and splice the element in, re-writing the lengths around it.


def _ends_in_0x80(der: bytes) -> bool:
    """A two-octet definite length whose last octet is 0x80, such as 30 82 01 80."""
    return der[1] == 0x82 and der[3] == 0x80


def _splice(der: bytes, replace: dict[bytes, bytes]) -> bytes:
    """``der`` with each element listed in ``replace`` swapped, enclosing lengths re-written."""
    from asn1crypto import parser

    out, offset = bytearray(), 0
    while offset < len(der):
        class_, method, tag, header, contents, trailer = parser.parse(der[offset:])
        element = der[offset : offset + len(header) + len(contents) + len(trailer)]
        offset += len(element)
        if element in replace:
            out += replace[element]
        elif method:
            out += parser.emit(class_, method, tag, _splice(contents, replace))
        else:
            out += element
    return bytes(out)


def _padded_certificate_der(offset: int = 0) -> bytes:
    """DER of the test certificate with a padding OU in its subject (its issuer stays the
    plain subject, so the signer identifier still matches), its length ending in 0x80 plus
    ``offset``. Only the first dump() of a new object works: asn1crypto re-encodes later."""

    def der(size: int) -> bytes:
        cert = synth.make_certificate((("2.5.4.11", "p" * size),), issuer=synth.SUBJECT)
        return cert.dump()

    size, encoded = 1, der(1)
    for _ in range(5):  # the length grows with the padding, a header octet at times
        if _ends_in_0x80(encoded):
            return der(size + offset) if offset else encoded
        length = int.from_bytes(encoded[2:4], "big")
        size += (0x80 - length) % 0x100 or 0x100
        encoded = der(size)
    raise AssertionError("no padding gives a length ending in 0x80")


@pytest.mark.parametrize("offset", [0, -1, 1], ids=["0x80", "0x7f", "0x81"])
def test_a_certificate_whose_length_ends_in_0x80_is_read_and_content_bound(offset):
    """Regression (issue #186): such a certificate was re-encoded to hash it, which raised
    KeyError '1.2.643.7.1.1.1.1' on its GOST key: signature_unparseable. 0x7f and 0x81 are
    the neighbouring lengths, which never failed."""
    cert = _padded_certificate_der(offset)
    assert _ends_in_0x80(cert) == (offset == 0)
    sig = _splice(synth.make_signature(PDF), {synth.make_certificate().dump(): cert})
    assert cert in sig
    result = vs.verify_detached(PDF, sig)
    assert (result.content_bound, result.reason) == ("content_bound", None)
    assert result.signer_authority == "observed"
    observed = result.signer_observed["certificate"]
    assert observed["cert_sha256"] == hashlib.sha256(cert).hexdigest()  # the bytes carried
    assert observed["public_key_algorithm"] == vs.OID_GOST_2012_256_KEY
    assert "p" * 10 in observed["subject"]["OU"][-1]  # the padded certificate was read
    assert_schema_shape(result)


def _key_info(payload: bytes) -> bytes:
    """DER of a GOST 2012-256 SubjectPublicKeyInfo whose BIT STRING holds ``payload``."""
    from asn1crypto import core

    parameters = vs._GostKeyParameters(
        {"public_key_param_set": synth.PARAM_SET, "digest_param_set": vs.OID_STREEBOG_256}
    )
    return vs._SubjectPublicKeyInfo(
        {
            "algorithm": {
                "algorithm": vs.OID_GOST_2012_256_KEY,
                "parameters": core.Any.load(parameters.dump()),
            },
            "public_key": synth._bit_string(payload),
        }
    ).dump()


def test_a_key_info_whose_length_ends_in_0x80_is_not_measured_not_unparseable():
    """The certificate's SubjectPublicKeyInfo was re-encoded the same way when it is 128
    bytes long (30 81 80); here a key of the wrong size makes it so."""
    key = synth.public_key_le()
    extra = next(n for n in range(1, 64) if _key_info(_octet_string(key + bytes(n)))[2] == 0x80)
    spki = _key_info(_octet_string(key + bytes(extra)))
    assert spki[:3] == bytes([0x30, 0x81, 0x80])
    sig = _splice(synth.make_signature(PDF), {_key_info(_octet_string(key)): spki})
    assert spki in sig
    result = vs.verify_detached(PDF, sig)
    assert (result.content_bound, result.reason) == ("not_measured", "public_key_unsupported")
    assert result.signer_authority == "observed"
    assert_schema_shape(result)


def _unsorted_attributes(padding: int) -> list:
    """A padding attribute (example OID arc 2.999) first: a SET OF in DER would put it last."""
    from asn1crypto import cms, core

    pad = core.Any.load(core.OctetString(b"p" * padding).dump())
    return [
        cms.CMSAttribute({"type": "2.999.1", "values": [pad]}),
        cms.CMSAttribute({"type": "content_type", "values": ["data"]}),
        cms.CMSAttribute(
            {"type": "signing_time", "values": [cms.Time({"utc_time": synth.SIGNING_TIME})]}
        ),
        cms.CMSAttribute({"type": "message_digest", "values": [vs.streebog256(PDF)]}),
    ]


def _signature_with_attributes(attributes) -> tuple[bytes, bytes]:
    """A synthetic signature whose signed attributes are ``attributes`` in this order, a SET
    OF left unsorted as a signer may write it, signed with the test key; and the signed SET."""
    from asn1crypto import cms, parser

    plain = synth.make_signature(PDF)
    signer = cms.ContentInfo.load(plain)["content"]["signer_infos"][0]
    body = b"".join(a.dump() for a in attributes)
    signed = parser.emit(0, 1, 17, body)  # SET OF, as hashed and signed
    replace = {
        vs._encoded(signer["signed_attrs"]): parser.emit(2, 1, 0, body),  # [0] IMPLICIT
        vs._encoded(signer["signature"]): parser.emit(0, 0, 4, synth._sign(signed)),
    }
    return _splice(plain, replace), signed


@pytest.mark.parametrize("offset", [0, -1], ids=["0x80", "0x7f"])
def test_unsorted_signed_attributes_whose_length_ends_in_0x80_are_checked_as_carried(offset):
    """The signed attributes were re-encoded too, and re-encoding sorts a SET OF: the digest
    was taken over other bytes than the signed ones, a false not_bound."""
    from asn1crypto import parser

    def signed_set(n: int) -> bytes:
        return parser.emit(0, 1, 17, b"".join(a.dump() for a in _unsorted_attributes(n)))

    padding = next(n for n in range(100, 600) if _ends_in_0x80(signed_set(n)))
    sig, signed = _signature_with_attributes(_unsorted_attributes(padding + offset))
    assert _ends_in_0x80(signed) == (offset == 0)
    result = vs.verify_detached(PDF, sig)
    assert (result.content_bound, result.reason) == ("content_bound", None)
    assert result.signature_valid is True and result.message_digest_match is True
    assert result.signer_observed["signed_attributes"][0] == "2.999.1"  # order as carried
    assert_schema_shape(result)


def test_asn1crypto_still_re_encodes_a_length_ending_in_0x80():
    """Documents the library behaviour _encoded exists for; if this fails, revisit it."""
    from asn1crypto import x509

    der = _padded_certificate_der()
    with pytest.raises(KeyError, match=re.escape(vs.OID_GOST_2012_256_KEY)):
        x509.Certificate.load(der).dump()
    assert vs._encoded(x509.Certificate.load(der)) == der
    plain = synth.make_certificate().dump()
    assert vs._encoded(x509.Certificate.load(plain)) == plain == x509.Certificate.load(plain).dump()


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name,status,code", [(ENCODINGS["base64"], "content_bound", 0), (GOST94, "not_measured", 3)]
)
def test_cli_prints_json_with_the_verifier_version(name, status, code, capsysbinary):
    exit_code = vs.main([str(FIXTURES / "synthetic.pdf"), str(FIXTURES / name)])
    printed = json.loads(capsysbinary.readouterr().out.decode("utf-8"))
    assert exit_code == code
    assert printed["content_bound"] == status
    assert printed["verifier"] == "law7.verify_sig@0.1.1"
    assert printed["chain_validation"] == "not_performed"


def test_cli_not_bound_exit_code(tmp_path, capsysbinary):
    (tmp_path / "a.pdf").write_bytes(_flip(PDF, 10))
    (tmp_path / "a.sig").write_bytes(fixture(ENCODINGS["der"]))
    assert vs.main([str(tmp_path / "a.pdf"), str(tmp_path / "a.sig")]) == 1
    assert json.loads(capsysbinary.readouterr().out)["reason"] == "message_digest_mismatch"


def test_cli_missing_file_is_a_usage_error(tmp_path):
    with pytest.raises(SystemExit) as exc:
        vs.main([str(tmp_path / "missing.pdf"), str(FIXTURES / ENCODINGS["der"])])
    assert exc.value.code == 2
