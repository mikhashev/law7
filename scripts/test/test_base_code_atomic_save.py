"""Offline checks that a base code import replaces a code's articles atomically (issue #169).

The database is in-memory SQLite with the columns, unique key and NOT NULL constraints of
code_article_versions in docker/postgres/init.sql, reached through a patched
get_db_connection. No PostgreSQL and no network are involved.
"""

from contextlib import contextmanager
from importlib import import_module
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

module = import_module("scripts.import.import_base_code")
BaseCodeImporter = module.BaseCodeImporter

CODE_ID = "TK_RF"
METADATA = {"eo_number": "197-ФЗ", "original_date": "2001-12-30", "source": "pravo.gov.ru"}

TABLE_SQL = """
CREATE TABLE code_article_versions (
    code_id VARCHAR(50) NOT NULL,
    article_number VARCHAR(50) NOT NULL,
    version_date DATE NOT NULL,
    article_text TEXT NOT NULL,
    article_title TEXT {title_constraint},
    amendment_eo_number VARCHAR(100),
    amendment_date DATE,
    is_current BOOLEAN DEFAULT 1,
    is_repealed BOOLEAN DEFAULT 0,
    text_hash VARCHAR(64),
    source VARCHAR(50),
    CONSTRAINT code_article_versions_unique UNIQUE (code_id, article_number, version_date)
)
"""


def _article(number, body=None, title=None):
    return {
        "article_number": number,
        "article_text": f"Текст статьи {number}." if body is None else body,
        "article_title": f"Статья {number}" if title is None else title,
    }


OLD_ARTICLES = [_article("1", "Старый текст 1."), _article("2", "Старый текст 2."), _article("3")]


def _make_engine(title_constraint=""):
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    with engine.begin() as conn:
        conn.execute(text(TABLE_SQL.format(title_constraint=title_constraint)))
    return engine


def _use_engine(monkeypatch, engine):
    @contextmanager
    def fake_get_db_connection():
        conn = engine.connect()
        try:
            yield conn
        finally:
            conn.close()

    monkeypatch.setattr(module, "get_db_connection", fake_get_db_connection)


def _stored(engine):
    with engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT article_number, article_text FROM code_article_versions "
                "WHERE code_id = :code_id ORDER BY article_number"
            ),
            {"code_id": CODE_ID},
        ).all()


@pytest.fixture(autouse=True)
def no_real_database(monkeypatch):
    """Any use of the pipeline's real engine fails the test instead of connecting."""
    db = import_module("scripts.core.db")
    monkeypatch.setattr(db, "engine", Mock(connect=Mock(side_effect=AssertionError("real DB"))))


@pytest.fixture(autouse=True)
def no_refused_codes(monkeypatch):
    # These tests use codes that migrations 005-012 corrected; the import refuses those
    # (issue #182), which has its own tests in test_base_code_corrected_codes.py.
    monkeypatch.setattr(module, "CORRECTED_CODE_IDS", frozenset())


@pytest.fixture
def seeded(monkeypatch):
    """Three stored articles of CODE_ID, saved through the method under test."""

    def make(title_constraint=""):
        engine = _make_engine(title_constraint)
        _use_engine(monkeypatch, engine)
        with BaseCodeImporter() as importer:
            assert importer.save_base_articles(CODE_ID, OLD_ARTICLES, METADATA) == 3
        before = _stored(engine)
        assert [row.article_number for row in before] == ["1", "2", "3"]
        return engine, before

    return make


def test_row_failing_normalisation_keeps_the_stored_rows(seeded):
    engine, before = seeded()
    batch = [_article("1", "Новый текст."), _article("2"), _article("4", body=None)]
    batch[-1]["article_text"] = None

    with BaseCodeImporter() as importer, pytest.raises(ValueError, match="article_text"):
        importer.save_base_articles(CODE_ID, batch, METADATA)

    assert _stored(engine) == before


def test_missing_key_keeps_the_stored_rows(seeded):
    engine, before = seeded()
    batch = [_article("1", "Новый текст."), {"article_number": "4", "article_text": "Текст."}]

    with BaseCodeImporter() as importer, pytest.raises(ValueError, match="article_title"):
        importer.save_base_articles(CODE_ID, batch, METADATA)

    assert _stored(engine) == before


def test_database_not_null_violation_rolls_back_the_delete(seeded):
    # The real article_title column is nullable, so the checks let a None title through;
    # this table refuses it, which makes the database fail on the last row of the batch,
    # after the DELETE and the first inserts ran.
    engine, before = seeded(title_constraint="NOT NULL")
    batch = [_article("1", "Новый текст."), _article("2"), _article("4")]
    batch[-1]["article_title"] = None

    with BaseCodeImporter() as importer, pytest.raises(Exception, match="NOT NULL"):
        importer.save_base_articles(CODE_ID, batch, METADATA)

    assert _stored(engine) == before


@pytest.mark.parametrize("length,accepted", [(50, True), (51, False)])
def test_article_number_longer_than_its_column_is_refused_before_the_delete(
    seeded, length, accepted
):
    engine, before = seeded()
    batch = [_article("1", "Новый текст."), _article("9" * length)]

    with BaseCodeImporter() as importer:
        if accepted:
            assert importer.save_base_articles(CODE_ID, batch, METADATA) == 2
            assert [row.article_number for row in _stored(engine)] == ["1", "9" * length]
        else:
            with pytest.raises(ValueError, match="article_number is 51 characters"):
                importer.save_base_articles(CODE_ID, batch, METADATA)
            assert _stored(engine) == before


def test_valid_batch_replaces_the_rows_and_logs_the_counts(seeded, caplog):
    engine, _ = seeded()
    # "1" appears twice, as on paginated sources: the upsert keeps the later text.
    batch = [_article("1", "Первый."), _article("2", "Новый 2."), _article("1", "Новый 1.")]

    with BaseCodeImporter() as importer, caplog.at_level("INFO", logger=module.__name__):
        saved = importer.save_base_articles(CODE_ID, batch, METADATA)

    assert saved == 2
    assert [tuple(row) for row in _stored(engine)] == [("1", "Новый 1."), ("2", "Новый 2.")]
    assert "deleted 3 rows" in caplog.text
    assert "inserted 3 rows, 2 unique article numbers" in caplog.text


def _importer_with_parsed_articles(articles):
    importer = BaseCodeImporter()
    importer.fetch_pravo_html = Mock(return_value="fixture")
    importer.parse_pravo_html = Mock(return_value={"articles": articles, "source": "pravo.gov.ru"})
    return importer


PARSED = [_article("1"), _article("2"), _article("3")]


@pytest.fixture(autouse=True)
def no_expected_article_counts(monkeypatch):
    # These tests are about the save. Three parsed articles are below the article-count
    # threshold of every code, which has its own tests (issue #171).
    monkeypatch.setattr(module, "KNOWN_ARTICLE_COUNTS", {})


@pytest.mark.parametrize("code_id", ["TK_RF", "KONST_RF"])
@pytest.mark.parametrize(
    "save,saved,reason",
    [
        (Mock(side_effect=RuntimeError("connection lost")), 0, "connection lost"),
        (Mock(return_value=2), 2, "Saved 2 unique article numbers, but 3 were parsed"),
        (Mock(return_value=0), 0, "Saved 0 unique article numbers, but 3 were parsed"),
    ],
)
def test_failed_save_is_not_reported_as_success(code_id, save, saved, reason):
    importer = _importer_with_parsed_articles(PARSED)
    importer.save_base_articles = save
    with importer:
        result = importer.import_code(code_id, source="pravo")

    assert result["status"] == "error"
    assert result["articles_found"] == 3
    assert result["articles_saved"] == saved
    assert reason in result["error"]


@pytest.mark.parametrize("code_id", ["TK_RF", "KONST_RF"])
def test_complete_save_is_reported_as_success(code_id):
    importer = _importer_with_parsed_articles(PARSED)
    importer.save_base_articles = Mock(return_value=3)
    with importer:
        result = importer.import_code(code_id, source="pravo")

    assert (result["status"], result["articles_found"], result["articles_saved"]) == (
        "success",
        3,
        3,
    )


def test_multi_part_code_fails_when_one_part_fails():
    importer = _importer_with_parsed_articles(PARSED)
    importer.save_base_articles = Mock(
        side_effect=lambda code_id, *_: 0 if code_id == "GK_RF_3" else 3
    )
    with importer:
        result = importer.import_code("GK_RF", source="pravo")

    assert result["status"] == "error"
    assert result["parts_successful"] == result["parts_total"] - 1
    assert "GK_RF_3" in result["error"]


def _multi_part_code(monkeypatch, parts):
    # A substituted CODE_METADATA entry: the real one has no empty or one-part multi-part code
    # (issue #182).
    entry = {"name": "Тестовый кодекс", "multi_part": True, "parts": parts}
    monkeypatch.setitem(module.CODE_METADATA, "TEST_MULTI", entry)


def test_multi_part_code_with_no_parts_is_an_error(monkeypatch):
    _multi_part_code(monkeypatch, [])
    importer = _importer_with_parsed_articles(PARSED)
    importer.save_base_articles = Mock(return_value=3)
    with importer:
        result = importer.import_code("TEST_MULTI", source="pravo")

    assert result["status"] == "error"
    assert result["parts_total"] == 0
    assert "no parts" in result["error"]
    importer.save_base_articles.assert_not_called()


@pytest.mark.parametrize("saved,status", [(3, "success"), (0, "error")])
def test_multi_part_code_with_one_part_follows_that_part(monkeypatch, saved, status):
    _multi_part_code(monkeypatch, [dict(module.CODE_METADATA["GK_RF"]["parts"][0])])
    importer = _importer_with_parsed_articles(PARSED)
    importer.save_base_articles = Mock(return_value=saved)
    with importer:
        result = importer.import_code("TEST_MULTI", source="pravo")

    assert (result["status"], result["parts_total"], result["parts_successful"]) == (
        status,
        1,
        1 if status == "success" else 0,
    )


class _FakeImporter:
    def __init__(self, statuses):
        self.statuses = statuses

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def import_code(self, code_id, source):
        return {
            "code_id": code_id,
            "status": self.statuses.get(code_id, "success"),
            "articles_found": 3,
            "articles_processed": 3,
            "articles_saved": 3,
            "source": "pravo",
            "error": "test failure",
        }


@pytest.mark.parametrize(
    "argv,statuses,exit_code",
    [
        (["--code", "TK_RF"], {}, 0),
        (["--code", "TK_RF"], {"TK_RF": "error"}, 1),
        (["--all"], {}, 0),
        (["--all"], {"SK_RF": "error"}, 1),
        (["--list"], {}, 0),
    ],
)
def test_main_exit_status_follows_the_import_results(monkeypatch, argv, statuses, exit_code):
    monkeypatch.setattr(module.sys, "argv", ["import_base_code.py", *argv])
    monkeypatch.setattr(module, "BaseCodeImporter", lambda **_: _FakeImporter(statuses))

    assert module.main() == exit_code
