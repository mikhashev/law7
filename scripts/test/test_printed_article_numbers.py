"""Exercise printed article numbers through all base-code HTML entry points."""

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
    html = (Path(__file__).parent / "fixtures/kremlin_koap_page12_excerpt.html").read_text()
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
