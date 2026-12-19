"""Live checks of migration 016 (schema generalisation, issue #110, ADR 0004).

Opt-in like scripts/test/db/test_signature_check_reason_live.py: runs only when
``LAW7_TEST_SCRATCH_DB`` names a scratch database, refuses the working ``law7`` database, and
rolls every test back, the schema changes of the migration included (PostgreSQL DDL is
transactional).

Two kinds of database are exercised in each run:

* the public schema of the scratch database, whatever it is (a fresh ``init.sql`` build, which
  already carries 016, or an older one 016 has not run on): 016 is run on it, twice;
* a schema built inside the test transaction in the legacy shapes read from the working
  database on 2026-12-19 (``countries.code`` ``'ru'``, ``regional_codes.country_id``
  ``VARCHAR(3) DEFAULT 'RUS'`` with no ``country_code``, ``government_agencies.country_code``
  ``'ru'``, the two-column founding-act index), with ``search_path`` pointing at it, so the
  refusals can be tested on rows a migrated database no longer accepts.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MIGRATION = ROOT / "docker" / "postgres" / "migrations" / "016_schema_generalisation.sql"
SCRATCH_DB_VARIABLE = "LAW7_TEST_SCRATCH_DB"
WORKING_DB = "law7"
LEGACY = "m016_legacy"
OTHER = "m016_other"
PORTAL = "publication.pravo.gov.ru"

pytestmark = pytest.mark.skipif(
    not os.environ.get(SCRATCH_DB_VARIABLE, "").strip(),
    reason=f"opt-in: set {SCRATCH_DB_VARIABLE} to the name of a scratch database",
)


@pytest.fixture(scope="module")
def engine():
    name = os.environ.get(SCRATCH_DB_VARIABLE, "").strip()
    if name.lower() == WORKING_DB:
        pytest.fail(f"{SCRATCH_DB_VARIABLE}={name!r} names the working database", pytrace=False)
    from sqlalchemy import create_engine
    from sqlalchemy.engine import URL

    from core import config

    url = URL.create(
        "postgresql",
        username=config.DB_USER,
        password=config.DB_PASSWORD or None,
        host=config.DB_HOST,
        port=config.DB_PORT,
        database=name,
    )
    scratch = create_engine(url)
    yield scratch
    scratch.dispose()


@pytest.fixture
def conn(engine):
    from sqlalchemy import text

    try:
        connection = engine.connect()
        current = connection.execute(text("SELECT current_database()")).scalar()
        present = connection.execute(text("SELECT to_regclass('public.documents')")).scalar()
        connection.rollback()
    except Exception as exc:
        pytest.skip(f"scratch database not reachable: {exc}")
    if current.lower() == WORKING_DB:
        connection.close()
        pytest.fail(f"connected to {current!r}, refusing", pytrace=False)
    if present is None:
        connection.close()
        pytest.skip("no documents table: not a law7 schema")
    transaction = connection.begin()
    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()


def _sql(conn, statement, **params):
    from sqlalchemy import text

    return conn.execute(text(statement), params)


def _body() -> str:
    sql = MIGRATION.read_bytes().decode("utf-8")
    return re.search(r"^BEGIN;\n(.*)^COMMIT;\n?\Z", sql, re.S | re.M).group(1)


def _through_the_refusals() -> str:
    """The statements of 016 up to the end of step 1, the refusals."""
    body = _body()
    return body[: body.index("-- 2. countries")]


def _run(conn) -> None:
    conn.connection.driver_connection.cursor().execute(_body())


def _expect_refusal(conn, fragment: str) -> str:
    """Run 016 inside a savepoint, expect it to raise naming ``fragment``; roll back to it."""
    import psycopg2

    savepoint = conn.begin_nested()
    with pytest.raises(psycopg2.Error) as raised:
        _run(conn)
    savepoint.rollback()
    message = str(raised.value)
    assert "016 refused" in message, message
    assert fragment in message, message
    return message


def _expect_violation(conn, code: str, statement: str, constraint: str | None = None, **params):
    from sqlalchemy.exc import DBAPIError

    savepoint = conn.begin_nested()
    with pytest.raises(DBAPIError) as raised:
        _sql(conn, statement, **params)
    savepoint.rollback()
    assert raised.value.orig.pgcode == code, raised.value.orig
    if constraint is not None:
        assert raised.value.orig.diag.constraint_name == constraint, raised.value.orig


# --- the legacy shape -----------------------------------------------------------------------

LEGACY_DDL = f"""
CREATE SCHEMA {LEGACY};
SET LOCAL search_path TO {LEGACY};
CREATE TABLE countries (
  id SERIAL PRIMARY KEY, code VARCHAR(2) UNIQUE NOT NULL, name VARCHAR(100) NOT NULL,
  updated_at TIMESTAMP DEFAULT now());
CREATE TABLE publication_blocks (id UUID PRIMARY KEY);
CREATE TABLE documents (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  eo_number VARCHAR(50) UNIQUE NOT NULL,
  view_date VARCHAR(20), has_svg BOOLEAN DEFAULT FALSE, zip_file_length BIGINT,
  jd_reg_number VARCHAR(100), jd_reg_date DATE,
  publication_block_id UUID REFERENCES publication_blocks(id) ON DELETE SET NULL,
  country_id INTEGER REFERENCES countries(id) ON DELETE CASCADE,
  updated_at TIMESTAMP DEFAULT now());
CREATE FUNCTION touch_updated_at() RETURNS TRIGGER AS $$
BEGIN NEW.updated_at = now(); RETURN NEW; END; $$ LANGUAGE plpgsql;
CREATE TRIGGER update_documents_updated_at BEFORE UPDATE ON documents
  FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TABLE consolidated_codes (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), code VARCHAR(50) UNIQUE NOT NULL,
  original_eo_number VARCHAR(100), original_date DATE);
CREATE UNIQUE INDEX uq_consolidated_codes_founding_act
  ON consolidated_codes (original_eo_number, original_date) WHERE original_eo_number IS NOT NULL;
CREATE TABLE regional_codes (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  country_id VARCHAR(3) NOT NULL DEFAULT 'RUS',
  region_id VARCHAR(10) NOT NULL, code_id VARCHAR(50) NOT NULL,
  UNIQUE (country_id, region_id, code_id));
CREATE TABLE government_agencies (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  country_id INTEGER NOT NULL REFERENCES countries(id) ON DELETE CASCADE,
  country_code VARCHAR(2) NOT NULL DEFAULT 'RU', agency_name VARCHAR(200) NOT NULL);
INSERT INTO countries (code, name) VALUES ('ru', 'Russian Federation');
INSERT INTO government_agencies (country_id, country_code, agency_name)
  SELECT id, 'ru', 'agency ' || n FROM countries, generate_series(1, 3) n;
INSERT INTO consolidated_codes (code, original_eo_number, original_date)
  VALUES ('NK_RF', '146-FZ', '1998-07-31'), ('GK_RF_3', '146-FZ', '2001-11-26');
INSERT INTO documents (eo_number, country_id, view_date, jd_reg_number, updated_at)
  SELECT '0001202601170001', id, '17.01.2026', NULL::VARCHAR, TIMESTAMP '2026-01-02' FROM countries
  UNION ALL
  SELECT '2801202601170001', id, '17.01.2026', 'IO-3', TIMESTAMP '2026-01-03' FROM countries;
"""


@pytest.fixture
def legacy(conn):
    """The legacy shape in its own schema, first on the search path; rolled back with conn."""
    conn.connection.driver_connection.cursor().execute(LEGACY_DDL)
    return conn


def _russia(conn) -> int:
    return _sql(conn, "SELECT id FROM countries WHERE code = 'RU'").scalar_one()


# --- definitions and contents of what 016 touches -------------------------------------------

COLUMNS = (
    ("countries", "code"),
    ("countries", "fts_config"),
    ("official_sources", "country_id"),
    ("official_sources", "source_id"),
    ("documents", "eo_number"),
    ("documents", "country_id"),
    ("documents", "has_svg"),
    ("documents", "source_id"),
    ("documents", "source_doc_id"),
    ("documents", "source_doc_id_kind"),
    ("consolidated_codes", "country_id"),
)
CONSTRAINTS = (
    ("countries", "countries_code_check"),
    ("official_sources", "official_sources_pkey"),
    ("official_sources", "official_sources_country_id_fkey"),
    ("documents", "documents_source_doc_id_kind_check"),
    ("documents", "documents_official_source_fkey"),
    ("documents", "documents_eo_number_alias_check"),
    ("documents", "documents_portal_columns_check"),
    ("consolidated_codes", "consolidated_codes_country_id_fkey"),
)
INDEXES = ("uq_documents_source_key", "uq_consolidated_codes_founding_act")
PORTAL_COLUMNS = (
    "jd_reg_number",
    "jd_reg_date",
    "publication_block_id",
    "view_date",
    "has_svg",
    "zip_file_length",
)
COMMENTED_COLUMNS = (
    "countries.code",
    "countries.fts_config",
    "official_sources.source_id",
    "documents.source_id",
    "documents.source_doc_id",
    "documents.source_doc_id_kind",
    "documents.eo_number",
    "documents.jd_reg_number",
    "documents.jd_reg_date",
    "documents.publication_block_id",
    "documents.view_date",
    "documents.has_svg",
    "documents.zip_file_length",
    "consolidated_codes.country_id",
)


def _definitions(conn, schema: str) -> dict:
    """Every definition 016 sets, read from the catalog of ``schema``, schema names removed."""
    out: dict = {}
    for table, column in COLUMNS:
        out[f"column {table}.{column}"] = _sql(
            conn,
            "SELECT format_type(a.atttypid, a.atttypmod), a.attnotnull,"
            " pg_get_expr(d.adbin, d.adrelid), col_description(a.attrelid, a.attnum)"
            " FROM pg_attribute a LEFT JOIN pg_attrdef d"
            " ON d.adrelid = a.attrelid AND d.adnum = a.attnum"
            " WHERE a.attrelid = to_regclass(:t) AND a.attname = :c AND NOT a.attisdropped",
            t=f"{schema}.{table}",
            c=column,
        ).one_or_none()
    for table, name in CONSTRAINTS:
        row = _sql(
            conn,
            "SELECT contype, pg_get_constraintdef(oid), convalidated,"
            " obj_description(oid, 'pg_constraint')"
            " FROM pg_constraint WHERE conrelid = to_regclass(:t) AND conname = :n",
            t=f"{schema}.{table}",
            n=name,
        ).one_or_none()
        out[f"constraint {name}"] = None if row is None else tuple(row)
    for name in INDEXES:
        row = _sql(
            conn,
            "SELECT pg_get_indexdef(to_regclass(:i)), obj_description(to_regclass(:i), 'pg_class')",
            i=f"{schema}.{name}",
        ).one()
        out[f"index {name}"] = (row[0].replace(f"{schema}.", ""), row[1])
    out["table official_sources"] = _sql(
        conn, "SELECT obj_description(to_regclass(:t), 'pg_class')", t=f"{schema}.official_sources"
    ).scalar()
    return out


def _contents(conn, schema: str) -> dict:
    """What 016 may change in rows, as digests, plus the schema's object list."""
    out = {}
    for table, columns in (
        ("countries", "code, fts_config::text, updated_at"),
        ("official_sources", "country_id, source_id"),
        ("documents", "id, eo_number, country_id, source_id, source_doc_id, source_doc_id_kind,"
         " has_svg, updated_at"),
        ("consolidated_codes", "code, country_id"),
    ):
        out[table] = _sql(
            conn,
            f"SELECT count(*), md5(coalesce(string_agg(r::text, ',' ORDER BY r::text), ''))"
            f" FROM (SELECT {columns} FROM {schema}.{table}) r",
        ).one()
    out["objects"] = _sql(
        conn,
        "SELECT c.relname, c.relkind, c.relfilenode FROM pg_class c"
        " JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = :s ORDER BY 1",
        s=schema,
    ).all()
    out["constraints"] = _sql(
        conn,
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(c.oid), convalidated"
        " FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace"
        " WHERE n.nspname = :s ORDER BY 1, 2",
        s=schema,
    ).all()
    return out


# --- the public schema of the scratch database ----------------------------------------------


def test_documents_is_locked_before_the_refusals_and_stays_locked(conn):
    """No row can be written between the eo_number check and the backfill (step 5)."""
    locks = (
        "SELECT mode FROM pg_locks WHERE locktype = 'relation' AND granted"
        " AND relation = to_regclass('public.documents') AND pid = pg_backend_pid()"
    )
    assert _sql(conn, locks).scalars().all() == []
    conn.connection.driver_connection.cursor().execute(_through_the_refusals())
    assert "AccessExclusiveLock" in _sql(conn, locks).scalars().all()


def test_016_runs_and_a_second_run_changes_no_object_and_no_row(conn):
    _run(conn)
    before = (_definitions(conn, "public"), _contents(conn, "public"))
    _run(conn)
    assert (_definitions(conn, "public"), _contents(conn, "public")) == before


def test_the_public_schema_and_the_legacy_shape_end_with_the_same_definitions(conn):
    _run(conn)
    public = _definitions(conn, "public")
    conn.connection.driver_connection.cursor().execute(LEGACY_DDL)
    _run(conn)
    assert _definitions(conn, LEGACY) == public
    assert all(value is not None for value in public.values()), public


def test_the_stored_country_code_is_two_upper_case_letters(conn):
    _run(conn)
    assert _sql(conn, "SELECT code FROM countries WHERE code !~ '^[A-Z]{2}$'").all() == []
    for code in ("ru", "Zz", "Z1"):
        _expect_violation(
            conn,
            "23514",
            "INSERT INTO countries (code, name, fts_config) VALUES (:c, 'x', 'simple')",
            constraint="countries_code_check",
            c=code,
        )


def _second_country(conn) -> int:
    """ZZ, a user-assigned ISO 3166 code, with a fixture source; never a real country."""
    country = _sql(
        conn,
        "INSERT INTO countries (code, name, fts_config) VALUES ('ZZ', 'Test', 'simple')"
        " RETURNING id",
    ).scalar_one()
    _sql(
        conn,
        "INSERT INTO official_sources (country_id, source_id) VALUES (:c, 'source.test')",
        c=country,
    )
    return country


def test_two_countries_may_hold_the_same_source_doc_id_but_one_key_is_unique(conn):
    _run(conn)
    russia, other = _russia(conn), _second_country(conn)
    identifier = "9999202612190001"
    _sql(
        conn,
        "INSERT INTO documents (eo_number, country_id, source_id, source_doc_id,"
        " source_doc_id_kind, has_svg) VALUES (:e, :c, :s, :e, 'native', false)",
        e=identifier,
        c=russia,
        s=PORTAL,
    )
    _sql(
        conn,
        "INSERT INTO documents (country_id, source_id, source_doc_id, source_doc_id_kind)"
        " VALUES (:c, 'source.test', :e, 'native')",
        e=identifier,
        c=other,
    )
    _expect_violation(
        conn,
        "23505",
        "INSERT INTO documents (country_id, source_id, source_doc_id, source_doc_id_kind)"
        " VALUES (:c, 'source.test', :e, 'request_uri')",
        constraint="uq_documents_source_key",
        e=identifier,
        c=other,
    )


def test_a_source_of_another_country_is_refused(conn):
    _run(conn)
    other = _second_country(conn)
    _expect_violation(
        conn,
        "23503",
        "INSERT INTO documents (country_id, source_id, source_doc_id, source_doc_id_kind)"
        " VALUES (:c, :s, 'x', 'native')",
        constraint="documents_official_source_fkey",
        c=other,
        s=PORTAL,
    )


def test_a_writer_that_names_no_source_is_refused(conn):
    _run(conn)
    _expect_violation(
        conn,
        "23502",
        "INSERT INTO documents (eo_number, country_id) VALUES ('9999202612190002', :c)",
        c=_russia(conn),
    )


def test_the_portal_columns_are_fenced_to_the_portal(conn):
    _run(conn)
    other = _second_country(conn)
    insert = (
        "INSERT INTO documents (country_id, source_id, source_doc_id, source_doc_id_kind, {col})"
        " VALUES (:c, 'source.test', :d, 'native', :v)"
    )
    fenced = (
        ("jd_reg_number", "R-1"),
        ("jd_reg_date", "2026-12-19"),
        ("view_date", "19.12.2026"),
        ("has_svg", False),
        ("zip_file_length", 1),
        # The check runs before the foreign key to publication_blocks, so no block is needed.
        ("publication_block_id", "00000000-0000-0000-0000-000000000001"),
    )
    assert {column for column, _ in fenced} == set(PORTAL_COLUMNS)
    for column, value in fenced:
        _expect_violation(
            conn,
            "23514",
            insert.format(col=column),
            constraint="documents_portal_columns_check",
            c=other,
            d=f"fenced-{column}",
            v=value,
        )
    # Neighbour: the same row without a portal column inserts (has_svg has no default now).
    _sql(
        conn,
        "INSERT INTO documents (country_id, source_id, source_doc_id, source_doc_id_kind)"
        " VALUES (:c, 'source.test', 'unfenced', 'native')",
        c=other,
    )


def test_eo_number_is_the_portal_alias_and_nothing_else(conn):
    _run(conn)
    russia, other = _russia(conn), _second_country(conn)
    alias = "documents_eo_number_alias_check"
    _expect_violation(
        conn,
        "23514",
        "INSERT INTO documents (eo_number, country_id, source_id, source_doc_id,"
        " source_doc_id_kind) VALUES ('9999202612190003', :c, 'source.test',"
        " '9999202612190003', 'native')",
        constraint=alias,
        c=other,
    )
    for source_doc_id, kind in (("9999202612190004", "native"), ("9999202612190003", "request_uri")):
        _expect_violation(
            conn,
            "23514",
            "INSERT INTO documents (eo_number, country_id, source_id, source_doc_id,"
            " source_doc_id_kind) VALUES ('9999202612190003', :c, :s, :d, :k)",
            constraint=alias,
            c=russia,
            s=PORTAL,
            d=source_doc_id,
            k=kind,
        )
    _expect_violation(
        conn,
        "23514",
        "INSERT INTO documents (country_id, source_id, source_doc_id, source_doc_id_kind)"
        " VALUES (:c, 'source.test', 'x', 'synthesised')",
        constraint="documents_source_doc_id_kind_check",
        c=other,
    )


def test_a_second_country_may_reuse_a_founding_act_number_and_date(conn):
    _run(conn)
    russia, other = _russia(conn), _second_country(conn)
    number, date = "146-FZ-TEST", "2001-11-26"
    _sql(
        conn,
        "INSERT INTO consolidated_codes (code, name, country_id, original_eo_number,"
        " original_date) VALUES ('TEST_RF', 'x', :c, :n, :d)",
        c=russia,
        n=number,
        d=date,
    )
    _sql(
        conn,
        "INSERT INTO consolidated_codes (code, name, country_id, original_eo_number,"
        " original_date) VALUES ('TEST_ZZ', 'x', :c, :n, :d)",
        c=other,
        n=number,
        d=date,
    )
    _expect_violation(
        conn,
        "23505",
        "INSERT INTO consolidated_codes (code, name, country_id, original_eo_number,"
        " original_date) VALUES ('TEST_RF_2', 'x', :c, :n, :d)",
        constraint="uq_consolidated_codes_founding_act",
        c=russia,
        n=number,
        d=date,
    )


# --- the legacy shape -----------------------------------------------------------------------


def test_the_legacy_shape_is_migrated(legacy):
    _run(legacy)
    assert _sql(legacy, "SELECT code, fts_config::text FROM countries").all() == [
        ("RU", "russian")
    ]
    russia = _russia(legacy)
    assert _sql(legacy, "SELECT * FROM official_sources").all() == [(russia, PORTAL)]
    assert _sql(
        legacy,
        "SELECT eo_number, source_id, source_doc_id, source_doc_id_kind, updated_at::text"
        " FROM documents ORDER BY eo_number",
    ).all() == [
        ("0001202601170001", PORTAL, "0001202601170001", "native", "2026-01-02 00:00:00"),
        ("2801202601170001", PORTAL, "2801202601170001", "native", "2026-01-03 00:00:00"),
    ]
    assert _sql(legacy, "SELECT DISTINCT country_code FROM government_agencies").all() == [("RU",)]
    _expect_violation(
        legacy,
        "23514",
        "INSERT INTO government_agencies (country_id, country_code, agency_name)"
        " VALUES (:c, 'ru', 'x')",
        constraint="government_agencies_country_code_check",
        c=russia,
    )
    assert _sql(
        legacy,
        "SELECT column_name, data_type, column_default FROM information_schema.columns"
        " WHERE table_schema = :s AND table_name = 'regional_codes'"
        " AND column_name IN ('country_id', 'country_code') ORDER BY 1",
        s=LEGACY,
    ).all() == [
        ("country_code", "character varying", "'RU'::character varying"),
        ("country_id", "integer", None),
    ]
    assert _sql(legacy, "SELECT DISTINCT country_id FROM consolidated_codes").all() == [(russia,)]


def test_the_commented_columns_carry_their_comment_after_016(legacy):
    """The legacy shape has no comment on these columns; 016 writes each of them."""
    comment = (
        "SELECT col_description(a.attrelid, a.attnum) FROM pg_attribute a"
        " WHERE a.attrelid = to_regclass(:t) AND a.attname = :c AND NOT a.attisdropped"
    )
    for qualified in COMMENTED_COLUMNS:
        table, column = qualified.split(".")
        assert _sql(legacy, comment, t=f"{LEGACY}.{table}", c=column).scalar_one_or_none() is None
    _run(legacy)
    for qualified in COMMENTED_COLUMNS:
        table, column = qualified.split(".")
        text = _sql(legacy, comment, t=f"{LEGACY}.{table}", c=column).scalar_one()
        assert text, qualified
        if column in PORTAL_COLUMNS:
            assert "documents_portal_columns_check" in text, qualified


def test_a_regional_codes_outside_the_current_schema_is_left_alone(legacy):
    """016 judges regional_codes where it reads information_schema: in current_schema().

    A text-keyed regional_codes with rows, later on the search path, is neither refused nor
    converted; the legacy schema, first on the path, has none.
    """
    legacy.connection.driver_connection.cursor().execute(
        f"""DROP TABLE regional_codes;
        CREATE SCHEMA {OTHER};
        CREATE TABLE {OTHER}.regional_codes (
          country_id VARCHAR(3) NOT NULL DEFAULT 'RUS', region_id VARCHAR(10) NOT NULL);
        INSERT INTO {OTHER}.regional_codes (region_id) VALUES ('77');
        SET LOCAL search_path TO {LEGACY}, {OTHER};"""
    )
    _run(legacy)
    assert _sql(legacy, "SELECT current_schema()").scalar() == LEGACY
    assert _sql(
        legacy,
        "SELECT data_type FROM information_schema.columns WHERE table_schema = :s"
        " AND table_name = 'regional_codes' AND column_name = 'country_id'",
        s=OTHER,
    ).scalar_one() == "character varying"
    assert _sql(legacy, f"SELECT country_id FROM {OTHER}.regional_codes").all() == [("RUS",)]


def test_a_second_run_on_the_legacy_shape_changes_nothing(legacy):
    _run(legacy)
    before = (_definitions(legacy, LEGACY), _contents(legacy, LEGACY))
    _run(legacy)
    assert (_definitions(legacy, LEGACY), _contents(legacy, LEGACY)) == before


@pytest.mark.parametrize(
    "eo_number",
    ["KREMLIN_1234567890", "KREMLIN_1234567890123456", "000120260117000", "00012026011700011"],
)
def test_an_eo_number_the_backfill_cannot_vouch_for_stops_016(legacy, eo_number):
    _sql(
        legacy,
        "INSERT INTO documents (eo_number, country_id) SELECT :e, id FROM countries",
        e=eo_number,
    )
    message = _expect_refusal(legacy, "not 16 digits or begins with KREMLIN_")
    assert eo_number in message and "ADR 0002 D4" in message
    assert _sql(legacy, "SELECT code FROM countries").scalar() == "ru"


def test_sixteen_digits_pass(legacy):
    """Neighbour of the refusals above: a 16-digit eo_number is backfilled."""
    _sql(
        legacy,
        "INSERT INTO documents (eo_number, country_id) SELECT '9999202612190005', id FROM countries",
    )
    _run(legacy)
    assert (
        _sql(legacy, "SELECT source_doc_id FROM documents WHERE eo_number = '9999202612190005'")
        .scalar()
        == "9999202612190005"
    )


def test_a_non_empty_text_keyed_regional_codes_stops_016(legacy):
    _sql(legacy, "INSERT INTO regional_codes (region_id, code_id) VALUES ('77', 'KOAP_TEST')")
    _expect_refusal(legacy, "regional_codes keys its country as character varying")


def test_two_codes_equal_but_for_case_stop_016(legacy):
    _sql(legacy, "INSERT INTO countries (code, name) VALUES ('RU', 'duplicate')")
    _expect_refusal(legacy, "equal but for case: RU")


def test_a_code_that_is_not_two_letters_stops_016(legacy):
    _sql(legacy, "INSERT INTO countries (code, name) VALUES ('R1', 'x')")
    _expect_refusal(legacy, "not two ASCII letters: 'R1'")


def test_a_document_without_a_country_stops_016(legacy):
    _sql(legacy, "INSERT INTO documents (eo_number) VALUES ('9999202612190006')")
    _expect_refusal(legacy, "1 documents row(s) have no country_id")


def test_a_document_of_another_country_stops_016(legacy):
    _sql(
        legacy,
        "WITH c AS (INSERT INTO countries (code, name) VALUES ('zz', 'x') RETURNING id)"
        " INSERT INTO documents (eo_number, country_id) SELECT '9999202612190007', id FROM c",
    )
    _expect_refusal(legacy, "belong to a country other than RU")


def test_a_country_without_a_text_search_configuration_stops_016(legacy):
    _sql(legacy, "INSERT INTO countries (code, name) VALUES ('zz', 'x')")
    _expect_refusal(legacy, "no text search configuration (fts_config) for ZZ")


def test_no_russia_stops_016(legacy):
    _sql(legacy, "DELETE FROM documents")
    _sql(legacy, "DELETE FROM countries")
    _expect_refusal(legacy, "no country with code RU")


def test_a_legacy_country_code_that_is_not_two_letters_stops_016(legacy):
    _sql(legacy, "UPDATE government_agencies SET country_code = 'R'")
    _expect_refusal(legacy, "of government_agencies have a country_code")


def test_a_missing_or_unknown_founding_act_index_stops_016(legacy):
    _sql(legacy, "DROP INDEX uq_consolidated_codes_founding_act")
    _expect_refusal(legacy, "apply 003 and 004 first")
    _sql(legacy, "CREATE UNIQUE INDEX uq_consolidated_codes_founding_act ON consolidated_codes (code)")
    _expect_refusal(legacy, "has a shape 016 does not know")
