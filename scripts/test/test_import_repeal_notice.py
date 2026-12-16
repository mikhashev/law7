from importlib import import_module

import pytest

has_notice = import_module("scripts.import.import_base_code")._has_article_repeal_notice


@pytest.mark.parametrize(
    "text,expected",
    [
        ("(Статья утратила силу - Федеральный закон от 05.05.2014 № 99-ФЗ)", True),
        ("(Статья утратила силу - Федеральный закон от 24.07.2023 № 351-ФЗ)\n\n§ 5.", True),
        ("1. (Пункт утратил силу - Федеральный закон от 05.05.2014 № 99-ФЗ)", False),
        ("(Часть утратила силу - Федеральный закон от 05.05.2014 № 99-ФЗ)", False),
        ("(Статья в редакции Федерального закона от 05.05.2014 № 99-ФЗ)", False),
        ("Действующая норма.\n(Статья утратила силу - Федеральный закон от 05.05.2014 № 99-ФЗ)", False),
    ],
)
def test_whole_article_repeal(text, expected):
    assert has_notice(text) is expected
