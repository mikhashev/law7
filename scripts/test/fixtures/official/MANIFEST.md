# Official fixtures: detached signatures and their PDFs

Raw responses of publication.pravo.gov.ru, stored byte for byte (`.gitattributes`:
`**/fixtures/official/** -text`, plus `*.pdf` and `*.sig` binary). Nothing here was cut,
re-encoded or re-saved: each file is the complete body of one HTTP 200 response whose
`Content-Length` equalled the bytes received. They are the offline fixtures of
`scripts/test/tools/test_verify_sig.py` (issue #104).

Retrieved 2026-12-17 with `requests` 2.34.2, one request at a time, at least 2 seconds apart,
User-Agent `law7-fixture-fetch/0.1 (+https://github.com/mikhashev/law7)`. Eight requests in all.
The fourth pair was fetched after the sample capture smoke run (issue #104) met a PEM file
signed with Streebog-256; that run had recorded the same two sha256 values minutes earlier.

| File | Source URI | retrieved_at (UTC) | Bytes | sha256 | Content-Type |
|---|---|---|---|---|---|
| `5000202407080004.sig` | `http://publication.pravo.gov.ru/file/sig?eoNumber=5000202407080004` | 2026-12-17T10:49:13Z | 9482 | `02cf1eb9967e291b08f39a7b2541f56f8c5f7a44a737822f58df8a9cd3c4d9a8` | `application/sig` |
| `5000202407080004.pdf` | `http://publication.pravo.gov.ru/file/pdf?eoNumber=5000202407080004` | 2026-12-17T10:49:16Z | 40844 | `3d86a48735c182930c812b27da0707373a9fac432c1c4d1b90226557427cc692` | `application/octet-stream` |
| `9200202001270006.sig` | `http://publication.pravo.gov.ru/file/sig?eoNumber=9200202001270006` | 2026-12-17T10:49:20Z | 7009 | `5408c511415ac1633d6e94cb2be013c4f96553890a5b5be925fa826f84f2acc4` | `application/sig` |
| `9200202001270006.pdf` | `http://publication.pravo.gov.ru/file/pdf?eoNumber=9200202001270006` | 2026-12-17T10:49:23Z | 103573 | `db593508941f2e566ac279fad5efbe8fb265ddc5adfe9caa2dc13341f4e66773` | `application/octet-stream` |
| `8900201909060013.sig` | `http://publication.pravo.gov.ru/file/sig?eoNumber=8900201909060013` | 2026-12-17T10:49:27Z | 4976 | `ac6729e24257c009af199b20775543b5bcb42960ce92b74eb28cbfb14f8fee2b` | `application/sig` |
| `8900201909060013.pdf` | `http://publication.pravo.gov.ru/file/pdf?eoNumber=8900201909060013` | 2026-12-17T10:49:30Z | 470153 | `6144fbe975292a373c5a7c28e07a1fa765adde61ee05248a30cf3ac1033b5cc0` | `application/octet-stream` |
| `0300201912160014.sig` | `http://publication.pravo.gov.ru/file/sig?eoNumber=0300201912160014` | 2026-12-17T11:11:01Z | 5150 | `1b676b6b6b3bdd503905089a818ac0faa3965ca58ab2cca94c0f25733dc87522` | `application/sig` |
| `0300201912160014.pdf` | `http://publication.pravo.gov.ru/file/pdf?eoNumber=0300201912160014` | 2026-12-17T11:11:04Z | 88319 | `77d2005a6052d8c142fc5d1b6d759d7fc8185295d2491bd0c015949a7d32b85a` | `application/octet-stream` |

What each pair covers, as measured by `law7.verify_sig@0.1.0` on 2026-12-17:

| Pair | `.sig` encoding | Digest algorithm | Result |
|---|---|---|---|
| `5000202407080004` (2024) | bare base64, no line breaks | GOST R 34.11-2012, Streebog-256 (`1.2.643.7.1.1.2.2`) | `content_bound` |
| `9200202001270006` (2020) | DER | GOST R 34.11-2012, Streebog-256 | `content_bound` |
| `8900201909060013` (2019) | PEM, header `----- BEGIN PKCS7 SIGNED -----`, CRLF line endings | GOST R 34.11-94 (`1.2.643.2.2.9`) | `not_measured` (`digest_algorithm_unsupported`) |
| `0300201912160014` (2019) | PEM, same header, CRLF line endings | GOST R 34.11-2012, Streebog-256 | `content_bound` |

Tampered PDFs, a tampered signature value, truncated `.sig` files and the base64 fixture
re-armoured as PEM are derived from these bytes inside the tests; no derived file is
committed.

The signatures carry the signer's certificate, which names the official who sent the act for
publication and may hold personal identifiers. They are reproduced here exactly as the portal
serves them to anyone and are not repeated in tests, documentation or logs.

To re-check a pair against the source, fetch the two URIs again and compare the sha256: the
portal may replace a file and keep its publication details (docs/SCOPE.md, Provenance), so a
different hash on a later date is a measurement, not a corrupted fixture.
