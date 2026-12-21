"""Conformance of the country rendering rules shared with the MCP server."""

import json
import re
from pathlib import Path

import pytest


COUNTRIES = Path(__file__).resolve().parents[2] / "config" / "countries"
CONFIGS = sorted(COUNTRIES.glob("[A-Z][A-Z].json"))
GROUPS = {"editorialNotes", "amendmentNotes", "repealNotices", "historyNotes"}
FLAGS = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}


def test_russian_config_exists():
    assert COUNTRIES.joinpath("RU.json").is_file()


@pytest.mark.parametrize("path", CONFIGS, ids=lambda path: path.stem)
def test_country_rendering_patterns(path):
    config = json.loads(path.read_text(encoding="utf-8"))
    assert set(config) == {"locale", "patterns"}
    assert isinstance(config["locale"], str) and config["locale"]
    assert set(config["patterns"]) == GROUPS

    for group, rules in config["patterns"].items():
        assert isinstance(rules, list), group
        for rule in rules:
            assert set(rule) == {"pattern", "flags", "mustMatch", "mustNotMatch"}
            assert isinstance(rule["pattern"], str) and rule["pattern"]
            assert isinstance(rule["flags"], str) and re.fullmatch(r"i?m?s?", rule["flags"])
            flags = re.NOFLAG
            for flag in rule["flags"]:
                flags |= FLAGS[flag]
            pattern = re.compile(rule["pattern"], flags)
            for field, expected in (("mustMatch", True), ("mustNotMatch", False)):
                samples = rule[field]
                assert isinstance(samples, list) and samples
                for sample in samples:
                    assert isinstance(sample, str)
                    assert bool(pattern.search(sample)) == expected, (group, field, sample)
