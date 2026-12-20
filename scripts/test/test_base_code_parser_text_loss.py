"""Offline regression tests for article text the base-code parsers dropped (issues #170, #171).

Every test runs the real parser on an HTML string or a committed fixture. No database and no
network: the autouse fixture below makes both fail the test if anything reaches them.

The kremlin_*_excerpt.html fixtures are excerpts of live kremlin.ru pages retrieved on 2026-12-17;
each names its URL and the paragraphs it keeps in a header comment. On kremlin.ru every
paragraph of a page sits in one unnamed container <div> inside reader_act_body, with no
whitespace between the paragraphs.
"""

from importlib import import_module
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

module = import_module("scripts.import.import_base_code")
db_module = import_module("scripts.core.db")
BaseCodeImporter = module.BaseCodeImporter

FIXTURES = Path(__file__).parent / "fixtures"

PARSERS = {
    "parse_kremlin_html": "reader_act_body",
    "parse_government_html": "reader_article_body",
    "parse_pravo_html": None,
}


class _Refuse:
    """Stands in for the database engine: any use fails the test."""

    def __getattr__(self, name):
        raise AssertionError(f"a parser test reached the database (engine.{name})")


def _refuse(*args, **kwargs):
    raise AssertionError("a parser test reached the network or the database")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(db_module, "engine", _Refuse())
    monkeypatch.setattr(db_module, "get_db_connection", _refuse)
    monkeypatch.setattr(module, "get_db_connection", _refuse)
    monkeypatch.setattr(requests.Session, "request", _refuse)
    monkeypatch.setattr(requests, "get", _refuse)


@pytest.fixture(autouse=True)
def no_refused_codes(monkeypatch):
    # These tests use codes that migrations 005-012 corrected; the import refuses those
    # (issue #182), which has its own tests in test_base_code_corrected_codes.py.
    monkeypatch.setattr(module, "CORRECTED_CODE_IDS", frozenset())


def _parse(parser, body_html, code="TK_RF"):
    container = PARSERS[parser]
    html = body_html if container is None else f'<div class="{container}">{body_html}</div>'
    with BaseCodeImporter() as importer:
        return getattr(importer, parser)(html, code)


def _kremlin(*paragraphs):
    """One reader_act_body with one <p> per line, the shape of kremlin_koap_page12_excerpt.html."""
    body = "\n".join(f"<p>{p}</p>" for p in paragraphs)
    with BaseCodeImporter() as importer:
        return importer.parse_kremlin_html(
            f'<div class="reader_act_body">\n{body}\n</div>', "TK_RF"
        )


def _by_number(parsed):
    return {row["article_number"]: row for row in parsed["articles"]}


HEADING = "Статья 5. Проверяемая статья"
NEXT = ("Статья 6. Следующая статья", "1. Первая часть следующей статьи.")
NOTE = "(Часть вторая утратила силу - Федеральный закон от 08.12.2003 № 162-ФЗ)"
NOTE_3 = "(Часть третья утратила силу - Федеральный закон от 08.12.2003 № 162-ФЗ)"


def _part(n):
    return f"{n}. Положение части {n} проверяемой статьи."


# --- issue #170: a numbered paragraph is never dropped because of its number ----------------

GAP_CASES = {
    "A": ([_part(1), NOTE, _part(3)], 2, 3),
    "B": ([_part(1), NOTE, NOTE_3, _part(4)], 2, 4),
    "cascade": ([_part(1), NOTE, _part(3), _part(4), _part(5), _part(6)], 2, 3),
    "D2": ([_part(1), "Утратил силу. - Федеральный закон от 01.07.2021 № 2-ФЗ", _part(3)], 2, 3),
    "F": ([_part(1), _part(3)], 2, 3),
    "first part is not 1": ([_part(2), _part(3)], 1, 2),
}


@pytest.mark.parametrize("case", GAP_CASES)
def test_numbered_paragraph_after_a_gap_is_kept_and_reported(case):
    paragraphs, expected, found = GAP_CASES[case]
    parsed = _kremlin(HEADING, *paragraphs, *NEXT)

    articles = _by_number(parsed)
    assert articles["5"]["article_text"] == "\n\n".join(paragraphs)
    assert articles["6"]["article_text"] == NEXT[1]
    assert parsed["numbering_gaps"] == [
        {"article_number": "5", "expected": expected, "found": found}
    ]


@pytest.mark.parametrize(
    "paragraphs",
    [
        # D: the repealed part keeps its number.
        [_part(1), "2. Утратил силу. - Федеральный закон от 01.07.2021 № 2-ФЗ", _part(3)],
        # C: the note is the last paragraph before the next heading.
        [_part(1), NOTE],
        # E: the note ends the article after complete numbering.
        [_part(1), _part(2), NOTE],
    ],
    ids=["D", "C", "E"],
)
def test_paragraphs_in_sequence_are_kept_without_a_gap(paragraphs):
    parsed = _kremlin(HEADING, *paragraphs, *NEXT)

    articles = _by_number(parsed)
    assert articles["5"]["article_text"] == "\n\n".join(paragraphs)
    assert articles["6"]["article_text"] == NEXT[1]
    assert parsed.get("numbering_gaps", []) == []


@pytest.mark.parametrize(
    "heading",
    [
        "Глава 2. Основные понятия",
        "Раздел II. Социальное партнерство",
        "§ 1. Общие положения",
        "1. Глава 2. Основные понятия",
    ],
)
def test_structural_heading_between_articles_is_still_filtered(heading):
    parsed = _kremlin(HEADING, _part(1), _part(2), heading, *NEXT)

    articles = _by_number(parsed)
    assert articles["5"]["article_text"] == f"{_part(1)}\n\n{_part(2)}"
    assert articles["6"]["article_text"] == NEXT[1]


# --- issue #170: superscript part numbers ----------------------------------------------------


@pytest.mark.parametrize(
    "markup,printed",
    [
        ("3<sup>1</sup>. Часть три с индексом один.", "3.1. Часть три с индексом один."),
        (
            "3<sup>10</sup>.\xa0Часть три с индексом десять.",
            "3.10.\xa0Часть три с индексом десять.",
        ),
    ],
)
def test_superscript_part_number_is_not_merged_into_one_number(markup, printed):
    parsed = _kremlin(HEADING, _part(1), _part(2), _part(3), markup, _part(4), *NEXT)

    text = _by_number(parsed)["5"]["article_text"]
    assert text == "\n\n".join([_part(1), _part(2), _part(3), printed, _part(4)])
    assert parsed["numbering_gaps"] == []


def test_flattened_superscript_part_numbers_are_kept():
    # kremlin.ru prints part 3^10 as "310." with no <sup>; the old check dropped it.
    flattened = ["31. Часть три один.", "310. Часть три десять."]
    parsed = _kremlin(HEADING, _part(1), _part(2), _part(3), *flattened, _part(4), *NEXT)

    text = _by_number(parsed)["5"]["article_text"]
    assert text == "\n\n".join([_part(1), _part(2), _part(3), *flattened, _part(4)])
    assert parsed["numbering_gaps"] == []


def test_body_superscript_that_is_not_a_part_number_is_left_alone():
    parsed = _kremlin(HEADING, "1. Площадь не менее 2 м<sup>2</sup>.", _part(2), *NEXT)

    assert _by_number(parsed)["5"]["article_text"] == f"1. Площадь не менее 2 м2.\n\n{_part(2)}"


def test_live_uk_article_72_keeps_flattened_parts():
    # УК РФ art. 72 on bank/9555/page/5 prints parts 3^1–3^5 as 31.–35., with no <sup>.
    html = (FIXTURES / "kremlin_uk_page5_excerpt.html").read_text(encoding="utf-8")
    with BaseCodeImporter() as importer:
        parsed = importer.parse_kremlin_html([html], "UK_RF")

    text = _by_number(parsed)["72"]["article_text"]
    starts = [p.split("\xa0", 1)[0] for p in text.split("\n\n") if p[:1].isdigit()]
    assert starts == ["1.", "2.", "3.", "31.", "32.", "33.", "34.", "35.", "4."]
    assert parsed.get("numbering_gaps", []) == []


# --- issue #171: body text is never dropped for its length -----------------------------------


def _body_of_length(n):
    if n == 9:
        return "Короткий."
    phrase = "Обязательное положение применяется. "
    text = (phrase * (n // len(phrase) + 1))[: n - 1].rstrip()
    text = text + "ы" * (n - 1 - len(text)) + "."
    assert len(text) == n
    return text


@pytest.mark.parametrize("parser", PARSERS)
@pytest.mark.parametrize("length", [4999, 5001, 20000, 9])
def test_single_unnumbered_body_is_kept_whatever_its_length(parser, length):
    body = _body_of_length(length)
    parsed = _parse(parser, f"<p>{HEADING}</p><p>{body}</p>")

    assert [row["article_number"] for row in parsed["articles"]] == ["5"]
    assert parsed["articles"][0]["article_text"] == body


# --- issue #171: government.ru page navigation is not article text ----------------------------

# The pager government.ru prints as the last block of reader_article_body on every page of a
# code, as reviewed on the Budget Code pages on 2026-12-18.
GOVERNMENT_PAGER = '<div class="show-more-layer"><a class="show-more" href="#">Следующая</a></div>'


def test_government_pager_is_not_appended_to_the_open_article():
    parsed = _parse(
        "parse_government_html",
        f"<p>{HEADING}</p><p>Текст статьи.</p>{GOVERNMENT_PAGER}",
        code="BK_RF",
    )

    assert [row["article_number"] for row in parsed["articles"]] == ["5"]
    assert parsed["articles"][0]["article_text"] == "Текст статьи."


def test_government_pager_on_every_page_of_a_multi_page_code():
    pages = [
        f'<div class="reader_article_body"><p>Статья {n}. Заголовок {n}</p>'
        f"<p>Текст статьи {n}.</p>{GOVERNMENT_PAGER}</div>"
        for n in (1, 2)
    ]
    with BaseCodeImporter() as importer:
        parsed = importer.parse_government_html(pages, "BK_RF")

    texts = {row["article_number"]: row["article_text"] for row in parsed["articles"]}
    assert texts == {"1": "Текст статьи 1.", "2": "Текст статьи 2."}


def test_word_next_inside_article_text_is_kept():
    # Neighbour: the same word in a paragraph of the law, outside the pager, stays.
    body = "Следующая очередь наследников призывается к наследованию."
    parsed = _parse("parse_government_html", f"<p>{HEADING}</p><p>{body}</p>", code="BK_RF")

    assert parsed["articles"][0]["article_text"] == body


# --- issue #171: a heading matches only its own text -----------------------------------------


@pytest.mark.parametrize("parser", PARSERS)
@pytest.mark.parametrize(
    "markup",
    [
        f"<p>{HEADING}<br/>Текст статьи после переноса строки.</p>",
        f"<div><p>{HEADING}</p><p>Текст статьи после переноса строки.</p></div>",
        # Neighbour: the same wrapper with whitespace between its paragraphs.
        f"<div>\n<p>{HEADING}</p>\n<p>Текст статьи после переноса строки.</p>\n</div>",
    ],
    ids=["br", "wrapper-div", "wrapper-div-with-newlines"],
)
def test_heading_does_not_absorb_the_body_in_the_same_element(parser, markup):
    parsed = _parse(parser, markup)

    [article] = parsed["articles"]
    assert article["article_number"] == "5"
    assert article["article_title"] == HEADING
    assert article["article_text"] == "Текст статьи после переноса строки."


# --- issue #171: the kremlin.ru page container is never read as one paragraph ----------------


def _page(*paragraphs):
    # The live layout: one unnamed container <div>, no whitespace between paragraphs.
    inner = "".join(f"<p>{p}</p>" for p in paragraphs)
    return f'<div class="reader_act_body"><div>{inner}</div></div>'


def _parse_pages(*pages):
    with BaseCodeImporter() as importer:
        return importer.parse_kremlin_html(list(pages), "TK_RF")


def test_long_continuation_page_container_is_not_appended():
    long_tail = _body_of_length(6000)
    first = _page("\xa0", HEADING, "1. Начало первой части, которое продолжается")
    second = _page(long_tail, _part(2), "\xa0", *NEXT)

    articles = _by_number(_parse_pages(first, second))
    assert articles["5"]["article_text"] == "\n\n".join(
        ["1. Начало первой части, которое продолжается", long_tail, _part(2)]
    )
    assert articles["6"]["article_text"] == NEXT[1]


def test_short_final_page_container_is_not_appended():
    # A last page shorter than 5,000 characters: its container passed the old length filter.
    first = _page("\xa0", HEADING, "1. Начало первой части, которое продолжается")
    last = _page("на последней странице.", _part(2), "\xa0", *NEXT)

    articles = _by_number(_parse_pages(first, last))
    assert articles["5"]["article_text"] == "\n\n".join(
        ["1. Начало первой части, которое продолжается", "на последней странице.", _part(2)]
    )
    assert articles["6"]["article_text"] == NEXT[1]


def test_page_whose_container_starts_with_a_heading_keeps_every_article():
    parsed = _parse_pages(_page(HEADING, _part(1), *NEXT))

    articles = _by_number(parsed)
    assert articles["5"]["article_title"] == HEADING
    assert articles["5"]["article_text"] == _part(1)
    assert articles["6"]["article_text"] == NEXT[1]


# --- issue #171: live КоАП pages ---------------------------------------------------------------


def _parse_fixtures(code, *names):
    pages = [(FIXTURES / name).read_text(encoding="utf-8") for name in names]
    with BaseCodeImporter() as importer:
        return importer.parse_kremlin_html(pages, code)


def _assert_starts(text, *starts):
    paragraphs = text.split("\n\n")
    assert len(paragraphs) == len(starts), [p[:30] for p in paragraphs]
    for paragraph, start in zip(paragraphs, starts):
        assert paragraph.startswith(start), (paragraph[:60], start)


def test_live_koap_article_2_4_keeps_its_note():
    articles = _by_number(_parse_fixtures("KoAP_RF", "kremlin_koap_page3_excerpt.html"))

    paragraphs = articles["2.4"]["article_text"].split("\n\n")
    assert paragraphs[0].startswith("Административной ответственности подлежит должностное лицо")
    assert paragraphs[1].startswith("Примечание.\xa0Под должностным лицом в настоящем Кодексе")
    assert len(paragraphs) == 2 and len(paragraphs[1]) == 5041
    assert articles["2.5"]["article_text"].startswith("1.\xa0За административные правонарушения")


def test_live_koap_article_3_5_keeps_its_continuation_across_pages():
    articles = _by_number(
        _parse_fixtures(
            "KoAP_RF", "kremlin_koap_page4_excerpt.html", "kremlin_koap_page5_excerpt.html"
        )
    )

    text = articles["3.5"]["article_text"]
    # Page 4 ends inside part 1 after "14.68, "; page 5 continues it in one long paragraph.
    assert "частью 3 статьи 14.68,\n\nчастью 1 статьи 15.43, частью 2 статьи 15.46" in text
    _assert_starts(
        text,
        "1.\xa0Административный штраф является",
        "частью 1 статьи 15.43",
        "1)\xa0стоимости предмета",
        "2.\xa0Размер административного штрафа",
    )
    assert len(text.split("\n\n")[1]) > 10000


def test_live_upk_article_63_unnumbered_repeal_and_page_break():
    articles = _by_number(
        _parse_fixtures(
            "UPK_RF", "kremlin_upk_page10_excerpt.html", "kremlin_upk_page11_excerpt.html"
        )
    )

    _assert_starts(
        articles["63"]["article_text"],
        "1.\xa0Судья, принимавший участие",
        "танции, не может участвовать",
        "(Часть вторая исключена",
        "2.\xa0Судья, принимавший участие",
        "3.\xa0Судья, принимавший участие",
    )
    assert articles["64"]["article_title"] == "Статья 64. Заявление об отводе судьи"


# --- issue #171: the three parsers treat a heading without body the same way ----------------


@pytest.mark.parametrize("parser", PARSERS)
def test_heading_without_body_is_skipped_and_reported(parser, caplog):
    markup = f"<p>{HEADING}</p><p>{NEXT[0]}</p><p>{NEXT[1]}</p><p>Статья 7. Последняя статья</p>"
    with caplog.at_level("WARNING", logger=module.__name__):
        parsed = _parse(parser, markup)

    assert [row["article_number"] for row in parsed["articles"]] == ["6"]
    assert parsed["headings_without_body"] == ["5", "7"]
    assert caplog.text.count("heading without body") == 2


# --- issue #171: an article count below the threshold is not a success -----------------------


def _import_kremlin(count, code="TK_RF"):
    articles = [
        {"article_number": str(n), "article_title": f"Статья {n}.", "article_text": "Текст."}
        for n in range(1, count + 1)
    ]
    importer = BaseCodeImporter()
    importer.fetch_kremlin_html_all_pages = Mock(return_value=["page"])
    importer.parse_kremlin_html = Mock(return_value={"articles": articles, "source": "kremlin.ru"})
    importer.save_base_articles = Mock(return_value=count)
    with importer:
        return importer.import_code(code, source="kremlin"), importer.save_base_articles


@pytest.mark.parametrize("count", [10, 211])
def test_article_count_below_threshold_is_an_error_and_nothing_is_saved(count):
    # TK_RF expects 424 articles; the threshold is 50%, 212.
    result, save = _import_kremlin(count)

    assert result["status"] == "error"
    assert (result["articles_found"], result["articles_saved"]) == (count, 0)
    assert "below the threshold of 212" in result["error"]
    save.assert_not_called()


@pytest.mark.parametrize("count", [212, 424])
def test_article_count_at_or_above_threshold_is_saved(count):
    result, save = _import_kremlin(count)

    assert (result["status"], result["articles_saved"]) == ("success", count)
    save.assert_called_once()


def test_repeated_rows_do_not_pass_the_threshold():
    # 300 rows that repeat 10 article numbers are 10 articles, below the TK_RF threshold of 212.
    articles = [
        {"article_number": str(n % 10 + 1), "article_title": "Статья.", "article_text": "Текст."}
        for n in range(300)
    ]
    importer = BaseCodeImporter()
    importer.fetch_kremlin_html_all_pages = Mock(return_value=["page"])
    importer.parse_kremlin_html = Mock(return_value={"articles": articles, "source": "kremlin.ru"})
    importer.save_base_articles = Mock(return_value=10)
    with importer:
        result = importer.import_code("TK_RF", source="kremlin")

    assert result["status"] == "error"
    assert (result["articles_found"], result["articles_expected"]) == (300, 10)
    assert "Parsed 10 unique article numbers, below the threshold of 212" in result["error"]
    importer.save_base_articles.assert_not_called()


# --- maintainer decision on --source auto: a count below the threshold ends the import -------


def _auto_importer(kremlin_pages, count):
    articles = [
        {"article_number": str(n), "article_title": f"Статья {n}.", "article_text": "Текст."}
        for n in range(1, count + 1)
    ]
    importer = BaseCodeImporter()
    importer.fetch_kremlin_html_all_pages = Mock(return_value=kremlin_pages)
    importer.parse_kremlin_html = Mock(return_value={"articles": articles, "source": "kremlin.ru"})
    importer.fetch_pravo_html = Mock(return_value=None)
    importer.fetch_government_html_all_pages = Mock(return_value=[])
    importer.save_base_articles = Mock(return_value=count)
    return importer


def test_auto_source_below_threshold_is_an_error_without_trying_other_sources():
    # TK_RF threshold is 212. An official source that parses too few articles is reported,
    # not silently replaced by pages of another source.
    importer = _auto_importer(["page"], 10)
    with importer:
        result = importer.import_code("TK_RF", source="auto")

    assert result["status"] == "error"
    assert "below the threshold of 212" in result["error"]
    importer.fetch_pravo_html.assert_not_called()
    importer.fetch_government_html_all_pages.assert_not_called()
    importer.save_base_articles.assert_not_called()


def test_auto_source_tries_the_next_source_when_the_first_serves_nothing():
    # Neighbour: no pages from kremlin.ru is not a parse result, so pravo.gov.ru is tried.
    importer = _auto_importer([], 0)
    with importer:
        result = importer.import_code("TK_RF", source="auto")

    importer.fetch_pravo_html.assert_called_once_with("102074279")
    assert result["status"] == "error"
    importer.save_base_articles.assert_not_called()


# --- issue #184: uppercase headings, noise inside bodies, government page carry-over --------


def test_live_upk_article_72_drops_uppercase_section_and_chapter_headings():
    articles = _by_number(_parse_fixtures("UPK_RF", "kremlin_upk_page11_art72_excerpt.html"))
    assert articles["72"]["article_text"].endswith("частью первой статьи 69 настоящего Кодекса.")
    assert "РАЗДЕЛ III" not in articles["72"]["article_text"]
    assert "ГЛАВА 10" not in articles["72"]["article_text"]
    assert articles["73"]["article_text"].startswith("1.\xa0При производстве по уголовному делу")


@pytest.mark.parametrize(
    "heading",
    [
        "РАЗДЕЛ III. ДОКАЗАТЕЛЬСТВА И ДОКАЗЫВАНИЕ",
        "ГЛАВА 10. ДОКАЗАТЕЛЬСТВА",
        "ПОДРАЗДЕЛ 1. ОСНОВЫ",
        "Глава 1 Общие положения",
        "§ 1 Общие положения",
        "§ 1.1. Общие положения",
    ],
)
def test_uppercase_structural_heading_between_articles_is_filtered(heading):
    articles = _by_number(_kremlin(HEADING, _part(1), heading, *NEXT))
    assert (articles["5"]["article_text"], articles["6"]["article_text"]) == (_part(1), NEXT[1])


@pytest.mark.parametrize(
    "body",
    [
        "Разделом III определены общие положения.",
        "Глава 10 настоящего Кодекса определяет порядок участия.",
        "Глава 10.1 настоящего Кодекса определяет порядок участия.",
        "Глава 12 Налогового кодекса Российской Федерации определяет порядок.",
        "Раздел 2.1 настоящего Кодекса устанавливает правила.",
        "§ 1.1 применяется к отношениям сторон.",
        "Раздел имущества супругов производится в судебном порядке.",
    ],
)
def test_body_starting_with_heading_like_word_is_kept(body):
    assert _by_number(_kremlin(HEADING, body, *NEXT))["5"]["article_text"] == body


@pytest.mark.parametrize("parser", PARSERS)
@pytest.mark.parametrize(
    "body",
    [
        "Информационные ресурсы государства подлежат охране.",
        "Правительство России;",
        "10, 20, 30, 40, 50, 60, 70, 80, 90.",
        "2. Срок составляет три года. (В редакции Федерального закона от 30.12.2015 № 440-ФЗ)",
        "Официальный портал правовой информации является государственной системой.",
        "Официальный сайт президента России публикует акты.",
    ],
)
def test_article_body_matching_noise_filters_is_kept(parser, body):
    assert _parse(parser, f"<p>{HEADING}</p><p>{body}</p>")["articles"][0]["article_text"] == body


UI_PATTERN_SAMPLES = (
    "Поделиться",
    "Telegram",
    "Telegram-канал",
    "Скопировать ссылку",
    "Переслать на почту",
    "Распечатать",
    "Прямая ссылка на материал: http://kremlin.ru/acts/bank/17643",
    "http://kremlin.ru/acts/bank/17643",
    "или по банку документов",
    "События",
    "О портале",
    "Найти документ",
    "Официальные сетевые ресурсы",
    "Информационные ресурсы",
    "Название документа или его номер",
    "Федеральный закон",
    "Дата вступления в силу: 01.07.2002",
    "или дата принятия: 18.12.2001",
    "Введите запрос",
    "Официальный портал правовой информации http://pravo.gov.ru",
    "2026 год.",
    "Администрация Президента России, 2026 год",
    "Официальный сайт президента России kremlin.ru",
    "Для СМИ",
    "Специальная версия для людей с ограниченными возможностями",
    "Правовая и техническая информация",
    "Конституция России",
    "Обратиться к Президенту",
    "Президент России — гражданам школьного возраста",
    "Виртуальный тур по Кремлю",
    "Владимир Путин — личный сайт",
    "Дикая природа России",
    "Путин. 20 лет",
    "Написать в редакцию",
    "Creative Commons Attribution 4.0 International",
    "Все материалы сайта доступны по лицензии: Creative Commons",
    "Электронная почта адресата",
    "Отправить",
    "Текст",
    "Предыдущая",
    "Показать следующую страницу документа",
    "Show next page",
    "Просмотр отправляемого сообщения",
    "Следующая новость",
    "Код для вставки в блог: <iframe>",
)


def test_every_ui_pattern_matches_a_standalone_ui_line_and_is_filtered():
    import re

    assert len(UI_PATTERN_SAMPLES) == len(module._UI_PATTERNS)
    for pattern, sample in zip(module._UI_PATTERNS, UI_PATTERN_SAMPLES):
        assert re.fullmatch(pattern, sample, re.IGNORECASE), (pattern, sample)
        parsed = _parse("parse_pravo_html", f"<p>{HEADING}</p><p>Текст.</p><p>{sample}</p>")
        assert parsed["articles"][0]["article_text"] == "Текст.", sample


def _parse_government_fixtures(*names):
    pages = [(FIXTURES / name).read_text(encoding="utf-8") for name in names]
    with BaseCodeImporter() as importer:
        return importer.parse_government_html(pages, "BK_RF")


def test_government_parser_deduplicates_page_join_overlap():
    articles = _by_number(
        _parse_government_fixtures(
            "government_bk_page1_excerpt.html",
            "government_bk_page2_excerpt.html",
        )
    )
    art6 = articles["6"]["article_text"]
    assert "юченной в рамках его бюджетных полномочий" in art6
    assert art6.count("юченной в рамках его бюджетных полномочий") == 1
    assert "взаимоотношения между публично-правовыми образованиями" in art6
    assert "взаимоотношения между публич\n\n" not in art6
    assert articles["7"]["article_text"]


def test_government_parser_keeps_article_when_heading_repeats_across_pages():
    articles = _by_number(
        _parse_government_fixtures(
            "government_bk_page6_excerpt.html",
            "government_bk_page7_excerpt.html",
        )
    )
    art39 = articles["39"]["article_text"]
    assert art39.startswith("Доходы бюджетов формируются")
    assert art39.endswith("(Статья в редакции Федерального закона от\xa026.04.2007\xa0№\xa063-ФЗ)")
    assert "закона от" not in art39.splitlines()[0]
    assert len(art39) > 200


def test_government_parser_keeps_first_line_when_repeated_heading_shares_element(caplog):
    page1 = (
        '<div class="reader_article_body">'
        "<p>Статья 38. Предыдущая статья</p>"
        "<p>Текст предыдущей статьи.</p>"
        "<p>Статья 39. Повторяемый заголовок</p>"
        "</div>"
    )
    page2 = (
        '<div class="reader_article_body">'
        "<p>Статья 39. Повторяемый заголовок<br/>1. Первый пункт.</p>"
        "<p>2. Второй пункт.</p>"
        "</div>"
    )
    with caplog.at_level("WARNING", logger=module.__name__):
        with BaseCodeImporter() as importer:
            parsed = importer.parse_government_html([page1, page2], "BK_RF")

    articles = _by_number(parsed)
    assert articles["39"]["article_text"] == "1. Первый пункт.\n\n2. Второй пункт."
    assert parsed["headings_without_body"] == []
    assert "heading without body" not in caplog.text
