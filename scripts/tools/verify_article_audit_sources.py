"""Verify evidence against local copies of the publications cited in the audit."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

from bs4 import BeautifulSoup

FIXTURES = Path(__file__).resolve().parents[1] / "test" / "fixtures"


def normalize(text):
    return " ".join(text.split())


def pdf_articles(path, digest):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected PDF edition: {path}")
    text = subprocess.check_output(["pdftotext", "-layout", str(path), "-"]).decode("utf-8")
    articles = {}
    current = None
    for page, body in enumerate(text.split("\f"), 1):
        for line in body.splitlines():
            match = re.match(r"^\s*Статья\s+(\d+(?:[.-]\d+)*)\.\s", line)
            if match:
                current = match[1]
                if current in articles:
                    raise ValueError(f"Duplicate article {current} in {path}")
                articles[current] = {}
            if current:
                articles[current].setdefault(page, []).append(line)
    return articles


def constitution_articles(path, selector):
    soup = BeautifulSoup(path.read_bytes(), "html.parser", from_encoding="utf-8")
    articles = {}
    for heading in soup.select(selector):
        heading_text = heading.get_text(strip=True)
        match = re.fullmatch(r"Статья\s*(\d+(?:\.\d+)?)\*?", heading_text)
        if not match:
            continue
        number = match[1]
        if heading.sup:
            suffix = heading.sup.get_text(strip=True)
            if number.endswith(suffix):
                number = number[:-len(suffix)] + "." + suffix
        paragraphs = []
        for node in heading.find_next_siblings():
            if node.name in ("h1", "h2", "h3", "footer") or (selector == "p" and
                    re.fullmatch(r"Статья\s*\d+\*?", node.get_text(strip=True))):
                break
            if node.name == "p":
                paragraphs.append(normalize(node.get_text()))
        if paragraphs:
            articles[number] = paragraphs
    return articles


def verify_pdf(path, names):
    checked = 0
    for name in names:
        data = json.loads((FIXTURES / "article_audit" / name).read_text(encoding="utf-8"))
        source = next(iter(data["sources"].values()))
        articles = pdf_articles(path, source["sha256"])
        for case in data["cases"]:
            numbers = [int(x) for x in re.findall(r"\d+", case["locator"])]
            pages = articles.get(case["article"], {})
            text = normalize(" ".join(line for p in range(numbers[0], numbers[-1] + 1)
                                      for line in pages.get(p, [])))
            if normalize(case["evidence"]) not in text:
                raise ValueError(f"{name}, article {case['article']}, {case['locator']}")
            checked += 1
    return checked


def verify_constitution(path, cases, selector):
    articles = constitution_articles(path, selector)
    for case in cases:
        locator = case["locator"]
        part = re.search(r", часть (\d+)", locator)
        point = re.search(r"пункт «([^»]+)»", locator)
        selected = []
        active_part = active_point = None
        for paragraph in articles.get(case["article"], []):
            part_start = re.match(r"^(\d+)\.\s", paragraph)
            point_start = re.match(r"^([а-яё](?:\.?\d+)?)\)", paragraph)
            if part_start:
                active_part, active_point = part_start[1], None
            if point_start:
                active_point = point_start[1].replace(".", "")
            if (not part or active_part == part[1]) and (not point or active_point == point[1].replace(".", "")):
                selected.append(paragraph)
        if normalize(case["evidence"]) not in " ".join(selected):
            raise ValueError(f"{path.name}, {locator}")
    return len(cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--civil", type=Path, required=True)
    parser.add_argument("--labor", type=Path, required=True)
    parser.add_argument("--constitution-2020", type=Path, required=True)
    parser.add_argument("--constitution-2009", type=Path, required=True)
    args = parser.parse_args()
    total = verify_pdf(args.civil, ["civil.json", "civil-history.json"])
    total += verify_pdf(args.labor, ["labor.json", "labor-history.json"])
    controls = json.loads((FIXTURES / "article_audit/constitution.json").read_text(encoding="utf-8"))["cases"]
    total += verify_constitution(args.constitution_2020, controls, "h3")
    pairs = json.loads((FIXTURES / "constitution_editions.json").read_text(encoding="utf-8"))
    for source_id, source in pairs["sources"].items():
        older = source["historical_probe_date"].startswith("2009-")
        controls = [dict(version, article=case["article"]) for case in pairs["cases"]
                    for version in case["versions"] if version["source"] == source_id]
        total += verify_constitution(args.constitution_2009 if older else args.constitution_2020,
                                    controls, "p" if older else "h3")
    print(f"{total} excerpts located in the cited articles of the supplied publications.")
