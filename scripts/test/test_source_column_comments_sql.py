"""The column comments of migration 001_add_source_column and their mirror in init.sql.

init.sql creates consolidated_codes.source, so it carries that column's comment with the
same text as the migration; it does not create code_article_versions.source (migrations
README, Known gaps 3), so that comment comes only from the migration.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "docker" / "postgres" / "migrations" / "001_add_source_column.sql"
INIT_SQL = ROOT / "docker" / "postgres" / "init.sql"

COMMENT = re.compile(r"COMMENT ON COLUMN (\w+)\.source IS '([^']*)';")


def _comments(path: Path) -> dict[str, str]:
    return dict(COMMENT.findall(path.read_text(encoding="utf-8")))


def test_the_migration_comments_both_source_columns():
    comments = _comments(MIGRATION)
    assert set(comments) == {"consolidated_codes", "code_article_versions"}
    assert comments["consolidated_codes"] == comments["code_article_versions"]


def test_init_sql_mirrors_the_comment_of_the_column_it_creates():
    init = INIT_SQL.read_text(encoding="utf-8")
    table = re.search(r"CREATE TABLE IF NOT EXISTS consolidated_codes \((.*?)\n\);", init, re.S)
    assert table and re.search(r"^\s*source VARCHAR", table.group(1), re.M)
    assert _comments(INIT_SQL) == {"consolidated_codes": _comments(MIGRATION)["consolidated_codes"]}
