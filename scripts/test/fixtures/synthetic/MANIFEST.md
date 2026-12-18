# Synthetic signature fixtures

**Everything in this directory is synthetic.** No file here was retrieved from
publication.pravo.gov.ru or from any other source, and none is an official artifact. They are
the offline fixtures of `scripts/test/tools/test_verify_sig.py` and
`scripts/test/tools/test_capture_sample.py` (issue #104).

Real detached signatures from the portal carry the signing official's certificate, with
personal identifiers that must not go into git (AGENTS.md, *Personal data in official
artifacts*; docs/SCOPE.md section 1.4). So these signatures are made by
`scripts/tools/provenance/synthetic_sig.py` with a public test key, on the curve and parameter
set the portal uses (GOST R 34.10-2012, 256 bits, CryptoPro-XchA). The key is derived from a
public string and signs nothing but test data. Each signature carries a self-signed
certificate whose subject is obviously fake (C=RU, ST=Test Region, L=Testville,
O=Test Organisation, OU=Synthetic Fixtures, CN=Test Signer). It holds no SNILS, INN or e-mail
attribute.

Rebuild, byte for byte (the output is deterministic; a test compares it with these files):

```bash
python scripts/tools/provenance/synthetic_sig.py --out scripts/test/fixtures/synthetic
```

| File | Bytes | sha256 | What it is | `law7.verify_sig@0.1.1` |
|---|---|---|---|---|
| `synthetic.pdf` | 160 | `02975bfaf5883e303cc1fe8267db8883cb4728beac005b9a39a323ac117c61ee` | a minimal PDF-like byte string | (content) |
| `synthetic.der.sig` | 979 | `9028388c78e9b7a00e5ebe8bf9bc9b95f66e809577d4d150de7edbb7e43f78e3` | CAdES-BES over `synthetic.pdf`, Streebog-256, DER | `content_bound` |
| `synthetic.base64.sig` | 1308 | `c9719abf1420d58925c4a8fcb6db2c55d5237886b4946fd02d78255c35d7b632` | the same signature as bare base64 on one line | `content_bound` |
| `synthetic.pem.sig` | 1412 | `794cd7e5ffb91a67a3e281e05d0f8a80cdf7ffe8a66e87e1abf2b0a1f1d545e5` | the same signature in the portal's PEM form (`----- BEGIN PKCS7 SIGNED -----`, CRLF) | `content_bound` |
| `synthetic-gost94.pem.sig` | 1404 | `57b7d838694b8ce841efdace8bb712fa8a4f2d7187eccfb89d58dbd8ef4b0932` | a SignedData that declares GOST R 34.11-94 (`1.2.643.2.2.9`) as its digest algorithm, portal PEM | `not_measured` (`digest_algorithm_unsupported`) |

Tampered content, a tampered signature value, a tampered signed attribute, truncated and
garbled signatures, and a certificate with extra fake SNILS, INN and e-mail attributes are
derived from these in memory by the tests and are never written here.

The commit hook refuses `*.sig`, `*.p7s`, `*.p7m`, `*.cer`, `*.crt` and `*.der` files anywhere
else in the repository (`scripts/tools/git-hooks/config.toml`, `[signature_files]`). In this
directory the files are allowed, and the hook still searches them for the SNILS, INN and
e-mail certificate attributes.

The byte conventions these signatures share with the verifier (key and signature byte order)
are checked against real portal pairs only by an opt-in test that downloads them at run time
and commits nothing: `LAW7_TEST_LIVE_PORTAL=1`,
`scripts/test/tools/test_verify_sig_live_portal.py`.
