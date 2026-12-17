"""Canonical bytes rule for derived text (docs/SCOPE.md, "Official bytes and derived text").

Applies to text we derive from an official artefact, never to the artefact itself:
official bytes are hashed exactly as received. The rule's identifier is recorded next
to every derived hash, so a later change to the rule cannot silently invalidate old ones.
"""

import hashlib

CANONICAL_BYTES_RULE = "lf-utf8-nobom-v1"

_BOM = "\ufeff"


def canonical_bytes(text: str | bytes) -> bytes:
    """Return ``text`` as UTF-8 without a leading BOM, with CRLF and lone CR turned into LF.

    Bytes input must be UTF-8 (a leading UTF-8 BOM is allowed); anything else raises
    ``UnicodeDecodeError`` rather than being guessed. Nothing else is changed: no Unicode
    normalisation, no whitespace trimming, no trailing newline added or removed.
    """
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    if text.startswith(_BOM):
        text = text[len(_BOM) :]
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def canonical_sha256(text: str | bytes) -> str:
    """sha256 hex digest of ``canonical_bytes(text)`` under ``CANONICAL_BYTES_RULE``."""
    return hashlib.sha256(canonical_bytes(text)).hexdigest()
