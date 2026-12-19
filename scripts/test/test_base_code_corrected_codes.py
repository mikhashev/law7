"""Offline checks that the base import refuses the codes migrations 005-012 corrected (issue #182).

A base import deletes every row of a code and inserts what the parser produces, which would
undo the corrections those migrations made in place. No database and no network: the autouse
fixture makes both fail the test if anything reaches them.
"""

import re
from importlib import import_module
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

module = import_module("scripts.import.import_base_code")
BaseCodeImporter = module.BaseCodeImporter

MIGRATIONS = Path(__file__).resolve().parents[2] / "docker" / "postgres" / "migrations"
ARTICLES = [
    {"article_number": str(n), "article_title": f"Статья {n}.", "article_text": "Текст."}
    for n in (1, 2, 3)
]


def _refuse(*args, **kwargs):
    raise AssertionError("a refusal test reached the network or the database")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(module, "get_db_connection", _refuse)
    monkeypatch.setattr(requests.Session, "request", _refuse)
    # Three parsed articles are below every code's article-count threshold (issue #171).
    monkeypatch.setattr(module, "KNOWN_ARTICLE_COUNTS", {})


def _importer(**kwargs):
    importer = BaseCodeImporter(**kwargs)
    importer.fetch_kremlin_html_all_pages = Mock(return_value=["page"])
    importer.parse_kremlin_html = Mock(return_value={"articles": ARTICLES, "source": "kremlin.ru"})
    importer.fetch_pravo_html = Mock(return_value="page")
    importer.parse_pravo_html = Mock(return_value={"articles": ARTICLES, "source": "pravo.gov.ru"})
    importer.fetch_government_html_all_pages = Mock(return_value=["page"])
    importer.parse_government_html = Mock(
        return_value={"articles": ARTICLES, "source": "government.ru"}
    )
    importer.save_base_articles = Mock(return_value=len(ARTICLES))
    return importer


def _nothing_fetched_or_saved(importer):
    importer.fetch_kremlin_html_all_pages.assert_not_called()
    importer.fetch_pravo_html.assert_not_called()
    importer.fetch_government_html_all_pages.assert_not_called()
    importer.save_base_articles.assert_not_called()


def test_listed_code_ids_are_those_the_migrations_correct():
    code_ids = set()
    for number in range(5, 13):
        [path] = MIGRATIONS.glob(f"{number:03d}_*.sql")
        code_ids |= set(re.findall(r"'([A-Za-z]+_RF(?:_\d)?)'", path.read_text(encoding="utf-8")))

    assert code_ids == module.CORRECTED_CODE_IDS


SINGLE_LISTED = sorted(
    code for code in module.CORRECTED_CODE_IDS if code in module.CODE_METADATA
    and not module.CODE_METADATA[code].get("multi_part")
)


@pytest.mark.parametrize("code_id", SINGLE_LISTED)
def test_listed_code_is_refused_before_any_request_or_write(code_id):
    importer = _importer()
    with importer:
        result = importer.import_code(code_id, source="auto")

    assert (result["code_id"], result["status"], result["articles_saved"]) == (code_id, "refused", 0)
    assert "issue #182" in result["error"]
    assert "docker/postgres/migrations/README.md" in result["error"]
    _nothing_fetched_or_saved(importer)


@pytest.mark.parametrize(
    "parent,refused,imported",
    [
        ("GK_RF", {"GK_RF", "GK_RF_4"}, {"GK_RF_2", "GK_RF_3"}),
        ("NK_RF", {"NK_RF_2"}, {"NK_RF"}),
    ],
)
def test_parent_of_a_listed_part_refuses_that_part_and_imports_the_others(parent, refused, imported):
    importer = _importer()
    with importer:
        result = importer.import_code(parent, source="pravo")

    statuses = {part["code_id"]: part["status"] for part in result["results"]}
    assert statuses == {**dict.fromkeys(refused, "refused"), **dict.fromkeys(imported, "success")}
    assert {call.args[0] for call in importer.save_base_articles.call_args_list} == imported
    assert result["status"] == "error"
    assert all(code_id in result["error"] for code_id in refused)


@pytest.mark.parametrize("code_id", ["UK_RF", "GPK_RF", "VDK_RF", "SK_RF"])
def test_neighbouring_unlisted_code_still_imports(code_id):
    importer = _importer()
    with importer:
        result = importer.import_code(code_id, source="pravo")

    assert (result["status"], result["articles_saved"]) == ("success", len(ARTICLES))
    importer.save_base_articles.assert_called_once()


def test_save_refuses_a_listed_code_without_opening_the_database():
    with BaseCodeImporter() as importer, pytest.raises(module.CorrectedCodeRefused, match="#182"):
        importer.save_base_articles("TK_RF", ARTICLES, {"source": "kremlin.ru"})


def test_main_refuses_a_listed_code_with_exit_status_1(monkeypatch, capsys):
    monkeypatch.setattr(module.sys, "argv", ["import_base_code.py", "--code", "TK_RF"])

    assert module.main() == 1
    out = capsys.readouterr().out
    assert "Status: refused" in out
    assert "issue #182" in out


# --- --allow-corrected-code: a scratch copy only ------------------------------------------------


@pytest.mark.parametrize(
    "allow,db_name,refused",
    [
        (False, "law7", True),
        (False, "law7_scratch", True),
        (True, "law7", True),
        (True, "LAW7", True),
        (True, " law7 ", True),
        (True, "law7_scratch", False),
        (True, "", True),
        (True, "   ", True),
    ],
)
def test_override_applies_only_outside_the_working_database(allow, db_name, refused):
    reason = module.corrected_code_refusal("TK_RF", allow, db_name)

    assert (reason is not None) == refused
    if allow and refused and db_name.strip():
        assert "does not apply to the working database" in reason
    if allow and refused and not db_name.strip():
        assert "needs DB_NAME set to a scratch copy" in reason
    assert module.corrected_code_refusal("SK_RF", allow, db_name) is None


def test_override_imports_a_listed_code_into_a_scratch_database(monkeypatch):
    monkeypatch.setattr(module.config, "db_name", "law7_scratch")
    importer = _importer(allow_corrected_code=True)
    with importer:
        result = importer.import_code("TK_RF", source="pravo")

    assert (result["status"], result["articles_saved"]) == ("success", len(ARTICLES))
    importer.save_base_articles.assert_called_once()


def test_override_still_refuses_the_working_database(monkeypatch):
    monkeypatch.setattr(module.config, "db_name", "law7")
    importer = _importer(allow_corrected_code=True)
    with importer:
        result = importer.import_code("TK_RF", source="pravo")

    assert result["status"] == "refused"
    _nothing_fetched_or_saved(importer)
    with pytest.raises(module.CorrectedCodeRefused):
        BaseCodeImporter(allow_corrected_code=True).save_base_articles("TK_RF", ARTICLES, {})


@pytest.mark.parametrize("argv,allowed", [([], False), (["--allow-corrected-code"], True)])
def test_main_passes_the_override_to_the_importer(monkeypatch, argv, allowed):
    created = []

    def fake_importer(**kwargs):
        created.append(kwargs)
        importer = _importer(**kwargs)
        importer.import_code = Mock(return_value={"code_id": "TK_RF", "status": "refused"})
        return importer

    monkeypatch.setattr(module.sys, "argv", ["import_base_code.py", "--code", "TK_RF", *argv])
    monkeypatch.setattr(module, "BaseCodeImporter", fake_importer)

    assert module.main() == 1
    assert created == [{"allow_corrected_code": allowed}]
