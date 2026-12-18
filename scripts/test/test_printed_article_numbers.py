"""Exercise printed article numbers through all base-code HTML entry points."""

import json
import re
from datetime import date
from importlib import import_module
from pathlib import Path

import pytest

module = import_module("scripts.import.import_base_code")


@pytest.mark.parametrize("parser,container", [
    ("parse_kremlin_html", "reader_act_body"),
    ("parse_government_html", "reader_article_body"),
    ("parse_pravo_html", None),
])
@pytest.mark.parametrize("code,heading,number", [
    ("KoAP_RF", "<b>Статья 8.5</b><sup>1</sup>", "8.5.1"),
    ("KoAP_RF", "Статья 14.1<sup>1-1</sup>", "14.1.1-1"),
    ("NK_RF_2", "Статья <b>333</b><sup>32</sup>.1", "333.32.1"),
    ("GK_RF_4", "<b>Статья 1244<sup>1</sup></b>", "1244.1"),
    ("TK_RF", "Статья 336<sup>3</sup>", "336.3"),
])
def test_inserted_number_in_a_statutory_heading(parser, container, code, heading, number):
    html = f"<p>{heading}. Заголовок статьи</p><p>Проверяемое положение статьи.</p>"
    if container:
        html = f'<div class="{container}">{html}</div>'
    with module.BaseCodeImporter() as importer:
        articles = getattr(importer, parser)(html, code)["articles"]
    assert [article["article_number"] for article in articles] == [number]
    assert "Проверяемое положение" in articles[0]["article_text"]


def test_annotations_and_body_superscripts_are_preserved():
    html = "<p>Статья 7. Заголовок<sup>1</sup></p><p>Площадь 2 м<sup>2</sup></p>"
    parsed = module._parse_code_html(html)
    assert parsed.get_text() == "Статья 7. Заголовок1Площадь 2 м2"
    assert not parsed.select("[data-law7-printed-number]")


def test_flattened_headings_in_an_archived_kremlin_page():
    # Verbatim heading/paragraph pairs from the January 2026 capture of page 12.
    # https://web.archive.org/web/20260122025142id_/http://www.kremlin.ru/acts/bank/17704/page/12
    html = (Path(__file__).parent / "fixtures/kremlin_koap_page12_excerpt.html").read_text(encoding="utf-8")
    assert "Статья 5.271." in html
    with module.BaseCodeImporter() as importer:
        articles = importer.parse_kremlin_html(html, "KoAP_RF")["articles"]
    assert [row["article_number"] for row in articles] == ["5.27.1", "5.27.2", "5.28"]
    assert "требований охраны труда" in articles[0]["article_title"]
    assert "частью 3 статьи 11.23" in articles[0]["article_text"]
    assert "трудоустройству граждан" in articles[1]["article_title"]


def test_verified_title_is_required_before_renumbering_a_flat_heading():
    # Both 8.21 and 8.2.1 are real articles. Their subjects differ.
    article = {"article_number": "8.21", "article_title": "Статья 8.21. Нарушение правил охраны атмосферного воздуха"}
    assert module._verified_flattened_number("KoAP_RF", article) is None


@pytest.fixture
def number_registry():
    path = Path(module.__file__).with_name("verified_article_numbers.json")
    return json.loads(path.read_text(encoding="utf-8"))


def test_verified_numbers_have_dated_official_publications(number_registry):
    for code, entries in number_registry.items():
        for raw, rule in entries.items():
            key = (code, raw)
            number = rule["number"]
            assert re.sub(r"[.-]", "", raw) == re.sub(r"[.-]", "", number), key
            assert rule.get("publications"), key
            date.fromisoformat(rule["retrieved_at"])
            for publication in rule["publications"]:
                assert re.fullmatch(
                    r"https://www\.szrf\.ru/api/issues/document\?volid=\d+&nd=\d+",
                    publication["url"],
                ), key
                assert publication["locator"].strip(), key
            # The Collection prints some inserted numbers with a hyphen.
            locators = [p["locator"].replace("-", ".") for p in rule["publications"]]
            target = re.compile(rf"(?<![\d.]){re.escape(number)}(?![\d.])")
            assert any(target.search(loc) for loc in locators), key


def test_koap_migration_matches_cited_registry_entries(number_registry):
    root = Path(__file__).resolve().parents[2]
    migration = root / "docker/postgres/migrations/009_koap_collapsed_numbers.sql"
    sql = migration.read_text(encoding="utf-8")
    corrections = re.findall(
        r"::uuid, '([\d.]+)', '([\d.]+)', '[a-f0-9]+', '([a-f0-9]+)', (true|false)\)", sql
    )
    assert len(corrections) == sql.count("::uuid") > 0
    for raw, number, body_md5, repealed in corrections:
        rule = number_registry["KoAP_RF"][raw]
        assert rule["number"] == number
        locators = [p["locator"] for p in rule["publications"]]
        assert any("утрата силы" in loc for loc in locators) == (repealed == "true"), number
        if repealed == "true":
            assert rule["body_md5"] == body_md5
            assert len(locators) >= 2


def parse_single_integer_article(code, number):
    html = (f'<div class="reader_act_body"><p>Статья {number}. Заголовок статьи</p>'
            '<p>Проверяемое положение статьи.</p></div>')
    with module.BaseCodeImporter() as importer:
        return importer.parse_kremlin_html(html, code)["articles"]


@pytest.mark.parametrize("code,number", [
    ("ZhK_RF", "169"),
    ("ZhK_RF", "171"),
    ("ZK_RF", "107"),
    ("LK_RF", "123"),
    # Both the whole number and the inserted one (9.1, 10.1, 12.1, 12.2) are real
    # articles; a page that prints only the whole one keeps it.
    ("ZK_RF", "91"),
    ("ZK_RF", "101"),
    ("LK_RF", "121"),
    ("LK_RF", "122"),
])
def test_import_preserves_integer_headings_without_neighbours(code, number):
    rows = parse_single_integer_article(code, number)
    assert [row["article_number"] for row in rows] == [number]
    assert rows[0]["article_title"].startswith(f"Статья {number}. ")


@pytest.mark.parametrize("previous,following", [("168", "170"), ("168.9.1", "169.1")])
def test_ordered_integer_survives_a_stale_range(monkeypatch, previous, following):
    monkeypatch.setitem(module.KNOWN_ARTICLE_RANGES, "ZhK_RF", (1, 165))
    for check in (module.try_range_correction, module.validate_and_correct_article_number):
        assert check("169", "ZhK_RF", previous, following) == ("169", [])


def test_out_of_order_flattened_integer_can_still_be_corrected():
    corrected, _ = module.validate_and_correct_article_number("1061", "ZK_RF", "106", "107")
    assert corrected == "106.1"


def test_neighbours_disambiguate_two_real_numbers():
    corrected, _ = module.validate_and_correct_article_number("91", "ZK_RF", "9", "10")
    assert corrected == "9.1"
