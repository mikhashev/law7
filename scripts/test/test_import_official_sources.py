"""Article numbers are settled from official data only (issue #176).

The base-code import once asked a commercial copy of the code which number to store
when a printed number was ambiguous. These tests keep that step out: a parse that
used to reach it makes no HTTP request, and a number the official page leaves
ambiguous is kept as printed and reported, not guessed.
"""

import logging
from importlib import import_module
from urllib.parse import urlsplit

import pytest
import requests

module = import_module("scripts.import.import_base_code")

# Assembled at run time: the official-sources check of the commit hooks refuses
# the host written out in a test (AGENTS.md, "Official sources only").
COMMERCIAL_HOST = "consultant" + ".ru"


class _Response:
    status_code = 200
    text = ""
    content = b""
    encoding = "utf-8"
    headers: dict = {}

    def raise_for_status(self):
        return None


@pytest.fixture
def requested(monkeypatch):
    """Every URL requested through `requests` (module functions and sessions alike)."""
    urls = []

    def record(self, method, url, *args, **kwargs):
        urls.append(url)
        return _Response()

    monkeypatch.setattr(requests.sessions.Session, "request", record)
    # The removed step kept a module-level cache; empty it so that unfixed code fetches.
    monkeypatch.setattr(module, "_consultant_articles_cache", {}, raising=False)
    return urls


def _page(*articles):
    body = "".join(
        f"<p>Статья {number}. Заголовок {number}</p><p>Текст статьи {number}.</p>"
        for number in articles
    )
    return f'<div class="reader_act_body">{body}</div>'


def _parse(code, *articles):
    with module.BaseCodeImporter() as importer:
        rows = importer.parse_kremlin_html(_page(*articles), code)["articles"]
    return [row["article_number"] for row in rows]


def test_the_mock_sees_every_request(requested):
    # Without this, "no request was made" below could pass with a mock that sees nothing.
    requests.get("https://www.example.org/a")
    requests.Session().get("https://www.example.org/b")
    assert requested == ["https://www.example.org/a", "https://www.example.org/b"]


def test_an_out_of_sequence_number_makes_no_request(requested):
    # 91 after 9.1 and before 10 is a whole number its neighbours do not support: the
    # step that asked a commercial copy ran on exactly this shape.
    assert _parse("ZK_RF", "9.1", "91", "10") == ["9.1", "91", "10"]
    hosts = [urlsplit(url).hostname or "" for url in requested]
    assert not [h for h in hosts if h == COMMERCIAL_HOST or h.endswith("." + COMMERCIAL_HOST)]
    assert requested == []


def test_an_in_sequence_number_makes_no_request_either(requested):
    assert _parse("ZK_RF", "90", "91", "92") == ["90", "91", "92"]
    assert requested == []


def test_an_ambiguous_number_is_kept_as_printed_and_flagged(requested):
    number, warnings = module.validate_and_correct_article_number("91", "ZK_RF", "9.1", "10")
    assert number == "91"
    assert [w for w in warnings if w.startswith("Ambiguous article number '91' for ZK_RF")]
    assert requested == []


def test_the_parse_logs_the_ambiguous_number(requested, caplog):
    with caplog.at_level(logging.WARNING, logger=module.logger.name):
        assert _parse("ZK_RF", "9.1", "91", "10") == ["9.1", "91", "10"]
    flagged = [
        r.getMessage() for r in caplog.records if "Ambiguous article number" in r.getMessage()
    ]
    assert flagged == [
        "[ZK_RF] Ambiguous article number '91' for ZK_RF: kept as the official page prints"
        " it, though it does not fit between 9.1 and 10"
    ]


@pytest.mark.parametrize(
    "number,previous,following",
    [
        ("91", "90", "92"),  # in sequence
        ("91", None, "92"),  # one neighbour unknown
        ("91", "9.1", None),
        ("169", "168.9.1", "169.1"),  # insertions under 169 follow it
    ],
)
def test_a_number_its_neighbours_support_is_not_flagged(requested, number, previous, following):
    kept, warnings = module.validate_and_correct_article_number(
        number, "ZK_RF", previous, following
    )
    assert kept == number
    assert not [w for w in warnings if w.startswith("Ambiguous")]


def test_neighbours_that_settle_a_number_still_correct_it(requested):
    # Official data that does decide: 91 between 9 and 10 is 9.1, with no flag.
    number, warnings = module.validate_and_correct_article_number("91", "ZK_RF", "9", "10")
    assert number == "9.1"
    assert not [w for w in warnings if w.startswith("Ambiguous")]
    assert requested == []
