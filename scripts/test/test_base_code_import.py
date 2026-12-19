"""Offline regression checks for the document selected by the Russian code importer."""

from datetime import date
from importlib import import_module
from unittest.mock import Mock

import pytest

module = import_module("scripts.import.import_base_code")
BaseCodeImporter = module.BaseCodeImporter


@pytest.fixture(autouse=True)
def no_refused_codes(monkeypatch):
    # These tests use codes that migrations 005-012 corrected; the import refuses those
    # (issue #182), which has its own tests in test_base_code_corrected_codes.py.
    monkeypatch.setattr(module, "CORRECTED_CODE_IDS", frozenset())


@pytest.mark.parametrize(
    "code,part,act_number,act_date",
    [
        ("GK_RF", "GK_RF_2", "14-ФЗ", date(1996, 1, 26)),
        ("GK_RF", "GK_RF_3", "146-ФЗ", date(2001, 11, 26)),
        ("GK_RF", "GK_RF_4", "230-ФЗ", date(2006, 12, 18)),
        ("NK_RF", "NK_RF", "146-ФЗ", date(1998, 7, 31)),
        ("NK_RF", "NK_RF_2", "117-ФЗ", date(2000, 8, 5)),
        ("UK_RF", "UK_RF", "63-ФЗ", date(1996, 6, 13)),
    ],
)
def test_import_attributes_each_part_to_its_own_act(monkeypatch, code, part, act_number, act_date):
    # One parsed article is below the article-count threshold (issue #171), tested elsewhere.
    monkeypatch.setattr(module, "KNOWN_ARTICLE_COUNTS", {})
    with BaseCodeImporter() as importer:
        # Only exercise the metadata delivered to storage. No network or database.
        importer.fetch_pravo_html = Mock(return_value="fixture")
        importer.parse_pravo_html = Mock(return_value={"articles": [{"article_number": "1"}]})
        importer.save_base_articles = Mock(return_value=1)
        importer.import_code(code, source="pravo")

    [metadata] = [
        call.args[2] for call in importer.save_base_articles.call_args_list if call.args[0] == part
    ]
    assert (metadata["eo_number"], metadata["original_date"]) == (act_number, act_date)


@pytest.mark.parametrize(
    "code,document_id",
    [
        ("GPK_RF", "102078828"),
        ("UPK_RF", "102073942"),
        ("BK_RF", "102054721"),
        ("LK_RF", "102110364"),
    ],
)
def test_explicit_pravo_import_requests_the_code_record(code, document_id):
    with BaseCodeImporter() as importer:
        # Stop at the network boundary, before parsing or saving any articles.
        importer.fetch_pravo_html = Mock(return_value=None)
        importer.import_code(code, source="pravo")
        importer.fetch_pravo_html.assert_called_once_with(document_id)
