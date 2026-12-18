"""Checks that keep private data and malformed messages out of a public repository.

One engine, several entry points (standard library only, Python 3.11+):

    checks.py diff [--staged | FILE | -]          lines a unified diff adds (pre-commit hook)
    checks.py message [--style-warnings] FILE|-   one commit message (commit-msg hook)
    checks.py log [--style-warnings] REVRANGE     every commit message in a git range
    checks.py text [FILE | -]                     any text, e.g. an issue or PR draft

Exit status: 0 nothing refused (warnings may be printed), 1 refused, 2 usage or
setup error. Findings are printed masked, so the output can go to a public log.

Private data, in any entry point: a public IP address in a network context (URL
host, host:port, ip=/host= assignment), an e-mail address outside the allowlist,
an API key, token or private key header, a home path that carries a user name, a
SNILS number with a valid check number, and every term of the local denylist. A
diff is also refused when it adds or changes a signature, certificate or key file
by name ([signature_files] in config.toml), and when its added binary files or the
base64, PEM or hex blocks of its added lines contain the DER encoding of an object
identifier listed under [binary] (certificate attributes that hold a personal
identifier). A diff is refused, too, when a line it adds outside the allowed files
names a host of a commercial copy of legal texts ([sources] in config.toml): legal
data comes from official publications only. Commit messages are checked in addition
for Cyrillic, a bare #N reference and the Conventional Commits header; a long body
and a quoted person only warn. With --style-warnings (CI, a pull request from a fork)
those style rules warn too, and only private data refuses (see STYLE_RULES).

Everything specific to a project lives in config.toml next to this file (or the
file given with --config); this module holds no project names or values.
Deliberate exception for a commit: git commit --no-verify.

Other tools reuse the engine instead of copying it: load_config() and
load_denylist() build a Context, and scan_text(), scan_diff() and check_message()
take it. A check that needs more patterns passes its own detectors (functions
`(line, context) -> [(kind, value)]`) next to DETECTORS.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import enum
import fnmatch
import functools
import ipaddress
import os
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Sequence

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / "config.toml"


# --------------------------------------------------------------------------- config


@dataclass(frozen=True)
class Config:
    """Project settings; see config.toml for the meaning of each field."""

    email_allow: frozenset[str] = frozenset()
    email_allow_domains: frozenset[str] = frozenset()
    email_allow_local_parts: frozenset[str] = frozenset()
    ip_allow: frozenset[str] = frozenset()
    home_allow_names: frozenset[str] = frozenset()
    skip_globs: tuple[str, ...] = ()
    denylist_env: str = "PRIVATE_DENYLIST"
    denylist_default: str = ""
    message_types: tuple[str, ...] = ()
    body_max_lines: int = 15
    refuse_oids: tuple[tuple[str, str], ...] = ()
    signature_file_globs: tuple[str, ...] = ()
    signature_file_allow: tuple[str, ...] = ()
    source_refuse_hosts: tuple[str, ...] = ()
    source_check_globs: tuple[str, ...] = ()
    source_allow_globs: tuple[str, ...] = ()


def _lower_set(values: Iterable[str]) -> frozenset[str]:
    return frozenset(v.strip().lower() for v in values if v.strip())


def load_config(path: Path | None = None) -> Config:
    """Read config.toml (or `path`); a missing section takes the defaults above."""
    with open(path or DEFAULT_CONFIG, "rb") as handle:
        raw = tomllib.load(handle)
    email = raw.get("email", {})
    denylist = raw.get("denylist", {})
    message = raw.get("message", {})
    sources = raw.get("sources", {})
    return Config(
        email_allow=_lower_set(email.get("allow", [])),
        email_allow_domains=_lower_set(email.get("allow_domains", [])),
        email_allow_local_parts=_lower_set(email.get("allow_local_parts", [])),
        ip_allow=frozenset(raw.get("ip", {}).get("allow", [])),
        home_allow_names=_lower_set(raw.get("home", {}).get("allow_names", [])),
        skip_globs=tuple(raw.get("paths", {}).get("skip", [])),
        denylist_env=denylist.get("env", Config.denylist_env),
        denylist_default=denylist.get("default", ""),
        message_types=tuple(message.get("types", [])),
        body_max_lines=int(message.get("body_max_lines", Config.body_max_lines)),
        refuse_oids=tuple(sorted(raw.get("binary", {}).get("refuse_oids", {}).items())),
        signature_file_globs=tuple(raw.get("signature_files", {}).get("refuse", [])),
        signature_file_allow=tuple(raw.get("signature_files", {}).get("allow", [])),
        source_refuse_hosts=tuple(h.strip().lower() for h in sources.get("refuse_hosts", [])),
        source_check_globs=tuple(sources.get("check", [])),
        source_allow_globs=tuple(sources.get("allow", [])),
    )


# ------------------------------------------------------------------------- denylist


@dataclass(frozen=True)
class Denylist:
    """Terms refused anywhere, and names that only mark a quoted person."""

    terms: tuple[str, ...] = ()
    persons: tuple[str, ...] = ()


class SetupError(Exception):
    """The check cannot run as configured (exit status 2)."""


def _git(args: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def parse_denylist(text: str) -> Denylist:
    """One term per line; `#` starts a comment line; `person: NAME` marks a name."""
    terms: list[str] = []
    persons: list[str] = []
    for line in text.splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        if entry.lower().startswith("person:"):
            name = entry.split(":", 1)[1].strip()
            if name:
                persons.append(name)
        else:
            terms.append(entry)
    return Denylist(tuple(terms), tuple(persons))


def denylist_path(config: Config, cwd: Path | None = None) -> Path | None:
    """The denylist file named by the environment, else by the config default."""
    named = os.environ.get(config.denylist_env, "").strip() if config.denylist_env else ""
    if named:
        return Path(named)
    if not config.denylist_default:
        return None
    default = config.denylist_default
    if "{git_common_dir}" in default:
        found = _git(["rev-parse", "--git-common-dir"], cwd)
        if found.returncode != 0:
            return None
        common = Path(found.stdout.strip())
        if not common.is_absolute():
            common = (cwd or Path.cwd()) / common
        default = default.replace("{git_common_dir}", str(common))
    path = Path(default)
    if not path.is_absolute():
        top = _git(["rev-parse", "--show-toplevel"], cwd)
        if top.returncode != 0:
            return None
        path = Path(top.stdout.strip()) / path
    return path


def _is_tracked(path: Path) -> bool:
    """True when git tracks `path` in the repository that contains it."""
    folder = path.resolve().parent
    if not folder.is_dir():
        return False
    found = _git(["ls-files", "--error-unmatch", "--", path.name], folder)
    return found.returncode == 0


def load_denylist(config: Config, cwd: Path | None = None) -> Denylist:
    """The local denylist, or an empty one when there is none.

    A tracked denylist is refused (SetupError): committing it would publish
    exactly what it is there to keep out.
    """
    path = denylist_path(config, cwd)
    if path is None or not path.is_file():
        return Denylist()
    if _is_tracked(path):
        raise SetupError(f"the denylist {path} is tracked by git; untrack it (git rm --cached)")
    return parse_denylist(path.read_text(encoding="utf-8-sig"))


# ------------------------------------------------------------------------ detectors


@dataclass(frozen=True)
class Finding:
    """One thing that must not be published: what it is and where."""

    where: str
    kind: str
    value: str

    def masked(self) -> str:
        """The finding for a log. A name (denylist entry, user name, quoted person) is
        not shown at all: even three letters of it can identify a person."""
        if self.kind in HIDDEN_KINDS:
            return f"{self.where}: {self.kind}"
        if self.kind in SHOWN_KINDS:
            return f"{self.where}: {self.kind} {self.value}"
        return f"{self.where}: {self.kind} {mask(self.value)}"


@dataclass(frozen=True)
class Context:
    """What a detector may consult besides the line itself."""

    config: Config = field(default_factory=Config)
    denylist: Denylist = field(default_factory=Denylist)


Detector = Callable[[str, Context], Iterable[tuple[str, str]]]

DENYLISTED = "denylist entry"
HOME = "home path with a user name"
QUOTED_PERSON = "quoted person"
COMMERCIAL_HOST = "commercial source host"
# Kinds whose value is a name: reported by kind and place only, never by letters.
HIDDEN_KINDS = frozenset({DENYLISTED, HOME, QUOTED_PERSON})
# Kinds whose value is public and configured (a host name): printed in full.
SHOWN_KINDS = frozenset({COMMERCIAL_HOST})


def mask(value: str) -> str:
    """Enough of a value to find it again, not enough to republish it."""
    value = value.strip()
    return value[:1] + "***" if len(value) <= 6 else value[:3] + "***" + value[-2:]


_V4 = r"(\d{1,3}(?:\.\d{1,3}){3})(?!\.?\d)"
_V6 = r"([0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7})"
# A short `ip` key stands alone or after a separator (HOST_IP, peer-ip): "Tip:" and
# "Membership:" end in the same letters and are not keys.
_KEY = (
    r"(?:(?:[\w-]*[_-])?ip(?:v4|v6)?"
    r"|[\w-]*(?:host|hostname|addr|address|server|peer|remote|bind|listen|proxy))"
)
_ASSIGN = _KEY + r"""["']?\s*[=:]\s*["']?"""
# A dotted quad is an address only where the line uses it as one. Elsewhere it is a
# version (Chrome/120.0.0.0), an article number (20.3.1.2) or an OID (2.5.4.3).
IP_IN_CONTEXT = (
    re.compile(r"[A-Za-z][\w+.-]*://(?:[^@/\s]*@)?" + _V4),  # URL host
    re.compile(r"(?<![\w.])" + _V4 + r":\d{1,5}\b"),  # host:port
    re.compile(r"@" + _V4),  # user@host
    re.compile(r"(?i)\b" + _ASSIGN + _V4),  # ip=, host:, "server": "..."
    re.compile(r"[A-Za-z][\w+.-]*://(?:[^@/\s]*@)?\[" + _V6 + r"\]"),  # URL host, IPv6
    re.compile(r"(?<![\w.])\[" + _V6 + r"\]:\d{1,5}\b"),  # [host]:port, IPv6
    re.compile(r"@\[?" + _V6 + r"(?![\w:])"),  # user@host, IPv6
    re.compile(r"(?i)\b" + _ASSIGN + r"\[?" + _V6 + r"(?![\w:])"),  # assignment, IPv6
)
DOC_NETS = tuple(
    ipaddress.ip_network(n)
    for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
)

EMAIL = re.compile(
    r"(?<![\w.+%/-])([A-Za-z0-9._%+-]+)@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})(?![\w-])"
)
RESERVED_DOMAINS = ("example.com", "example.net", "example.org")
RESERVED_TLDS = ("example", "test", "invalid", "localhost", "local")

HOME_PATH = re.compile(
    r"(?:\b[A-Za-z]:(?:\\\\|[\\/])[Uu]sers(?:\\\\|[\\/])"  # C:\Users\, C:/Users/
    r"|(?<![\w.~])(?:/(?:mnt|media|cygdrive))?/[A-Za-z]/[Uu][Ss][Ee][Rr][Ss]/"  # /c/, /mnt/c/
    r"|(?<![\w.~])/home/|(?<![\w.~])/Users/)"
    r"([\w.-]+)"  # any letters: a user name may be Cyrillic (C:\Users\<name>)
)

KEYS = (
    ("private key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY( BLOCK)?-----")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}")),
    ("GitHub token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}")),
    ("GitLab token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("API key", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}")),
    ("Stripe key", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{20,}")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Hugging Face token", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),
    ("npm token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("Telegram bot token", re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b")),
)


def _public_ip(text: str, config: Config) -> bool:
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if text in config.ip_allow or not ip.is_global or ip.is_multicast:
        return False
    return not any(ip.version == net.version and ip in net for net in DOC_NETS)


def find_ip_addresses(line: str, ctx: Context) -> Iterable[tuple[str, str]]:
    seen: set[str] = set()
    for rx in IP_IN_CONTEXT:
        for m in rx.finditer(line):
            value = m.group(1)
            if value not in seen and _public_ip(value, ctx.config):
                seen.add(value)
                yield "public IP address", value


def email_allowed(local: str, domain: str, config: Config) -> bool:
    local, domain = local.lower(), domain.lower()
    if f"{local}@{domain}" in config.email_allow or local in config.email_allow_local_parts:
        return True
    if domain.rsplit(".", 1)[-1] in RESERVED_TLDS:
        return True
    if any(domain == d or domain.endswith("." + d) for d in RESERVED_DOMAINS):
        return True
    return any(domain == d or domain.endswith("." + d) for d in config.email_allow_domains)


# `scheme://user:` right before a match: the match is a URL's password and host.
URL_USER = re.compile(r"[A-Za-z][\w+.-]*://([^\s/@:]*):$")


def find_emails(line: str, ctx: Context) -> Iterable[tuple[str, str]]:
    for m in EMAIL.finditer(line):
        if email_allowed(m.group(1), m.group(2), ctx.config):
            continue
        user = URL_USER.search(line, 0, m.start())
        if user:
            yield "credentials in URL", line[user.start(1) : m.end()]
        else:
            yield "e-mail address", m.group(0)


def find_keys(line: str, ctx: Context) -> Iterable[tuple[str, str]]:
    for kind, rx in KEYS:
        for m in rx.finditer(line):
            yield kind, m.group(0)


def find_home_paths(line: str, ctx: Context) -> Iterable[tuple[str, str]]:
    for m in HOME_PATH.finditer(line):
        if m.group(1).lower() not in ctx.config.home_allow_names:
            yield HOME, m.group(0)


# A SNILS (Russian individual insurance account number) as it is written: NNN-NNN-NNN CC,
# or NNN-NNN-NNN-CC. Only a valid check number counts, so article and phone-like numbers
# pass.
SNILS = re.compile(r"(?<![\d-])(\d{3})-(\d{3})-(\d{3})[ -](\d{2})(?![\d-])")


def snils_check_number(digits: str) -> int:
    """The check number of the nine SNILS digits (weights 9 to 1, then modulo 101)."""
    total = sum(int(d) * w for d, w in zip(digits, range(9, 0, -1)))
    if total < 100:
        return total
    if total in (100, 101):
        return 0
    rest = total % 101
    return 0 if rest == 100 else rest


def find_snils(line: str, ctx: Context) -> Iterable[tuple[str, str]]:
    for m in SNILS.finditer(line):
        if snils_check_number(m.group(1) + m.group(2) + m.group(3)) == int(m.group(4)):
            yield "SNILS", m.group(0)


def find_denylisted(line: str, ctx: Context) -> Iterable[tuple[str, str]]:
    folded = line.casefold()
    for term in ctx.denylist.terms:
        if term.casefold() in folded:
            yield DENYLISTED, term


DETECTORS: tuple[Detector, ...] = (
    find_ip_addresses,
    find_emails,
    find_keys,
    find_home_paths,
    find_snils,
    find_denylisted,
)


def der_oid(dotted: str) -> bytes:
    """The DER encoding (tag, length, value) of an object identifier."""
    arcs = [int(a) for a in dotted.split(".")]
    body = bytearray([40 * arcs[0] + arcs[1]])
    for arc in arcs[2:]:
        chunk = [arc & 0x7F]
        arc >>= 7
        while arc:
            chunk.append(0x80 | (arc & 0x7F))
            arc >>= 7
        body.extend(reversed(chunk))
    return bytes([0x06, len(body)]) + bytes(body)


# A long run of base64 (a PEM body, a bare base64 signature), line breaks allowed. Padding
# only at its end: "=" inside a run would stop the decoder there, so two blocks in a row or
# an unquoted sig=<base64> must be two runs.
BASE64_RUN = re.compile(rb"[A-Za-z0-9+/\r\n]{126,}={0,2}")
# A long run of hex (a certificate as a hex string, a hex dump), at least 32 bytes, its
# pairs optionally separated by one space or colon. A sha256 digest alone is decoded too,
# but holds no marker; the short markers written out in code and tests are not runs.
HEX_RUN = re.compile(rb"(?:[0-9A-Fa-f]{2}[ :]?){32,}")


def _decoded_blocks(data: bytes) -> Iterable[bytes]:
    yield data
    for m in BASE64_RUN.finditer(data):
        compact = b"".join(m.group(0).split()).rstrip(b"=")
        # The run may start with characters glued to the block (a word, a path): try each
        # of the four alignments; at most one is the block's own.
        for start in range(4):
            chunk = compact[start:]
            chunk = chunk[: len(chunk) - len(chunk) % 4]
            try:
                yield base64.b64decode(chunk)
            except (binascii.Error, ValueError):
                continue
    for m in HEX_RUN.finditer(data):
        compact = m.group(0).replace(b" ", b"").replace(b":", b"")
        for start in (0, 1):  # a hex word glued in front shifts the pairs by one digit
            chunk = compact[start:]
            yield bytes.fromhex(chunk[: len(chunk) - len(chunk) % 2].decode("ascii"))


def scan_blob(where: str, data: bytes, ctx: Context) -> list[Finding]:
    """Certificate attributes that hold a personal identifier, found by the DER encoding of
    their object identifiers in `data` or in a base64 or hex block inside it (a PEM or
    base64 signature, a certificate, a hex string). A byte search: no certificate parser is
    needed."""
    blocks = list(_decoded_blocks(data))
    found: list[Finding] = []
    for oid, label in ctx.config.refuse_oids:
        needle = der_oid(oid)
        if any(needle in block for block in blocks):
            found.append(Finding(where, f"certificate {label}", oid))
    return found


def scan_lines(
    lines: Iterable[tuple[str, str]],
    ctx: Context,
    detectors: Sequence[Detector] = DETECTORS,
) -> list[Finding]:
    """Every finding in `(where, text)` pairs, in order. Pass extra detectors to
    widen the check (e.g. gitignored paths in an issue text) without a second engine."""
    return [
        Finding(where, kind, value)
        for where, text in lines
        for detect in detectors
        for kind, value in detect(text, ctx)
    ]


def scan_text(
    text: str, ctx: Context, where: str = "line {n}", detectors: Sequence[Detector] = DETECTORS
) -> list[Finding]:
    """Check every line of a text; `where` names line `n` (e.g. "draft.md:{n}")."""
    numbered = ((where.format(n=n), line) for n, line in enumerate(text.splitlines(), start=1))
    return scan_lines(numbered, ctx, detectors)


# -------------------------------------------------------------------------- sources


@functools.lru_cache(maxsize=None)
def _host_pattern(hosts: tuple[str, ...]) -> re.Pattern[str] | None:
    """A configured host as a whole host name, its subdomains included: a letter, digit or
    hyphen before it, or a further label after it, makes another host."""
    if not hosts:
        return None
    names = "|".join(re.escape(h) for h in sorted(hosts, key=len, reverse=True))
    return re.compile(r"(?i)(?<![\w-])(?:" + names + r")(?![\w-]|\.[\w-])")


def find_commercial_hosts(line: str, ctx: Context) -> Iterable[tuple[str, str]]:
    """A host of [sources] refuse_hosts, named anywhere in the line (URL or bare)."""
    pattern = _host_pattern(ctx.config.source_refuse_hosts)
    if pattern is None:
        return
    for m in pattern.finditer(line):
        yield COMMERCIAL_HOST, m.group(0).lower()


def _matches(path: str, globs: Sequence[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, g) for g in globs)


def sources_checked(path: str, config: Config) -> bool:
    """True for a file whose added lines may not name a commercial source host."""
    if is_skipped(path, config) or _matches(path, config.source_allow_globs):
        return False
    return _matches(path, config.source_check_globs)


def source_findings(path: str, lines: Iterable[tuple[int, str]], ctx: Context) -> list[Finding]:
    """Commercial source hosts in `(line number, text)` of `path`, when the path is checked."""
    if not sources_checked(path, ctx.config):
        return []
    numbered = ((f"{path}:{n}", text) for n, text in lines)
    return scan_lines(numbered, ctx, (find_commercial_hosts,))


# ----------------------------------------------------------------------------- diff


def is_skipped(path: str, config: Config) -> bool:
    """True for files whose added lines are not checked (lock files, raw fixtures)."""
    name = path.rsplit("/", 1)[-1]
    for pattern in config.skip_globs:
        target = path if "/" in pattern else name
        if fnmatch.fnmatchcase(target, pattern):
            return True
    return False


def added_lines(diff: str) -> list[tuple[str, int, str]]:
    """(path, line number, text) for every line a unified diff adds."""
    out: list[tuple[str, int, str]] = []
    path, number, in_hunk = "", 0, False
    for raw in diff.split("\n"):
        if raw.startswith("diff --git "):
            in_hunk = False
        elif not in_hunk and raw.startswith("+++ "):
            target = raw[4:].rstrip("\r")
            path = target[2:] if target.startswith("b/") else target
        elif raw.startswith("@@"):
            match = re.search(r"\+(\d+)", raw)
            number, in_hunk = (int(match.group(1)) if match else 1), True
        elif in_hunk and raw.startswith("+"):
            out.append((path, number, raw[1:].rstrip("\r")))
            number += 1
        elif in_hunk and raw.startswith(" "):
            number += 1
    return out


def new_paths(diff: str) -> list[str]:
    """Paths a unified diff creates: added, copied or renamed files (a name is public too)."""
    out: list[str] = []
    header, path, new, in_hunk = "", "", False, False

    def flush() -> None:
        if not new:
            return
        name = path
        if not name and header:  # an empty new file has no +++ line
            rest = header[len("diff --git ") :]
            name = rest[2 : 2 + (len(rest) - 5) // 2] if len(rest) > 5 else ""
        if name and name not in out:
            out.append(name)

    for raw in diff.split("\n"):
        raw = raw.rstrip("\r")
        if raw.startswith("diff --git "):
            flush()
            header, path, new, in_hunk = raw, "", False, False
        elif raw.startswith("@@"):
            in_hunk = True  # from here on, lines are file content, not headers
        elif in_hunk:
            continue
        elif raw.startswith("new file mode"):
            new = True
        elif raw.startswith(("rename to ", "copy to ")):
            new, path = True, raw.split(" to ", 1)[1]
        elif raw.startswith("+++ ") and raw[4:] != "/dev/null":
            path = raw[6:] if raw.startswith("+++ b/") else raw[4:]
    flush()
    return out


SIGNATURE_FILE = "signature or certificate file"


def signature_file_findings(path: str, ctx: Context) -> list[Finding]:
    """A signature or certificate file by its name, outside the allowed directory."""
    name = path.rsplit("/", 1)[-1].lower()
    if not any(fnmatch.fnmatchcase(name, g) for g in ctx.config.signature_file_globs):
        return []
    if any(fnmatch.fnmatchcase(path, g) for g in ctx.config.signature_file_allow):
        return []
    return [Finding(f"{path} (file name)", SIGNATURE_FILE, name.rsplit(".", 1)[-1])]


BINARY = re.compile(r"^Binary files (?:a/.+|/dev/null) and b/(.+) differ$")


def binary_paths(diff: str) -> list[str]:
    """Files a unified diff adds or changes whose content git shows only as binary."""
    out: list[str] = []
    for raw in diff.split("\n"):
        m = BINARY.match(raw.rstrip("\r"))
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


def scan_diff(
    diff: str,
    ctx: Context,
    detectors: Sequence[Detector] = DETECTORS,
    read_file: Callable[[str], bytes | None] | None = None,
) -> list[Finding]:
    """Findings in the paths a unified diff creates and in the lines it adds, skipped
    files left out; commercial source hosts in the added lines of checked files; and
    certificate identifiers in the added lines and, through `read_file`, in the added
    binary files. The skip list does not apply to the identifier search: a raw fixture
    is exactly where a real certificate would go."""
    paths = (
        (f"{path} (file name)", path)
        for path in new_paths(diff)
        if not is_skipped(path, ctx.config)
    )
    lines = (
        (f"{path}:{number}", text)
        for path, number, text in added_lines(diff)
        if path != "/dev/null" and not is_skipped(path, ctx.config)
    )
    found = scan_lines(paths, ctx, detectors) + scan_lines(lines, ctx, detectors)
    per_path: dict[str, list[tuple[int, str]]] = {}
    for path, number, text in added_lines(diff):
        if path != "/dev/null":
            per_path.setdefault(path, []).append((number, text))
    for path, numbered in per_path.items():
        found += source_findings(path, numbered, ctx)
    per_file: dict[str, list[str]] = {}
    for path, _, text in added_lines(diff):
        if path != "/dev/null":
            per_file.setdefault(path, []).append(text)
    for path, texts in per_file.items():
        found += scan_blob(f"{path} (added lines)", "\n".join(texts).encode("utf-8"), ctx)
    touched = new_paths(diff) + list(per_file) + binary_paths(diff)
    for path in dict.fromkeys(p for p in touched if p != "/dev/null"):
        found += signature_file_findings(path, ctx)
    for path in binary_paths(diff):
        data = read_file(path) if read_file is not None else None
        if data is None:
            raise SetupError(f"cannot read the added binary file {path} to check it")
        found += scan_blob(f"{path} (binary)", data, ctx)
    return found


def staged_diff() -> str:
    """The lines the next commit adds, as `git diff --cached -U0` prints them."""
    found = _git(
        [
            "diff",
            "--cached",
            "-U0",
            "--no-color",
            "--no-ext-diff",
            "--src-prefix=a/",
            "--dst-prefix=b/",
        ]
    )
    if found.returncode != 0:
        raise SetupError(f"git diff --cached failed: {found.stderr.strip()}")
    return found.stdout


# -------------------------------------------------------------------------- message

SCISSORS = "# ------------------------ >8 ------------------------"
TEMPLATE_LINES = 3

CYRILLIC = re.compile(r"[\u0400-\u052f\u1c80-\u1c8f\u2de0-\u2dff\ua640-\ua69f]")
# `#N` where GitHub would link it: not inside a word, an entity (`&#38;`) or a URL.
BARE_REF = re.compile(r"(?<![\w&/#])#(\d+)\b")
# Words that make the `#N` right after them a named reference; a list continues one.
NAMED_REF = re.compile(
    r"(?i)\b(?:issues?|PRs?|pull\s+requests?|fix(?:es|ed)?|close[sd]?|resolve[sd]?|refs?)"
    r":?\s+(?:#\d+\s*(?:,\s*(?:and|&|or)|,|and|&|or)\s*)*$"
)
SQUASH_SUFFIX = re.compile(r"\(#\d+\)\"?\s*$")
HEADER = re.compile(r"^(?P<type>[A-Za-z]+)(?:\((?P<scope>[^()\s][^()]*)\))?!?: \S")
GIT_GENERATED = re.compile(
    r"^(?:Merge (?:branch|branches|pull request|remote-tracking branch|tag|commit) |"
    r"Merge [0-9a-f]{7,40} into |Revert \")"
)
AUTOSQUASH = re.compile(r"^(?:fixup|squash|amend)! ")
TRAILER = re.compile(r"^[A-Za-z][A-Za-z0-9-]*-[Bb]y: |^(?i:fixes|closes|resolves|refs):? ")
IDENTITY_TRAILER = re.compile(
    r"^(?i:signed-off-by|co-authored-by):\s+(?P<name>[^<>]+?)\s+<(?P<email>[^<>\s]+)>\s*$"
)


class Rule(enum.Enum):
    """The rule a commit-message refusal comes from."""

    EMPTY = "empty message"
    CYRILLIC = "Cyrillic"
    BARE_REFERENCE = "bare #N reference"
    HEADER = "Conventional Commits header"
    PRIVATE_DATA = "private data"


# Rules about the form of a message, not its privacy. With style_warnings (CI, a pull
# request from a fork) they warn instead of refusing: the pull request is merged by
# squash, so its branch commit messages never reach main, and the squash commit is
# checked on push. Every rule outside this set, private data first, always refuses.
STYLE_RULES = frozenset({Rule.EMPTY, Rule.CYRILLIC, Rule.BARE_REFERENCE, Rule.HEADER})


@dataclass
class MessageReport:
    """What a commit message is refused for, and what it is only warned about.

    `style_warnings` holds the refusals of STYLE_RULES that check_message() was asked
    to turn into warnings; it stays empty otherwise."""

    refusals: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    style_warnings: list[str] = field(default_factory=list)
    demote_style: bool = False

    def refuse(self, rule: Rule, text: str) -> None:
        """Record a refusal, or a style warning when the rule is a style rule and
        style findings were asked to warn."""
        if self.demote_style and rule in STYLE_RULES:
            self.style_warnings.append(text)
        else:
            self.refusals.append(text)


def stored_message(message: str) -> str:
    """The message as git will store it, as far as a hook can know.

    Below the scissors line `commit -v` puts the diff, which git drops. Git also
    drops `#` lines written in the editor, but stores them with -m or -F, and a hook
    cannot tell which happened: only a trailing block holding at least
    TEMPLATE_LINES `#` lines (git's own template) is dropped. Any other `#` line is
    checked, since letting one through could publish it.
    """
    message = re.split(r"(?m)^" + re.escape(SCISSORS), message)[0]
    lines = message.splitlines()
    start = len(lines)
    while start > 0 and (lines[start - 1].startswith("#") or not lines[start - 1].strip()):
        start -= 1
    if sum(1 for line in lines[start:] if line.startswith("#")) < TEMPLATE_LINES:
        start = len(lines)
    return "\n".join(lines[:start]).strip("\n")


def _header_end(subject: str) -> int:
    match = HEADER.match(subject)
    return match.end() - 1 if match else 0


def bare_references(message: str) -> list[str]:
    """Every `#N` that does not name what it refers to (issue, PR, closing keyword)."""
    found: list[str] = []
    for number, line in enumerate(message.splitlines(), start=1):
        start = _header_end(line) if number == 1 else 0
        squash = SQUASH_SUFFIX.search(line) if number == 1 else None
        for m in BARE_REF.finditer(line):
            if squash and m.start() == squash.start() + 1:
                continue
            if m.start() >= start and NAMED_REF.search(line[start : m.start()]):
                continue
            found.append(f"line {number}: bare #{m.group(1)}")
    return found


def header_problem(subject: str, types: Sequence[str]) -> str | None:
    """Why the subject is not a Conventional Commits header, or None when it is."""
    if GIT_GENERATED.match(subject):
        return None
    subject = AUTOSQUASH.sub("", subject)
    while AUTOSQUASH.match(subject):
        subject = AUTOSQUASH.sub("", subject)
    if GIT_GENERATED.match(subject):
        return None
    match = HEADER.match(subject)
    if not match:
        return "line 1: not a Conventional Commits header `<type>(<scope>): <description>`"
    if types and match.group("type") not in types:
        return f"line 1: type `{match.group('type')}` is not one of: {', '.join(types)}"
    return None


def body_lines(message: str) -> int:
    """Written lines under the subject; blank lines and trailers are not counted."""
    lines = message.strip().splitlines()[1:]
    return sum(1 for line in lines if line.strip() and not TRAILER.match(line))


def quoted_persons(message: str, names: Iterable[str]) -> list[str]:
    """Lines shaped like a transcribed chat line: a known name (in any case, also as a
    list item), then a quotation. Reported by line only: the name is not printed."""
    found: list[str] = []
    for name in names:
        rx = re.compile(
            r"^[ \t]*(?:[-*][ \t]+)?" + re.escape(name) + r"\b[^\n]{0,40}?[\"«“„]",
            re.MULTILINE | re.IGNORECASE,
        )
        for m in rx.finditer(message):
            line = f"line {message[: m.start()].count(chr(10)) + 1}"
            if line not in found:
                found.append(line)
    return found


def private_in_message(
    message: str, ctx: Context, identities: Iterable[tuple[str, str]] = ()
) -> list[Finding]:
    """Private data in the message. A sign-off or co-author trailer that is exactly the
    commit's own author or committer (name and address) is not a finding: both are
    already in the commit's header. Anything else on such a line is still checked."""
    own = {(name.strip(), email.strip().lower()) for name, email in identities}
    lines = []
    for n, line in enumerate(message.splitlines(), start=1):
        m = IDENTITY_TRAILER.match(line)
        if m and (m.group("name").strip(), m.group("email").lower()) in own:
            continue
        lines.append((f"line {n}", line))
    return scan_lines(lines, ctx)


def check_message(
    message: str,
    ctx: Context,
    identities: Iterable[tuple[str, str]] = (),
    style_warnings: bool = False,
) -> MessageReport:
    """All rules for one commit message (`message` as the hook receives it).

    With `style_warnings`, a finding of STYLE_RULES goes to `report.style_warnings`
    instead of `report.refusals`; private data is refused either way."""
    text = stored_message(message)
    report = MessageReport(demote_style=style_warnings)
    lines = text.splitlines()
    if not text.strip():
        report.refuse(Rule.EMPTY, "line 1: the message is empty")
        return report
    for number, line in enumerate(lines, start=1):
        if CYRILLIC.search(line):
            report.refuse(
                Rule.CYRILLIC, f"line {number}: Cyrillic text (write the message in English)"
            )
    for ref in bare_references(text):
        report.refuse(Rule.BARE_REFERENCE, f"{ref} (name it: issue #N, PR #N, Fixes #N)")
    problem = header_problem(lines[0], ctx.config.message_types)
    if problem:
        report.refuse(Rule.HEADER, problem)
    for finding in private_in_message(text, ctx, identities):
        report.refuse(Rule.PRIVATE_DATA, finding.masked())

    count = body_lines(text)
    if count > ctx.config.body_max_lines:
        report.warnings.append(
            f"the body is {count} lines (limit {ctx.config.body_max_lines}); say why in a few,"
            " the diff and the issue carry the rest"
        )
    names = ctx.denylist.persons + ctx.denylist.terms
    report.warnings += [
        f"{w}: {QUOTED_PERSON}; attribute the decision, do not transcribe the chat"
        for w in quoted_persons(text, names)
    ]
    report.warnings += [
        f"line {n}: starts with #, and git drops such a line whenever the message passes"
        " through an editor (rebase, amend); reflow it"
        for n, line in enumerate(lines[1:], start=2)
        if line.startswith("#")
    ]
    return report


def git_identities(cwd: Path | None = None) -> list[tuple[str, str]]:
    """(name, e-mail) of the author and committer git will write, when it can say."""
    out = []
    for var in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        found = _git(["var", var], cwd)
        m = re.match(r"^(.*?)\s*<([^<>]*)>", found.stdout) if found.returncode == 0 else None
        if m:
            out.append((m.group(1), m.group(2)))
    return out


# ------------------------------------------------------------------------------ CLI

ESCAPE = "Deliberate exception for a commit: git commit --no-verify"


def _read(source: str) -> str:
    if source == "-":
        return sys.stdin.buffer.read().decode("utf-8", errors="replace")
    return Path(source).read_text(encoding="utf-8", errors="replace")


def _print_findings(title: str, items: Sequence[str], hint: str) -> None:
    print(f"{title}\n", file=sys.stderr)
    for item in items:
        print(f"  {item}", file=sys.stderr)
    print(f"\n  {hint}", file=sys.stderr)


def _private_hint() -> str:
    return (
        "Use a placeholder (192.0.2.1, C:\\Users\\<user>\\, someone@example.com) or describe\n"
        f"  the value by its properties. {ESCAPE}"
    )


def staged_file(path: str) -> bytes | None:
    """The staged (index) content of `path`."""
    found = subprocess.run(["git", "show", f":{path}"], capture_output=True)
    return found.stdout if found.returncode == 0 else None


def work_tree_file(path: str) -> bytes | None:
    """`path` in the work tree (a diff read from a file or stdin, as CI passes it)."""
    top = _git(["rev-parse", "--show-toplevel"])
    root = Path(top.stdout.strip()) if top.returncode == 0 else Path.cwd()
    file = root / path
    return file.read_bytes() if file.is_file() else None


def run_diff(args: argparse.Namespace, ctx: Context) -> int:
    staged = args.staged or args.source is None
    diff = staged_diff() if staged else _read(args.source)
    found = scan_diff(diff, ctx, read_file=staged_file if staged else work_tree_file)
    hosts = [f for f in found if f.kind == COMMERCIAL_HOST]
    private = [f for f in found if f.kind != COMMERCIAL_HOST]
    if private:
        _print_findings(
            "private-data check: refused - the change adds what must not be public:",
            [f.masked() for f in private],
            _private_hint(),
        )
    if hosts:
        _print_findings(
            "official-sources check: refused - the change names a commercial copy of legal"
            " texts:",
            [f.masked() for f in hosts],
            "Legal data, and what decides how it is stored, come from official publications\n"
            '  only (AGENTS.md, "Official sources only"). A test cites the public authority\'s\n'
            f"  own URL. Files that explain the rule are listed under [sources] allow. {ESCAPE}",
        )
    return 1 if found else 0


def run_text(args: argparse.Namespace, ctx: Context) -> int:
    source = args.source or "-"
    name = "stdin" if source == "-" else source
    found = scan_text(_read(source), ctx, where=name + ":{n}")
    if found:
        _print_findings(
            "private-data check: refused - the text carries what must not be public:",
            [f.masked() for f in found],
            _private_hint(),
        )
    return 1 if found else 0


def _report_message(label: str, report: MessageReport) -> None:
    for warning in report.warnings:
        print(f"{label}: warning: {warning}", file=sys.stderr)
    for warning in report.style_warnings:
        print(f"{label}: warning (style, fork PR): {warning}", file=sys.stderr)
    if report.refusals:
        _print_findings(
            f"{label}: refused - a commit message is public and permanent:",
            report.refusals,
            ESCAPE,
        )


def run_message(args: argparse.Namespace, ctx: Context) -> int:
    report = check_message(_read(args.file), ctx, git_identities(), args.style_warnings)
    _report_message("commit-msg check", report)
    return 1 if report.refusals else 0


def run_log(args: argparse.Namespace, ctx: Context) -> int:
    fields = "%H%x00%an%x00%ae%x00%cn%x00%ce%x00%B%x1e"
    found = _git(["log", f"--format={fields}", args.range])
    if found.returncode != 0:
        raise SetupError(f"git log {args.range} failed: {found.stderr.strip()}")
    refused = 0
    for record in found.stdout.split("\x1e"):
        parts = record.strip("\n").split("\x00")
        if len(parts) != 6:
            continue
        sha, an, ae, cn, ce, body = parts
        report = check_message(body, ctx, [(an, ae), (cn, ce)], args.style_warnings)
        _report_message(f"commit {sha[:10]}", report)
        refused += bool(report.refusals)
    if refused:
        print(f"\n{refused} commit message(s) refused.", file=sys.stderr)
    return 1 if refused else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--config", type=Path, help="settings file (default: config.toml here)")
    sub = parser.add_subparsers(dest="command", required=True)
    diff = sub.add_parser("diff", help="lines a unified diff adds")
    diff.add_argument("--staged", action="store_true", help="the staged change (default)")
    diff.add_argument("source", nargs="?", help="a diff file, or - for stdin")
    message = sub.add_parser("message", help="one commit message")
    message.add_argument("file", help="message file (as git passes it), or - for stdin")
    log = sub.add_parser("log", help="every commit message in a git revision range")
    log.add_argument("range", help="e.g. origin/main..HEAD")
    for command in (message, log):
        command.add_argument(
            "--style-warnings",
            action="store_true",
            help="style rules (Cyrillic, bare #N, header, empty message) warn instead of"
            " refusing; private data still refuses (CI, pull requests from forks)",
        )
    text = sub.add_parser("text", help="any text, e.g. an issue or pull request draft")
    text.add_argument("source", nargs="?", help="a file, or - for stdin (default)")
    return parser


RUNNERS = {"diff": run_diff, "message": run_message, "log": run_log, "text": run_text}


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    try:
        config = load_config(args.config)
        ctx = Context(config, load_denylist(config))
        return RUNNERS[args.command](args, ctx)
    except (OSError, SetupError, tomllib.TOMLDecodeError) as error:
        print(f"checks.py: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
