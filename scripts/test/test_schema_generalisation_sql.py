"""Offline checks of migration 016 (schema generalisation, issue #110, ADR 0004).

The live checks are in scripts/test/db/test_schema_generalisation_live.py and skip without a
database. These parse the SQL text: the file owns its prefix, init.sql mirrors it statement for
statement after 014 and seeds Russia as 'RU', it only uses guarded or idempotent statements,
every UPDATE has a guard, the eo_number refusal comes before the backfill of documents, every
source_id literal in a constraint is a value the same file seeds into official_sources, no
statement takes a country id as a constant, and the restore documents list it.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "docker" / "postgres" / "migrations"
MIGRATION = MIGRATIONS / "016_schema_generalisation.sql"
INIT_SQL = ROOT / "docker" / "postgres" / "init.sql"

LEGACY_TABLES = (
    "regional_documents",
    "regional_codes",
    "regional_code_articles",
    "court_decisions",
    "practice_reviews",
    "legal_positions",
    "government_agencies",
    "official_interpretations",
)
PORTAL_COLUMNS = (
    "jd_reg_number",
    "jd_reg_date",
    "publication_block_id",
    "view_date",
    "has_svg",
    "zip_file_length",
)


def _load_013_helpers():
    path = Path(__file__).resolve().parent / "test_source_provenance_sql.py"
    spec = importlib.util.spec_from_file_location("provenance_sql_013", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = _load_013_helpers()


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


@pytest.fixture(scope="module")
def body() -> str:
    return helpers.migration_body(_read(MIGRATION))


def test_migration_016_exists_and_owns_its_prefix():
    assert MIGRATION.is_file()
    assert [p.name for p in MIGRATIONS.glob("016_*.sql")] == [MIGRATION.name]


def test_init_sql_mirrors_the_migration_statement_for_statement_after_014(body: str):
    init = _read(INIT_SQL)
    assert body in init, "init.sql must contain the body of 016_schema_generalisation.sql verbatim"
    assert init.count(body) == 1
    body_014 = helpers.migration_body(_read(MIGRATIONS / "014_signature_check_reason.sql"))
    assert init.index(body_014) < init.index(body)


def test_init_sql_seeds_russia_in_upper_case():
    """D1 B: 001_phase7_countries.sql compares WHERE code = 'RU' and is not edited."""
    code = helpers._strip_comments(_read(INIT_SQL))
    seed = re.search(r"INSERT INTO countries \(code, name, native_name\) VALUES\s*\('(\w+)'", code)
    assert seed and seed.group(1) == "RU"
    assert "'ru'" not in code


def test_only_guarded_or_idempotent_statements(body: str):
    code = helpers._code_only(body)
    assert not re.search(r"CREATE TABLE (?!IF NOT EXISTS)", code)
    assert not re.search(r"CREATE (UNIQUE )?INDEX (?!IF NOT EXISTS)", code)
    assert not re.search(r"ADD COLUMN (?!IF NOT EXISTS)", code)
    assert not re.search(r"CREATE (OR REPLACE )?(FUNCTION|TRIGGER)", code)
    # Nothing removes rows or reaches through a dependency (official_sources follows its
    # country, as documents does).
    assert not re.search(r"\b(TRUNCATE|DELETE|CASCADE)\b", code.replace("ON DELETE CASCADE", ""))
    # DROP only of a default, of NOT NULL, or of the old index inside its guard.
    for match in re.finditer(r"\bDROP\b\s+(\w+)", code):
        assert match.group(1) in {"DEFAULT", "NOT", "INDEX"}, match.group(0)
    drop_index = code.index("DROP INDEX uq_consolidated_codes_founding_act")
    guard = code[code.rfind("DO $$", 0, drop_index) : drop_index]
    assert "IF pg_get_indexdef(to_regclass(''))" in guard
    # Every static ADD CONSTRAINT sits in a DO block that first looks it up in pg_constraint.
    for match in re.finditer(r"ADD CONSTRAINT (\w+)", code):
        block_start = code.rfind("DO $$", 0, match.start())
        assert block_start != -1, match.group(1)
        guard = code[block_start : match.start()]
        assert "IF NOT EXISTS" in guard and "FROM pg_constraint" in guard, match.group(1)
        assert "conname = ''" in guard, match.group(1)
    # The one dynamic ADD CONSTRAINT (the legacy loop) has the same guard.
    strings = helpers._strip_comments(body)
    dynamic = strings.index("'ALTER TABLE %I ADD CONSTRAINT %I CHECK")
    assert "FROM pg_constraint" in strings[strings.rfind("DO $$", 0, dynamic) : dynamic]
    # Inserts only into official_sources, and idempotently.
    inserts = re.findall(r"INSERT INTO (\w+)[^;]*;", code)
    assert inserts == ["official_sources"]
    assert re.search(r"INSERT INTO official_sources[^;]*ON CONFLICT DO NOTHING;", code)


def _updates(body: str) -> list[tuple[str, str]]:
    """(table, statement) of every UPDATE, static or built with format()."""
    code = helpers._strip_comments(body)
    found = [(m.group(1), m.group(0)) for m in re.finditer(r"UPDATE (\w+) SET [^;]*;", code)]
    found += [(m.group(1), m.group(0)) for m in re.finditer(r"'UPDATE (%I) SET [^']*'", code)]
    return found


def test_every_update_is_guarded_by_its_precondition(body: str):
    guards = {}
    for table, statement in _updates(body):
        assert "WHERE" in statement, statement
        where = statement.rsplit("WHERE", 1)[1]
        guards.setdefault(table, []).append(" ".join(where.split()).rstrip(";'"))
    assert guards == {
        "countries": ["code <> upper(code)", "code = 'RU' AND fts_config IS NULL"],
        "documents": ["source_doc_id IS NULL"],
        "consolidated_codes": ["country_id IS NULL"],
        "%I": ["country_code <> upper(country_code)"],
    }


def test_the_eo_number_refusal_comes_before_any_change_to_documents(body: str):
    code = helpers._strip_comments(body)
    refusal = code.index("have an eo_number that is not 16 digits or begins with KREMLIN_")
    shape = "eo_number IS NULL OR eo_number !~ '^[0-9]{16}$' OR eo_number LIKE 'KREMLIN\\_%'"
    assert code.count(shape) == 2  # once for a first run, once for a re-run
    assert code.index(shape) < refusal
    first_change = min(
        code.index(statement)
        for statement in ("UPDATE documents", "ALTER TABLE documents", "UPDATE countries")
    )
    assert refusal < first_change
    assert "ADR 0002 D4" in code[refusal:first_change]
    # It stops the file: an exception, not a notice, and nothing re-marks or deletes rows.
    raise_start = code.rfind("RAISE", 0, refusal)
    assert code[raise_start : raise_start + 15] == "RAISE EXCEPTION"
    assert "DELETE" not in helpers._code_only(body).replace("ON DELETE CASCADE", "")


def test_documents_is_locked_before_the_refusals(body: str):
    """No row can be written between the eo_number check and the backfill of documents."""
    code = " ".join(helpers._strip_comments(body).split())
    lock = "DO $$ BEGIN LOCK TABLE documents IN ACCESS EXCLUSIVE MODE; END $$;"
    assert code.startswith(lock), code[:120]
    assert code.count("LOCK TABLE") == 1
    assert code.index(lock) < code.index("016 refused")
    # init.sql runs the same text in autocommit, where a bare LOCK TABLE is an error.
    init = " ".join(helpers._strip_comments(_read(INIT_SQL)).split())
    assert init.count("LOCK TABLE") == 1 and lock in init


def test_an_optional_table_is_looked_up_where_information_schema_is_read(body: str):
    """to_regclass of a bare name searches the whole search_path; information_schema is read
    in current_schema() only, so a table found elsewhere would be judged by a missing column."""
    code = helpers._strip_comments(body)
    assert "to_regclass('regional_codes')" not in code
    assert "to_regclass(quote_ident(" not in code
    assert code.count("to_regclass(format('%I.regional_codes', current_schema()))") == 2
    assert "to_regclass(format('%I.%I', current_schema(), legacy_table))" in code
    # Every read: the schema filter must come before column_name. 016 reads no other view.
    assert code.count("information_schema.") == 6
    reads = re.findall(r"information_schema\.columns\s+WHERE\s+(.*?)\bcolumn_name\b", code, re.S)
    assert len(reads) == 6
    for where in reads:
        assert "table_schema = current_schema()" in where, where


def test_every_refusal_raises_an_exception(body: str):
    code = helpers._strip_comments(body)
    raises = re.findall(r"RAISE (\w+) '016 refused", code)
    assert len(raises) >= 12 and set(raises) == {"EXCEPTION"}
    assert "RAISE NOTICE" not in code and "RAISE WARNING" not in code


def _constraint_source_literals(sql: str) -> set[str]:
    code = helpers._strip_comments(sql)
    literals = set()
    for match in re.finditer(r"ADD CONSTRAINT \w+\s+CHECK\s*\((.*?)\)\s*(?:NOT VALID)?;", code, re.S):
        literals |= set(re.findall(r"source_id = '([^']*)'", match.group(1)))
    for match in re.finditer(r"CREATE TABLE[^;]*;", code, re.S):
        literals |= set(re.findall(r"CHECK[^;]*?source_id = '([^']*)'", match.group(0)))
    return literals


def _seeded_sources(sql: str) -> set[str]:
    code = helpers._strip_comments(sql)
    seeded = set()
    for match in re.finditer(r"INSERT INTO official_sources[^;]*;", code, re.S):
        seeded |= set(re.findall(r"'([^']*)'", match.group(0)))
    return seeded


@pytest.mark.parametrize("path", [MIGRATION, INIT_SQL], ids=["016", "init.sql"])
def test_every_source_id_literal_of_a_constraint_is_seeded_in_official_sources(path: Path):
    """D3 A: a check cannot read official_sources, so its literal is tied to the seed here."""
    sql = _read(path)
    literals = _constraint_source_literals(sql)
    assert literals == {"publication.pravo.gov.ru"}
    assert literals <= _seeded_sources(sql)


def test_the_constraint_comments_repeat_the_literal_and_name_official_sources(body: str):
    for name in ("documents_eo_number_alias_check", "documents_portal_columns_check"):
        comment = re.search(
            rf"COMMENT ON CONSTRAINT {name} ON documents IS\n  '((?:[^']|'')*)';", body
        )
        assert comment, name
        assert "publication.pravo.gov.ru" in comment.group(1)
        assert "official_sources" in comment.group(1)


def test_no_statement_takes_a_country_id_as_a_constant(body: str):
    code = helpers._strip_comments(body)
    assert not re.search(r"country_id\s*(=|:=|<>)\s*\d", code)
    assert not re.search(r"\bid\s*(=|:=)\s*\d", code)
    assert not re.search(r"country_id[^;,]*\bDEFAULT\s+\d", code)
    assert not re.search(r"VALUES\s*\(\s*\d", code)
    assert "SELECT id INTO russia FROM countries WHERE code = 'RU';" in code
    assert "SET country_id = (SELECT id FROM countries WHERE code = 'RU')" in code


def test_the_legacy_tables_are_those_of_001_phase7c_with_a_country_code():
    sql = _read(MIGRATIONS / "001_phase7c_regional_courts_ministry.sql")
    tables = tuple(
        m.group(1)
        for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", sql, re.S)
        if re.search(r"^\s*country_code VARCHAR\(2\)", m.group(2), re.M)
    )
    assert tables == LEGACY_TABLES
    code = helpers._strip_comments(_read(MIGRATION))
    lists = re.findall(r"ARRAY\[(.*?)\]", code, re.S)
    assert len(lists) == 2
    for found in lists:
        assert tuple(re.findall(r"'(\w+)'", found)) == LEGACY_TABLES


def test_the_fence_lists_exactly_the_portal_columns(body: str):
    code = helpers._strip_comments(body)
    fence = re.search(
        r"ADD CONSTRAINT documents_portal_columns_check\s+CHECK \((.*?)\)\s*NOT VALID;", code, re.S
    ).group(1)
    assert set(re.findall(r"(\w+) IS NULL", fence)) == set(PORTAL_COLUMNS)
    assert "ALTER TABLE documents VALIDATE CONSTRAINT documents_portal_columns_check;" in code
    assert "ALTER TABLE documents VALIDATE CONSTRAINT documents_eo_number_alias_check;" in code


def test_the_key_and_its_constraints(body: str):
    code = " ".join(helpers._strip_comments(body).split())
    for column in ("country_id", "source_id", "source_doc_id", "source_doc_id_kind"):
        assert f"ALTER TABLE documents ALTER COLUMN {column} SET NOT NULL;" in code
    assert "ALTER TABLE documents ALTER COLUMN eo_number DROP NOT NULL;" in code
    assert (
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_documents_source_key"
        " ON documents (country_id, source_id, source_doc_id);" in code
    )
    assert (
        "FOREIGN KEY (country_id, source_id) REFERENCES official_sources (country_id, source_id)"
        in code
    )
    assert "CHECK (source_doc_id_kind IN ('native', 'request_uri'))" in code
    assert (
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_consolidated_codes_founding_act ON consolidated_codes"
        " (country_id, original_eo_number, original_date) WHERE original_eo_number IS NOT NULL;"
        in code
    )
    assert "CHECK (code ~ '^[A-Z]{2}$')" in code
    assert "ADD COLUMN IF NOT EXISTS fts_config regconfig;" in code
    assert "ALTER TABLE countries ALTER COLUMN fts_config SET NOT NULL;" in code


def test_every_new_object_is_commented(body: str):
    for target in (
        "COLUMN countries.code",
        "COLUMN countries.fts_config",
        "TABLE official_sources",
        "COLUMN official_sources.source_id",
        "COLUMN documents.source_id",
        "COLUMN documents.source_doc_id",
        "COLUMN documents.source_doc_id_kind",
        "COLUMN documents.eo_number",
        "COLUMN consolidated_codes.country_id",
        "INDEX uq_consolidated_codes_founding_act",
        *(f"COLUMN documents.{column}" for column in PORTAL_COLUMNS),
    ):
        assert f"COMMENT ON {target} IS" in body, target


@pytest.mark.parametrize(
    "document",
    [
        "docker/postgres/migrations/README.md",
        "docs/BACKUP_RESTORE.md",
        "docs/SETUP.md",
        "docs/SCOPE.md",
    ],
)
def test_the_restore_documents_name_016(document: str):
    assert "016_schema_generalisation.sql" in (ROOT / document).read_text(encoding="utf-8")


def test_the_readme_orders_016_after_004_and_closes_known_gap_4():
    readme = (MIGRATIONS / "README.md").read_text(encoding="utf-8")
    order = readme[readme.index("### The 2026-02-11 backup") :]
    order = order[: order.index("\n### ")]
    assert order.index("004_consolidated_codes_referents.sql") < order.index(
        "016_schema_generalisation.sql"
    )
    newer = readme[readme.index("### The 2026-12-20 backup") :]
    newer = newer[: newer.index("\n### ")]
    assert "016_schema_generalisation.sql" in newer
    gap = re.search(r"^4\. .*$", readme[readme.index("## Known gaps") :], re.M).group(0)
    assert "016" in gap
