"""Constitution heading and text boundaries in the official 4 July 2020 edition.

https://rg.ru/documents/2020/07/04/konstituciya-site-dok.html
"""

from importlib import import_module

import pytest

BaseCodeImporter = import_module("scripts.import.import_base_code").BaseCodeImporter


@pytest.mark.parametrize("base", ["67", "75", "79", "92", "103"])
def test_inserted_article_has_its_own_key(base):
    # The numbered insertion and trailing editorial asterisk are both present
    # in the headings printed by Rossiyskaya Gazeta.
    html = f"""
    <h3>Статья {base}</h3><p>Текст основной статьи.</p>
    <h3>Статья {base}<sup>1</sup>*</h3><p>Текст <em>дополнительной</em> статьи.</p>
    """
    with BaseCodeImporter() as importer:
        rows = importer.parse_constitution(html, "KONST_RF")["articles"]
    assert [row["article_number"] for row in rows] == [base, base + ".1"]
    assert rows[1]["article_title"] == "Статья " + base + ".1"
    assert rows[1]["article_text"] == "Текст дополнительной статьи."


def test_dotted_heading_and_end_of_last_article():
    html = """
    <h3>Статья 103.1*</h3><p>Порядок <b>осуществления</b> парламентского контроля.</p>
    <h3>Статья 137</h3><p>1. Текст <i>последней</i> статьи.</p>
    <p><sup>20</sup> <sub>Статья 127 исключена в соответствии с поправкой.</sub></p>
    <h1>Раздел второй</h1><h2>Заключительные и переходные положения</h2>
    <p>1. Конституция Российской Федерации вступает в силу со дня ее официального опубликования.</p>
    <footer>Справочная информация</footer>
    """
    with BaseCodeImporter() as importer:
        rows = importer.parse_constitution(html, "KONST_RF")["articles"]
    assert [row["article_number"] for row in rows] == ["103.1", "137"]
    assert rows[-1]["article_text"] == "1. Текст последней статьи."
