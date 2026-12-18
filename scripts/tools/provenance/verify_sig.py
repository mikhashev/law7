#!/usr/bin/env python
"""Check a detached CAdES-BES signature (GOST) over the bytes of an official artifact.

publication.pravo.gov.ru serves ``GET /file/sig?eoNumber=...`` next to ``GET /file/pdf?...``:
a CMS SignedData without encapsulated content whose signed attributes carry the Streebog-256
(GOST R 34.11-2012) digest of the PDF bytes, signed with GOST R 34.10-2012 (256-bit key). This
module checks such a pair in pure Python (``asn1crypto`` for the ASN.1, ``gostcrypto`` for the
GOST algorithms; no CryptoPro) and reports the four properties of a signature check separately,
as defined in docs/SCOPE.md section 1.4:

* ``content_bound``: ``content_bound`` when the ``messageDigest`` signed attribute equals the
  Streebog-256 of the content bytes AND the signature over the signed attributes verifies with
  the public key of the signer certificate carried in the signature; ``not_bound`` when the
  verifier computed a check and it failed; ``not_measured`` when it could not compute the answer
  (unsupported algorithm such as GOST R 34.11-94, an unparseable signature, ...), which is not
  a failure. ``reason`` says which.
* ``chain_validation``: always ``not_performed`` (no chain or revocation check exists yet).
* ``signer_authority``: ``observed`` when the signer certificate was found and read. Only the
  allowlisted fields (organisation, unit, OGRN, a 10-digit legal-entity INN, region, locality,
  country, the issuer, serial, validity, algorithms, certificate sha256) are copied into
  ``signer_observed``, never judged; names, SNILS, a personal INN, e-mail and every other
  attribute are dropped while the certificate is read. Otherwise ``not_measured``.
* ``verifier``: ``verifier_id@verifier_version`` of this module, printed with every result.

The ``.sig`` arrives in three encodings, all normalised here: DER, bare base64, and PEM with a
non-standard ``----- BEGIN PKCS7 SIGNED -----`` header (spaces inside the dashes).

Command line (prints one JSON object; the content file is read in chunks, never whole)::

    python scripts/tools/provenance/verify_sig.py <content.pdf> <signature.sig>

Exit status: 0 content_bound, 1 not_bound, 3 not_measured, 2 usage error.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from asn1crypto import cms, core, parser
from gostcrypto import gosthash, gostsignature

VERIFIER_ID = "law7.verify_sig"
VERIFIER_VERSION = "0.1.1"
VERIFIER = f"{VERIFIER_ID}@{VERIFIER_VERSION}"

CONTENT_BOUND = "content_bound"
NOT_BOUND = "not_bound"
NOT_MEASURED = "not_measured"
CHAIN_NOT_PERFORMED = "not_performed"
OBSERVED = "observed"

# Reasons, one per way a check ends short of content_bound (docs/SCOPE.md section 1.4).
REASON_NOT_SERVED = "signature_not_served"  # not_measured: the source answered 404
REASON_DIGEST_MISMATCH = "message_digest_mismatch"  # not_bound
REASON_SIGNATURE_INVALID = "signature_invalid"  # not_bound
REASON_UNPARSEABLE = "signature_unparseable"  # not_measured
REASON_NOT_SIGNED_DATA = "not_signed_data"
REASON_SIGNER_COUNT = "signer_count_unsupported"
REASON_NO_SIGNED_ATTRS = "signed_attributes_absent"
REASON_NO_MESSAGE_DIGEST = "message_digest_absent"
REASON_DIGEST_ALGORITHM = "digest_algorithm_unsupported"
REASON_SIGNATURE_ALGORITHM = "signature_algorithm_unsupported"
REASON_CERT_NOT_FOUND = "signer_certificate_not_found"
REASON_PUBLIC_KEY = "public_key_unsupported"

OID_STREEBOG_256 = "1.2.643.7.1.1.2.2"
OID_GOST_R_34_11_94 = "1.2.643.2.2.9"
OID_GOST_2012_256_KEY = "1.2.643.7.1.1.1.1"
OID_GOST_2012_256_WITH_STREEBOG = "1.2.643.7.1.1.3.2"
OID_MESSAGE_DIGEST = "1.2.840.113549.1.9.4"
OID_SIGNING_TIME = "1.2.840.113549.1.9.5"
OID_SIGNING_CERTIFICATE_V2 = "1.2.840.113549.1.9.16.2.47"

DIGEST_ALGORITHM_NAMES = {
    OID_STREEBOG_256: "GOST R 34.11-2012 (Streebog-256)",
    "1.2.643.7.1.1.2.3": "GOST R 34.11-2012 (Streebog-512)",
    OID_GOST_R_34_11_94: "GOST R 34.11-94",
}

# Signature algorithm identifiers accepted in a SignerInfo for a 256-bit GOST R 34.10-2012 key:
# the signature algorithm proper and, as the portal's files carry, the public key algorithm.
SUPPORTED_SIGNATURE_ALGORITHMS = {OID_GOST_2012_256_KEY, OID_GOST_2012_256_WITH_STREEBOG}

# Public key parameter sets of a 256-bit GOST R 34.10-2012 key -> gostcrypto curve name. The
# CryptoPro sets of RFC 4357 are the same curves as the TC 26 sets (R 1323565.1.024-2019).
CURVE_BY_PARAM_SET = {
    "1.2.643.7.1.2.1.1.1": "id-tc26-gost-3410-2012-256-paramSetA",
    "1.2.643.7.1.2.1.1.2": "id-tc26-gost-3410-2012-256-paramSetB",
    "1.2.643.7.1.2.1.1.3": "id-tc26-gost-3410-2012-256-paramSetC",
    "1.2.643.7.1.2.1.1.4": "id-tc26-gost-3410-2012-256-paramSetD",
    "1.2.643.2.2.35.1": "id-tc26-gost-3410-2012-256-paramSetB",  # CryptoPro-A
    "1.2.643.2.2.35.2": "id-tc26-gost-3410-2012-256-paramSetC",  # CryptoPro-B
    "1.2.643.2.2.35.3": "id-tc26-gost-3410-2012-256-paramSetD",  # CryptoPro-C
    "1.2.643.2.2.36.0": "id-tc26-gost-3410-2012-256-paramSetB",  # CryptoPro-XchA
    "1.2.643.2.2.36.1": "id-tc26-gost-3410-2012-256-paramSetD",  # CryptoPro-XchB
}

_STREEBOG_BLOCK = 64


def _items(value) -> list:
    """The elements of an optional SET OF / SEQUENCE OF; an absent one (Void) has none."""
    if value is None or isinstance(value, core.Void):
        return []
    return list(value)


CHUNK_SIZE = 1 << 16


class Streebog256:
    """Incremental Streebog-256 (GOST R 34.11-2012) that accepts chunks of any size.

    ``gostcrypto`` 1.2.5 returns a wrong digest when ``update`` is called with a chunk whose
    length is not a multiple of 64 bytes and more data follows (measured 2026-12-17; see the
    regression test). This wrapper feeds it whole 64-byte blocks only and the remainder last.
    """

    name = "streebog256"

    def __init__(self, data: bytes = b"") -> None:
        self._hash = gosthash.new("streebog256")
        self._pending = b""
        self._final: bytes | None = None
        if data:
            self.update(data)

    def update(self, data: bytes) -> None:
        if self._final is not None:
            raise ValueError("digest() already called")
        buffer = self._pending + bytes(data)
        cut = len(buffer) - len(buffer) % _STREEBOG_BLOCK
        if cut:
            self._hash.update(buffer[:cut])
        self._pending = buffer[cut:]

    def digest(self) -> bytes:
        if self._final is None:
            if self._pending:
                self._hash.update(self._pending)
                self._pending = b""
            self._final = bytes(self._hash.digest())
        return self._final

    def hexdigest(self) -> str:
        return self.digest().hex()


def streebog256(data: bytes) -> bytes:
    """Streebog-256 of ``data`` in one call."""
    return Streebog256(data).digest()


# ---------------------------------------------------------------------------
# Encodings
# ---------------------------------------------------------------------------


class SignatureFormatError(ValueError):
    """The bytes are not a signature in any of the three known encodings."""


def normalise_signature(raw: bytes) -> tuple[bytes, str]:
    """Return ``(der, encoding)`` for a ``.sig`` in DER, bare base64 or (non-standard) PEM.

    The encoding is decided by the bytes, never by a file name: a leading ``0x30`` (an ASN.1
    SEQUENCE) is DER, a ``BEGIN`` marker is PEM (any header text, any dashes: the portal writes
    ``----- BEGIN PKCS7 SIGNED -----``), anything else must be base64 throughout. Line breaks
    and other ASCII whitespace inside base64 are ignored; any other stray byte is an error.
    """
    if not raw:
        raise SignatureFormatError("empty signature")
    if raw[:1] == b"\x30":
        return raw, "der"
    stripped = raw.lstrip()
    if stripped.startswith(b"-") and b"BEGIN" in stripped[:80]:
        lines = stripped.splitlines()
        begin = next((i for i, line in enumerate(lines) if b"BEGIN" in line), None)
        end = next((i for i, line in enumerate(lines) if b"END" in line and b"-" in line), None)
        if begin is None or end is None or end <= begin:
            raise SignatureFormatError("PEM armour without a matching END line")
        body, encoding = b"".join(lines[begin + 1 : end]), "pem"
    else:
        body, encoding = raw, "base64"
    compact = b"".join(body.split())
    try:
        der = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SignatureFormatError(f"{encoding} body is not valid base64: {exc}") from exc
    if der[:1] != b"\x30":
        raise SignatureFormatError(f"{encoding} body does not decode to an ASN.1 SEQUENCE")
    return der, encoding


# ---------------------------------------------------------------------------
# ASN.1 helpers for what asn1crypto does not model (GOST public keys)
# ---------------------------------------------------------------------------


class _AlgorithmIdentifier(core.Sequence):
    _fields = [
        ("algorithm", core.ObjectIdentifier),
        ("parameters", core.Any, {"optional": True}),
    ]


class _GostKeyParameters(core.Sequence):
    _fields = [
        ("public_key_param_set", core.ObjectIdentifier),
        ("digest_param_set", core.ObjectIdentifier, {"optional": True}),
        ("encryption_param_set", core.ObjectIdentifier, {"optional": True}),
    ]


class _SubjectPublicKeyInfo(core.Sequence):
    _fields = [("algorithm", _AlgorithmIdentifier), ("public_key", core.BitString)]


def _encoded(value) -> bytes:
    """The bytes of a parsed value as the signature carries them, without ``dump()``.

    asn1crypto 1.5.1 ``dump()`` takes a header whose last octet is 0x80 for an indefinite
    length, even when that octet ends a definite length such as 0x0980, and then re-encodes
    the value instead of returning its bytes (issue #186). For a certificate the re-encoding
    parses its SubjectPublicKeyInfo with asn1crypto's own key types, which have no GOST
    entry: ``KeyError: '1.2.643.7.1.1.1.1'`` (the GOST R 34.10-2012 256-bit key). For signed
    attributes it sorts the SET OF, which can change the signed bytes. Here the header of an
    untagged or implicitly tagged value is rebuilt from its tag and the length of its
    contents as parsed; nothing is re-encoded.

    Call it before any ``dump()`` on the same value: once ``dump()`` has re-encoded a value,
    its ``contents`` are the re-encoded bytes, and this returns those instead of the original.
    """
    return parser.emit(value.class_, value.method, value.tag, value.contents)


# ---------------------------------------------------------------------------
# signer_observed: an explicit allowlist (docs/SCOPE.md 1.4)
# ---------------------------------------------------------------------------
# A signer certificate names the official who signed and carries personal identifiers
# (SNILS, a personal INN, e-mail) that the law does not require to be published. Only the
# fields listed here are ever copied out of a certificate; anything not listed is dropped
# while it is read. Add a field here only with a SCOPE.md change and its allowlist test.

SIGNER_OBSERVED_KEYS = (
    "source_encoding",
    "detached",
    "digest_algorithm",
    "signature_algorithm",
    "signed_attributes",
    "signing_time",
    "certificates_in_signature",
    "certificate",
)
CERTIFICATE_KEYS = (
    "subject",
    "issuer",
    "serial_number",
    "not_before",
    "not_after",
    "public_key_algorithm",
    "public_key_param_set",
    "signature_algorithm",
    "cert_sha256",
)
# Subject attributes kept, by OID, with the label stored.
SUBJECT_ATTRIBUTES = {
    "2.5.4.10": "O",
    "2.5.4.11": "OU",
    "1.2.643.100.1": "OGRN",
    "2.5.4.8": "ST",
    "2.5.4.7": "L",
    "2.5.4.6": "C",
}
# The issuer is the certification authority: the same attributes plus its common name.
ISSUER_ATTRIBUTES = {**SUBJECT_ATTRIBUTES, "2.5.4.3": "CN"}
# INN attributes (the INN OID of the Tax Code order and the INNLE OID share their values).
# Kept only as a 10-digit legal-entity INN, told apart by the length of the value: a
# 12-digit value is a person's INN and is never stored, whatever the attribute is called.
INN_ATTRIBUTES = ("1.2.643.3.131.1.1", "1.2.643.100.4")
INN_LE = "INN_LE"
SUBJECT_KEYS = tuple(SUBJECT_ATTRIBUTES.values()) + (INN_LE,)
ISSUER_KEYS = tuple(ISSUER_ATTRIBUTES.values()) + (INN_LE,)


def _ten_ascii_digits(value: Any) -> bool:
    """Exactly ten digits 0-9, as the dump guard's ^[0-9]{10}$: str.isdigit alone also
    accepts other scripts' digits and superscripts."""
    return isinstance(value, str) and len(value) == 10 and value.isascii() and value.isdigit()


def _allowlisted_name(name, allowed: dict[str, str]) -> dict[str, list[str]]:
    """The allowlisted attributes of an X.501 Name, label -> values in certificate order."""
    out: dict[str, list[str]] = {}
    for rdn in name.chosen:
        for attribute in rdn:
            oid = attribute["type"].dotted
            if oid in allowed:
                label = allowed[oid]
            elif oid in INN_ATTRIBUTES:
                label = INN_LE
            else:
                continue  # not on the allowlist: never read further
            value = attribute["value"].native
            if not isinstance(value, str):
                continue
            if label == INN_LE and not _ten_ascii_digits(value):
                continue  # a 12-digit (personal) INN, or anything else, is dropped
            out.setdefault(label, []).append(value)
    return out


def allowlist_violations(observed: dict[str, Any] | None) -> list[str]:
    """Keys of ``observed`` outside the allowlist; empty when it is clean."""
    if observed is None:
        return []
    bad = [f"signer_observed.{k}" for k in observed if k not in SIGNER_OBSERVED_KEYS]
    cert = observed.get("certificate")
    if isinstance(cert, dict):
        bad += [f"certificate.{k}" for k in cert if k not in CERTIFICATE_KEYS]
        for part, keys in (("subject", SUBJECT_KEYS), ("issuer", ISSUER_KEYS)):
            names = cert.get(part)
            if isinstance(names, dict):
                bad += [f"{part}.{k}" for k in names if k not in keys]
                for value in names.get(INN_LE, []):
                    if not _ten_ascii_digits(value):
                        bad.append(f"{part}.{INN_LE} is not 10 digits")
            elif names is not None:
                bad.append(f"certificate.{part} is not an object")
    elif cert is not None:
        bad.append("signer_observed.certificate is not an object")
    return bad


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z")


@dataclass
class _Signer:
    certificate: Any
    spki: _SubjectPublicKeyInfo
    param_set: str | None


def _find_signer_certificate(signed_data, signer_info) -> Any | None:
    sid = signer_info["sid"]
    for choice in _items(signed_data["certificates"]):
        if choice.name != "certificate":
            continue
        cert = choice.chosen
        tbs = cert["tbs_certificate"]
        if sid.name == "issuer_and_serial_number":
            wanted = sid.chosen
            if (
                tbs["serial_number"].native == wanted["serial_number"].native
                and tbs["issuer"] == wanted["issuer"]
            ):
                return cert
        elif sid.name == "subject_key_identifier":
            for extension in _items(tbs["extensions"]):
                if extension["extn_id"].native == "key_identifier" and (
                    extension["extn_value"].parsed.native == sid.chosen.native
                ):
                    return cert
    return None


def _read_signer(cert) -> _Signer:
    tbs = cert["tbs_certificate"]
    spki = _SubjectPublicKeyInfo.load(_encoded(tbs["subject_public_key_info"]))
    param_set = None
    parameters = spki["algorithm"]["parameters"]
    if parameters is not None and parameters.dump()[:1] == b"\x30":
        param_set = _GostKeyParameters.load(parameters.dump())["public_key_param_set"].dotted
    return _Signer(certificate=cert, spki=spki, param_set=param_set)


def _observe(signer: _Signer, signed_data, signer_info, encoding: str) -> dict[str, Any]:
    """The allowlisted signer fields (docs/SCOPE.md 1.4), as read, never judged."""
    cert = signer.certificate
    tbs = cert["tbs_certificate"]
    validity = tbs["validity"]
    signing_time = None
    attribute_oids = []
    for attribute in _items(signer_info["signed_attrs"]):
        attribute_oids.append(attribute["type"].dotted)
        if attribute["type"].dotted == OID_SIGNING_TIME:
            signing_time = _iso(attribute["values"][0].native)
    return {
        "source_encoding": encoding,
        "detached": signed_data["encap_content_info"]["content"].native is None,
        "digest_algorithm": signer_info["digest_algorithm"]["algorithm"].dotted,
        "signature_algorithm": signer_info["signature_algorithm"]["algorithm"].dotted,
        "signed_attributes": attribute_oids,
        "signing_time": signing_time,
        "certificates_in_signature": len(_items(signed_data["certificates"])),
        "certificate": {
            "subject": _allowlisted_name(tbs["subject"], SUBJECT_ATTRIBUTES),
            # A self-issued certificate's issuer is its subject: no CN from it either.
            "issuer": _allowlisted_name(
                tbs["issuer"],
                SUBJECT_ATTRIBUTES if tbs["issuer"] == tbs["subject"] else ISSUER_ATTRIBUTES,
            ),
            "serial_number": format(tbs["serial_number"].native, "x"),
            "not_before": _iso(validity["not_before"].native),
            "not_after": _iso(validity["not_after"].native),
            "public_key_algorithm": signer.spki["algorithm"]["algorithm"].dotted,
            "public_key_param_set": signer.param_set,
            "signature_algorithm": cert["signature_algorithm"]["algorithm"].dotted,
            "cert_sha256": hashlib.sha256(_encoded(cert)).hexdigest(),
        },
    }


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------


@dataclass
class SignatureCheck:
    """The result of one check. ``to_dict`` gives the JSON the command line prints."""

    content_bound: str
    signer_authority: str
    reason: str | None = None
    detail: str | None = None
    source_encoding: str | None = None
    digest_algorithm: str | None = None
    message_digest_match: bool | None = None
    signature_valid: bool | None = None
    signer_observed: dict[str, Any] | None = None
    chain_validation: str = CHAIN_NOT_PERFORMED
    # Read when a result is made, so a test can stand in for a newer verifier version.
    verifier_id: str = field(default_factory=lambda: VERIFIER_ID)
    verifier_version: str = field(default_factory=lambda: VERIFIER_VERSION)
    verifier: str = field(default_factory=lambda: f"{VERIFIER_ID}@{VERIFIER_VERSION}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParsedSignature:
    """A ``.sig`` parsed far enough to know which digest of the content it needs.

    ``content_digest_name`` is ``"streebog256"`` when this verifier can check the signature
    and ``None`` otherwise; then ``failure`` already holds the ``not_measured`` result, so the
    caller need not hash the content at all.
    """

    source_encoding: str | None
    failure: SignatureCheck | None = None
    content_digest_name: str | None = None
    _signed_data: Any = None
    _signer_info: Any = None
    _signer: _Signer | None = None
    _observed: dict[str, Any] | None = None
    _message_digest: bytes | None = None
    _public_key: bytes | None = None


def _not_measured(reason, detail, encoding=None, observed=None, digest_algorithm=None):
    return SignatureCheck(
        content_bound=NOT_MEASURED,
        signer_authority=OBSERVED if observed is not None else NOT_MEASURED,
        reason=reason,
        detail=detail,
        source_encoding=encoding,
        digest_algorithm=digest_algorithm,
        signer_observed=observed,
    )


def parse_signature(raw: bytes) -> ParsedSignature:
    """Parse a detached signature; never raises on bad input (the failure is in the result)."""
    try:
        der, encoding = normalise_signature(raw)
    except SignatureFormatError as exc:
        return ParsedSignature(None, failure=_not_measured(REASON_UNPARSEABLE, str(exc)))
    try:
        info = cms.ContentInfo.load(der, strict=True)
        if info["content_type"].native != "signed_data":
            return ParsedSignature(
                encoding,
                failure=_not_measured(
                    REASON_NOT_SIGNED_DATA, f"content type {info['content_type'].dotted}", encoding
                ),
            )
        signed_data = info["content"]
        signer_infos = list(signed_data["signer_infos"])
        if len(signer_infos) != 1:
            return ParsedSignature(
                encoding,
                failure=_not_measured(
                    REASON_SIGNER_COUNT, f"{len(signer_infos)} signer infos", encoding
                ),
            )
        signer_info = signer_infos[0]
        digest_oid = signer_info["digest_algorithm"]["algorithm"].dotted
        cert = _find_signer_certificate(signed_data, signer_info)
        signer = _read_signer(cert) if cert is not None else None
        observed = (
            _observe(signer, signed_data, signer_info, encoding) if signer is not None else None
        )
        signed_attrs = _items(signer_info["signed_attrs"])
        message_digests = [
            attribute["values"]
            for attribute in signed_attrs
            if attribute["type"].dotted == OID_MESSAGE_DIGEST
        ]
        # Touch the remaining lazily parsed fields now, so a truncated or corrupt structure
        # fails here as unparseable, not later as a wrong answer.
        signature_value = signer_info["signature"].native
        signature_oid = signer_info["signature_algorithm"]["algorithm"].dotted
        message_digest = (
            message_digests[0][0].native
            if len(message_digests) == 1 and len(message_digests[0]) == 1
            else None
        )
    except Exception as exc:  # asn1crypto raises ValueError, TypeError, KeyError, ...
        return ParsedSignature(
            None, failure=_not_measured(REASON_UNPARSEABLE, f"{type(exc).__name__}: {exc}")
        )

    def fail(reason: str, detail: str) -> ParsedSignature:
        return ParsedSignature(
            encoding, failure=_not_measured(reason, detail, encoding, observed, digest_oid)
        )

    if not signed_attrs:
        return fail(REASON_NO_SIGNED_ATTRS, "no signed attributes: the digest is not signed")
    if message_digest is None or not isinstance(message_digest, bytes):
        return fail(REASON_NO_MESSAGE_DIGEST, "no single messageDigest signed attribute")
    if digest_oid != OID_STREEBOG_256:
        name = DIGEST_ALGORITHM_NAMES.get(digest_oid, "unknown")
        return fail(REASON_DIGEST_ALGORITHM, f"digest algorithm {digest_oid} ({name})")
    if signature_oid not in SUPPORTED_SIGNATURE_ALGORITHMS:
        return fail(REASON_SIGNATURE_ALGORITHM, f"signature algorithm {signature_oid}")
    if signer is None:
        return fail(REASON_CERT_NOT_FOUND, "no certificate in the signature matches the signer")
    key_oid = signer.spki["algorithm"]["algorithm"].dotted
    if key_oid != OID_GOST_2012_256_KEY or signer.param_set not in CURVE_BY_PARAM_SET:
        return fail(REASON_PUBLIC_KEY, f"public key {key_oid}, parameter set {signer.param_set}")
    if not isinstance(signature_value, bytes) or len(signature_value) != 64:
        return fail(REASON_SIGNATURE_ALGORITHM, "signature value is not 64 bytes")
    # The key is read here, not in _signature_valid: a broken BIT STRING or OCTET STRING in
    # the certificate is an unparseable signature (not_measured), never an exception.
    try:
        key = core.OctetString.load(signer.spki["public_key"].contents[1:]).native
    except Exception as exc:  # asn1crypto raises ValueError, TypeError, ...
        return fail(REASON_UNPARSEABLE, f"public key: {type(exc).__name__}: {exc}")
    if not isinstance(key, bytes) or len(key) != 64:
        return fail(REASON_PUBLIC_KEY, "public key is not a 64-byte OCTET STRING")
    return ParsedSignature(
        encoding,
        content_digest_name=Streebog256.name,
        _signed_data=signed_data,
        _signer_info=signer_info,
        _signer=signer,
        _observed=observed,
        _message_digest=message_digest,
        _public_key=key,
    )


def _signature_valid(parsed: ParsedSignature) -> bool:
    """GOST R 34.10-2012 over the DER of the signed attributes, RFC 4491 / RFC 7091 byte order.

    What the code does, step by step:

    * the signed attributes are hashed as a SET OF (their first byte, the [0] IMPLICIT tag,
      replaced by 0x31) with Streebog-256;
    * the certificate's key is a 64-byte OCTET STRING holding x then y, each 32 bytes
      little-endian; each half is byte-reversed, giving x || y big-endian for gostcrypto;
    * the 64-byte signature value holds s then r, each 32 bytes big-endian; the two halves are
      swapped (not byte-reversed), giving r || s, the order gostcrypto reads;
    * the digest is byte-reversed, because GOST reads it as a little-endian integer and
      gostcrypto as a big-endian one.

    Checked against real portal signatures (scripts/test/tools/test_verify_sig_live_portal.py)
    and against the synthetic ones, which synthetic_sig.py builds the same way.
    """
    signed_attrs = _encoded(parsed._signer_info["signed_attrs"])
    digest = streebog256(b"\x31" + signed_attrs[1:])
    key = parsed._public_key  # 64 bytes, checked by parse_signature
    public_key = key[:32][::-1] + key[32:][::-1]
    value = parsed._signer_info["signature"].native
    signature = value[32:] + value[:32]
    curve = gostsignature.CURVES_R_1323565_1_024_2019[CURVE_BY_PARAM_SET[parsed._signer.param_set]]
    engine = gostsignature.new(gostsignature.MODE_256, curve)
    try:
        return bool(
            engine.verify(bytearray(public_key), bytearray(digest[::-1]), bytearray(signature))
        )
    except gostsignature.GOSTSignatureError:
        return False


def check_parsed(parsed: ParsedSignature, content_digest: bytes | None) -> SignatureCheck:
    """Finish a check given the content's digest named by ``parsed.content_digest_name``."""
    if parsed.failure is not None:
        return parsed.failure
    if content_digest is None:
        raise ValueError("this signature needs the content digest " + parsed.content_digest_name)
    digest_match = bytes(content_digest) == parsed._message_digest
    signature_valid = _signature_valid(parsed)
    if not digest_match:
        status, reason = NOT_BOUND, REASON_DIGEST_MISMATCH
        detail = "messageDigest differs from the Streebog-256 of the content bytes"
    elif not signature_valid:
        status, reason = NOT_BOUND, REASON_SIGNATURE_INVALID
        detail = "the signature over the signed attributes does not verify"
    else:
        status, reason, detail = CONTENT_BOUND, None, None
    return SignatureCheck(
        content_bound=status,
        signer_authority=OBSERVED,
        reason=reason,
        detail=detail,
        source_encoding=parsed.source_encoding,
        digest_algorithm=OID_STREEBOG_256,
        message_digest_match=digest_match,
        signature_valid=signature_valid,
        signer_observed=parsed._observed,
    )


def verify_detached(content: bytes, signature: bytes) -> SignatureCheck:
    """Check ``signature`` (a ``.sig`` in any of the three encodings) over ``content``."""
    parsed = parse_signature(signature)
    if parsed.failure is not None:
        return parsed.failure
    return check_parsed(parsed, streebog256(content))


def verify_stream(content: BinaryIO, signature: bytes) -> SignatureCheck:
    """As ``verify_detached``, reading the content in chunks (never the whole file in memory)."""
    parsed = parse_signature(signature)
    if parsed.failure is not None:
        return parsed.failure
    hasher = Streebog256()
    for chunk in iter(lambda: content.read(CHUNK_SIZE), b""):
        hasher.update(chunk)
    return check_parsed(parsed, hasher.digest())


EXIT_CODES = {CONTENT_BOUND: 0, NOT_BOUND: 1, NOT_MEASURED: 3}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check a detached GOST CAdES-BES signature over a file; prints JSON.",
        epilog="Exit status: 0 content_bound, 1 not_bound, 3 not_measured, 2 usage error.",
    )
    parser.add_argument("content", type=Path, help="the signed file, e.g. the publication PDF")
    parser.add_argument("signature", type=Path, help="the detached .sig (DER, base64 or PEM)")
    args = parser.parse_args(argv)
    for path in (args.content, args.signature):
        if not path.is_file():
            parser.error(f"not a file: {path}")
    with args.content.open("rb") as content:
        result = verify_stream(content, args.signature.read_bytes())
    # UTF-8 whatever the console code page (the organisation name is usually Cyrillic).
    text = json.dumps(result.to_dict(), ensure_ascii=False, indent=2) + "\n"
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.flush()
    return EXIT_CODES[result.content_bound]


if __name__ == "__main__":
    sys.exit(main())
