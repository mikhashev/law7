"""The on-demand writer of documents (scripts/search_and_ingest.py) after migration 016.

A row of documents is a record of one official source, keyed by (country_id, source_id,
source_doc_id) (ADR 0004 D3). This writer stores only records of publication.pravo.gov.ru under
their 16-digit eoNumber; it no longer stores the made-up KREMLIN_{bank_id} or the nd of a
pravo.gov.ru/proxy/ips link (an identifier of another system) as one (ADR 0002 D4). No database
is used: the connection is mocked, or forbidden where nothing may be written.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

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


def test_a_16_digit_eo_number_is_stored_as_a_record_of_the_portal():
    """The neighbour of the refusals: the one identifier this writer may store, with its key."""
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = ("doc-id",)
    with (
        patch.object(sai, "check_document_exists", return_value=False),
        patch.object(sai, "get_db_connection") as get_conn,
    ):
        get_conn.return_value.__enter__.return_value = conn
        result = sai.ingest_document("12345", "Title", "text", eo_number="0001202601170001")
    assert result["ingested"] is True, result
    statement, params = conn.execute.call_args_list[0].args
    sql = " ".join(str(statement).split())
    assert "(eo_number, source_id, source_doc_id, source_doc_id_kind," in sql
    assert "(:eo_number, :source_id, :eo_number, 'native'," in sql
    assert params["eo_number"] == "0001202601170001"
    assert params["source_id"] == "publication.pravo.gov.ru"


def test_a_dry_run_is_unchanged():
    with patch.object(sai, "get_db_connection", side_effect=_no_database):
        result = sai.ingest_document("12345", "Title", None, persist=False, pravo_nd="102110364")
    assert result["skipped"] is True and result["reason"] == "persist=False"


def test_the_tool_stores_nothing_it_finds_on_kremlin_ru():
    # The fetch-and-ingest description says the tool stores none of the documents it finds:
    # the only caller of ingest_document passes no eoNumber, so with persist on every
    # document is refused before the database.
    found = [
        {"bank_id": "12345", "title": "First", "url": "http://www.kremlin.ru/acts/bank/12345"},
        {"bank_id": "12346", "title": "Second", "url": "http://www.kremlin.ru/acts/bank/12346"},
    ]
    with (
        patch.object(sai, "search_kremlin", return_value=found),
        patch.object(sai, "fetch_document_full_text", return_value=("text", "102110364")),
        patch.object(sai.time, "sleep"),
        patch.object(sai, "get_db_connection", side_effect=_no_database),
    ):
        result = sai.search_and_ingest("query", persist=True, fetch_content=True)
    assert (result["processed"], result["ingested"], result["skipped"], result["errors"]) == (2, 0, 2, 0)
    assert all(d["eo_number"] is None and d["reason"].startswith("refused:") for d in result["documents"])
