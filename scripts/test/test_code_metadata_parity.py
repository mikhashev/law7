"""Offline parity check: the consolidated_codes seed vs. both CODE_METADATA dicts.

Reads docker/postgres/init.sql as text. No database, no network.
"""

import re
from datetime import date
from importlib import import_module
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
INIT_SQL = REPO / "docker" / "postgres" / "init.sql"

import_meta = import_module("scripts.import.import_base_code").CODE_METADATA
consolidate_meta = import_module(
    "scripts.country_modules.russia.consolidation.consolidate"
).CODE_METADATA

# Codes that legitimately exist on one side only. Listed so a new code cannot be skipped silently.
SEED_ONLY = set()  # every seeded code is known to the importer
IMPORT_ONLY = set()
CONSOLIDATE_ONLY = set()  # consolidate.py is a subset of the seed (4 codes)
# Seeded but without an IPS record: KAS_RF's official_url is a publication.pravo.gov.ru act
# (official_url_kind = 'act_publication'), so its pravo nd is None on both sides.
NO_ND_IN_SEED = {"KAS_RF"}

_TOKEN = re.compile(r"'((?:[^']|'')*)'|(NULL)|([,()])", re.S)


def _seed_rows():
    """Return {code: {column: value}} from the consolidated_codes INSERT ... VALUES list."""
    sql = INIT_SQL.read_text(encoding="utf-8")
    head = re.search(
        r"INSERT INTO consolidated_codes \((.*?)\)\s*VALUES(.*?)ON CONFLICT", sql, re.S
    )
    assert head, "consolidated_codes INSERT not found in init.sql"
    columns = [c.strip() for c in head.group(1).split(",")]
    rows, row, depth = [], [], 0
    for m in _TOKEN.finditer(head.group(2)):
        text, null, punct = m.groups()
        if punct == "(":
            depth, row = 1, []
        elif punct == ")":
            depth = 0
            rows.append(dict(zip(columns, row, strict=True)))
        elif depth and punct is None:
            row.append(None if null else text.replace("''", "'"))
    return {r["code"]: r for r in rows}


def _import_flat():
    """Flatten the importer's multi-part entries to {code: (number, date, nd)}."""
    flat = {}
    for code, meta in import_meta.items():
        for part in meta.get("parts", [meta]):
            flat[part.get("code_id", code)] = (
                part["eo_number"] if "eo_number" in part else None,
                part["original_date"],
                part.get("pravo_nd"),
            )
    return flat


SEED = _seed_rows()
IMPORT = _import_flat()


def _nd(url):
    m = re.search(r"[?&]nd=(\d+)", url or "")
    return m.group(1) if m else None


def test_seed_parses_all_codes():
    assert len(SEED) == 23
    assert SEED["GK_RF_2"]["original_eo_number"] == "14-ФЗ"


def test_code_sets_agree_except_listed_exceptions():
    assert set(SEED) - set(IMPORT) == SEED_ONLY
    assert set(IMPORT) - set(SEED) == IMPORT_ONLY
    assert set(consolidate_meta) - set(SEED) == CONSOLIDATE_ONLY


@pytest.mark.parametrize("code", sorted(set(SEED) & set(IMPORT)))
def test_importer_matches_seed(code):
    row = SEED[code]
    number, act_date, nd = IMPORT[code]
    assert number == row["original_eo_number"]
    assert act_date == date.fromisoformat(row["original_date"])
    if code in NO_ND_IN_SEED:
        assert row["official_url_kind"] == "act_publication" and nd is None
    else:
        assert row["official_url_kind"] == "code_record"
        assert nd == _nd(row["official_url"])


@pytest.mark.parametrize("code", sorted(set(SEED) & set(consolidate_meta)))
def test_consolidate_matches_seed(code):
    # consolidate.py CODE_METADATA carries only the founding act number and date, no pravo nd.
    row = SEED[code]
    assert consolidate_meta[code]["eo_number"] == row["original_eo_number"]
    assert consolidate_meta[code]["original_date"] == date.fromisoformat(row["original_date"])
