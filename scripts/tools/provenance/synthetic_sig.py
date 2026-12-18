#!/usr/bin/env python
"""Synthetic detached GOST signatures for offline tests (issue #104).

Real signatures from publication.pravo.gov.ru carry the signing official's certificate, with
personal identifiers (SNILS, a personal INN, e-mail) that must not go into git (AGENTS.md,
"Personal data in official artifacts"). The tests therefore use signatures made here: a fixed
test key on the curve the portal uses (GOST R 34.10-2012, 256 bits, CryptoPro-XchA parameter
set), a self-signed certificate whose subject is obviously fake (O=Test Organisation,
CN=Test Signer) and holds no SNILS, INN or e-mail attribute, and CAdES-BES SignedData without
encapsulated content, like the portal's. The key is derived from a public string: it signs
nothing but test data.

Everything is deterministic (fixed key, fixed times, a per-signature nonce derived from the
signed bytes), so the committed fixtures can be rebuilt byte for byte::

    python scripts/tools/provenance/synthetic_sig.py --out scripts/test/fixtures/synthetic

The byte conventions mirror what verify_sig.py checks, which an opt-in test confirms against
real portal pairs (scripts/test/tools/test_verify_sig_live_portal.py): the public key is
LE(x) || LE(y) in an OCTET STRING, the signature value is s || r, and the digest is read as a
little-endian integer (RFC 4491, RFC 7091).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path

from asn1crypto import cms, core, keys, x509
from gostcrypto import gostsignature

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import verify_sig as vs  # noqa: E402

CURVE = gostsignature.CURVES_R_1323565_1_024_2019["id-tc26-gost-3410-2012-256-paramSetB"]
PARAM_SET = "1.2.643.2.2.36.0"  # CryptoPro-XchA, the set the portal's signers use
KEY_SEED = b"law7 synthetic GOST R 34.10-2012 test key - public, signs only test data"
SIGNING_TIME = datetime(2026, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
NOT_BEFORE = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
NOT_AFTER = datetime(2036, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
SERIAL = 0x1A7

SUBJECT = (
    ("2.5.4.6", "RU"),
    ("2.5.4.8", "Test Region"),
    ("2.5.4.7", "Testville"),
    ("2.5.4.10", "Test Organisation"),
    ("2.5.4.11", "Synthetic Fixtures"),
    ("2.5.4.3", "Test Signer"),
)

SYNTHETIC_PDF = (
    b"%PDF-1.4\n"
    b"% law7 synthetic test document: not an official act, signed with a public test key\n"
    b"1 0 obj << /Type /Catalog >> endobj\n"
    b"trailer << /Root 1 0 R >>\n"
    b"%%EOF\n"
)


def _engine():
    return gostsignature.new(gostsignature.MODE_256, CURVE)


def private_key() -> bytes:
    q = CURVE["q"]
    value = int.from_bytes(hashlib.sha256(KEY_SEED).digest(), "big") % (q - 1) + 1
    return value.to_bytes(32, "big")


def public_key_le() -> bytes:
    """LE(x) || LE(y), as the certificate carries it."""
    xy = bytes(_engine().public_key_generate(bytearray(private_key())))
    return xy[:32][::-1] + xy[32:][::-1]


def _sign(message: bytes) -> bytes:
    """GOST R 34.10-2012 over Streebog-256(message), returned as s || r (RFC 4491)."""
    digest = vs.streebog256(message)
    q = CURVE["q"]
    nonce = int.from_bytes(hashlib.sha256(b"nonce:" + message + KEY_SEED).digest(), "big")
    rand_k = (nonce % (q - 1) + 1).to_bytes(32, "big")
    rs = bytes(_engine().sign(bytearray(private_key()), bytearray(digest[::-1]), bytearray(rand_k)))
    return rs[32:] + rs[:32]


def _name(attributes) -> x509.Name:
    rdns = []
    for oid, value in attributes:
        if oid == "2.5.4.6":
            typed = core.PrintableString(value)
        elif oid == "1.2.840.113549.1.9.1":
            typed = x509.EmailAddress(value)
        elif value.isdigit():
            typed = core.NumericString(value)
        else:
            typed = core.UTF8String(value)
        atv = x509.NameTypeAndValue({"type": oid, "value": typed})
        rdns.append(x509.RelativeDistinguishedName([atv]))
    return x509.Name(name="", value=x509.RDNSequence(rdns))


def _bit_string(payload: bytes) -> core.BitString:
    """A BIT STRING with no unused bits around ``payload`` (short form length)."""
    assert len(payload) < 127
    return core.BitString.load(bytes([0x03, len(payload) + 1, 0x00]) + payload)


def _spki() -> keys.PublicKeyInfo:
    parameters = vs._GostKeyParameters(
        {"public_key_param_set": PARAM_SET, "digest_param_set": vs.OID_STREEBOG_256}
    )
    spki = vs._SubjectPublicKeyInfo(
        {
            "algorithm": {
                "algorithm": vs.OID_GOST_2012_256_KEY,
                "parameters": core.Any.load(parameters.dump()),
            },
            "public_key": _bit_string(core.OctetString(public_key_le()).dump()),
        }
    )
    return keys.PublicKeyInfo.load(spki.dump())


def make_certificate(extra_subject=(), issuer=None) -> x509.Certificate:
    """The test certificate; ``extra_subject`` adds (oid, value) attributes to its subject.

    Self-signed unless ``issuer`` gives the issuer's (oid, value) attributes (it is still
    signed with the test key). The committed fixtures use neither. Tests add fake SNILS, INN
    and e-mail attributes in memory to show that verify_sig.py never stores them.
    """
    name = _name(SUBJECT + tuple(extra_subject))
    issuer_name = _name(tuple(issuer)) if issuer is not None else name
    algorithm = {"algorithm": "1.2.643.7.1.1.3.2"}
    tbs = x509.TbsCertificate(
        {
            "version": "v3",
            "serial_number": SERIAL,
            "signature": algorithm,
            "issuer": issuer_name,
            "validity": {
                "not_before": x509.Time({"utc_time": NOT_BEFORE}),
                "not_after": x509.Time({"utc_time": NOT_AFTER}),
            },
            "subject": name,
            "subject_public_key_info": _spki(),
        }
    )
    signature = _sign(tbs.dump())
    return x509.Certificate(
        {
            "tbs_certificate": tbs,
            "signature_algorithm": algorithm,
            "signature_value": signature,
        }
    )


def make_signature(
    content: bytes,
    *,
    certificate: x509.Certificate | None = None,
    digest_oid: str = vs.OID_STREEBOG_256,
    message_digest: bytes | None = None,
    signature_oid: str = vs.OID_GOST_2012_256_KEY,
) -> bytes:
    """DER of a detached CAdES-BES SignedData over ``content``.

    ``digest_oid`` other than Streebog-256 only declares that algorithm (for the
    not_measured case): the messageDigest is still a Streebog-256 unless given. Likewise
    ``signature_oid`` only names the SignerInfo signature algorithm: the value is always
    GOST R 34.10-2012 with the 256-bit test key. The default is the key OID, as the portal's
    files carry it.
    """
    cert = certificate or make_certificate()
    digest = message_digest if message_digest is not None else vs.streebog256(content)
    cert_hash = hashlib.sha256(cert.dump()).digest()  # placeholder ESSCertIDv2 payload
    attrs = cms.CMSAttributes(
        [
            cms.CMSAttribute({"type": "content_type", "values": ["data"]}),
            cms.CMSAttribute(
                {"type": "signing_time", "values": [cms.Time({"utc_time": SIGNING_TIME})]}
            ),
            cms.CMSAttribute({"type": "message_digest", "values": [digest]}),
            cms.CMSAttribute(
                {
                    "type": vs.OID_SIGNING_CERTIFICATE_V2,
                    "values": [core.Any.load(core.OctetString(cert_hash).dump())],
                }
            ),
        ]
    )
    signature = _sign(attrs.dump())
    signer = cms.SignerInfo(
        {
            "version": "v1",
            "sid": cms.SignerIdentifier(
                {
                    "issuer_and_serial_number": cms.IssuerAndSerialNumber(
                        {"issuer": cert.issuer, "serial_number": cert.serial_number}
                    )
                }
            ),
            "digest_algorithm": {"algorithm": digest_oid},
            "signed_attrs": attrs,
            "signature_algorithm": {"algorithm": signature_oid},
            "signature": signature,
        }
    )
    signed = cms.SignedData(
        {
            "version": "v1",
            "digest_algorithms": [{"algorithm": digest_oid}],
            "encap_content_info": {"content_type": "data"},
            "certificates": [cert],
            "signer_infos": [signer],
        }
    )
    return cms.ContentInfo({"content_type": "signed_data", "content": signed}).dump()


def encode(der: bytes, encoding: str) -> bytes:
    """``der`` as DER, bare base64 (one line) or the portal's PEM (spaced dashes, CRLF)."""
    if encoding == "der":
        return der
    b64 = base64.b64encode(der)
    if encoding == "base64":
        return b64
    if encoding == "pem":
        lines = [b64[i : i + 64] for i in range(0, len(b64), 64)]
        return b"\r\n".join(
            [b"----- BEGIN PKCS7 SIGNED -----", *lines, b"----- END PKCS7 SIGNED -----", b""]
        )
    raise ValueError(f"unknown encoding {encoding!r}")


def fixtures() -> dict[str, bytes]:
    """Every committed fixture file, by name."""
    der = make_signature(SYNTHETIC_PDF)
    gost94 = make_signature(SYNTHETIC_PDF, digest_oid=vs.OID_GOST_R_34_11_94)
    return {
        "synthetic.pdf": SYNTHETIC_PDF,
        "synthetic.der.sig": encode(der, "der"),
        "synthetic.base64.sig": encode(der, "base64"),
        "synthetic.pem.sig": encode(der, "pem"),
        "synthetic-gost94.pem.sig": encode(gost94, "pem"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the synthetic signature fixtures.")
    parser.add_argument("--out", type=Path, required=True, help="the fixture directory")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in fixtures().items():
        (args.out / name).write_bytes(data)
        print(f"{hashlib.sha256(data).hexdigest()}  {len(data):6d}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
