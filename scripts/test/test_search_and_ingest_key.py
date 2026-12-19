"""The on-demand writer of documents (scripts/search_and_ingest.py).

This writer stores only records of publication.pravo.gov.ru under their 16-digit eoNumber; it no
longer stores the made-up KREMLIN_{bank_id} or the nd of a pravo.gov.ru/proxy/ips link (an
identifier of another system) as one (ADR 0002 D4). No database is used: the connection is
mocked, or forbidden where nothing may be written.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from scripts import search_and_ingest as sai


def _no_database(*_args, **_kwargs):
    raise AssertionError("a refused document must not reach the database")


@pytest.mark.parametrize("pravo_nd", [None, "102110364"])
def test_a_document_without_an_eo_number_is_refused_before_the_database(pravo_nd):
    with patch.object(sai, "get_db_connection", side_effect=_no_database):
        result = sai.ingest_document("12345", "Title", "text", pravo_nd=pravo_nd)
    assert result["skipped"] is True and result["ingested"] is False
    assert result["eo_number"] is None
    assert result["reason"].startswith("refused:") and "ADR 0002 D4" in result["reason"]
    assert result["pravo_nd"] == pravo_nd  # reported as what it is
    assert "KREMLIN_" not in repr(result)


@pytest.mark.parametrize(
    "eo_number",
    ["KREMLIN_12345", "102110364", "000120260117000", "00012026011700011", "000120260117000a"],
)
def test_an_eo_number_that_is_not_16_digits_is_refused(eo_number):
    with patch.object(sai, "get_db_connection", side_effect=_no_database):
        result = sai.ingest_document("12345", "Title", "text", eo_number=eo_number)
    assert result["skipped"] is True and result["reason"].startswith("refused:")


def test_a_dry_run_is_unchanged():
    with patch.object(sai, "get_db_connection", side_effect=_no_database):
        result = sai.ingest_document("12345", "Title", None, persist=False, pravo_nd="102110364")
    assert result["skipped"] is True and result["reason"] == "persist=False"
