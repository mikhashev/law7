"""Keep the answers in four KoAP provisions addressable by their official numbers.

For the headings and part 1 penalties see the KoAP_RF entries in
scripts/import/verified_article_numbers.json, retrieved 2026-12-18.
141-ФЗ, art. 1, points 4–6 introduced 8.2.1–8.2.3 and 135-ФЗ, point 2 introduced 8.5.2.
The small HTML fixture represents the superscript used for an inserted article.
"""

from importlib import import_module

import pytest


BaseCodeImporter = import_module("scripts.import.import_base_code").BaseCodeImporter


KOAP_EXCERPTS = """
<div class="reader_act_body">
<p>Статья 8.2<sup>1</sup>. Несоблюдение требований в области охраны окружающей среды при обращении с веществами, разрушающими озоновый слой</p>
<p>влечет наложение административного штрафа на граждан в размере от одной тысячи до двух тысяч рублей;</p>
<p>Статья 8.2<sup>2</sup>. Несоблюдение требований в области охраны окружающей среды при производстве, обращении или обезвреживании потенциально опасных химических веществ, в том числе радиоактивных, иных веществ и микроорганизмов</p>
<p>влечет наложение административного штрафа на граждан в размере от пяти тысяч до десяти тысяч рублей;</p>
<p>Статья 8.2<sup>3</sup>. Несоблюдение требований в области охраны окружающей среды при обращении с отходами животноводства</p>
<p>влечет наложение административного штрафа на граждан в размере от двух тысяч до трех тысяч рублей;</p>
<p>Статья 8.5<sup>2</sup>. Сокрытие сведений о санитарном и лесопатологическом состоянии лесов или включение недостоверных сведений о санитарном и лесопатологическом состоянии лесов в акт лесопатологического обследования</p>
<p>влечет наложение административного штрафа на должностных лиц в размере от пяти тысяч до двадцати тысяч рублей.</p>
<p>Статья 8.21. Нарушение правил охраны атмосферного воздуха</p>
<p>1. Выброс вредных веществ в атмосферный воздух</p>
</div>
"""


@pytest.mark.parametrize(
    "number,subject,penalty",
    [
        ("8.2.1", "озоновый слой", "от одной тысячи до двух тысяч"),
        ("8.2.2", "опасных химических веществ", "от пяти тысяч до десяти тысяч"),
        ("8.2.3", "отходами животноводства", "от двух тысяч до трех тысяч"),
        ("8.5.2", "лесопатологического обследования", "от пяти тысяч до двадцати тысяч"),
    ],
)
def test_part_one_fine_for_the_requested_article(number, subject, penalty):
    with BaseCodeImporter() as importer:
        parsed = importer.parse_kremlin_html([KOAP_EXCERPTS], "KoAP_RF")

    by_number = {row["article_number"]: row for row in parsed["articles"]}
    article = by_number[number]
    assert article["article_title"].startswith(f"Статья {number}.")
    assert subject in article["article_title"]
    assert penalty in article["article_text"]
    assert "атмосферного воздуха" in by_number["8.21"]["article_title"]
