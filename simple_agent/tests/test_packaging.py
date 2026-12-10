"""Regression tests for fresh-clone packaging."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_requirements_cover_third_party_imports():
    declared = {
        re.split(r"[\[<>=~! ]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")
        for line in (ROOT / "requirements.txt").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    }
    # import name -> distribution name, for modules the code imports directly
    required = {"bs4": "beautifulsoup4", "httpx": "httpx", "numpy": "numpy", "pypdf": "pypdf"}
    for module, dist in required.items():
        assert dist in declared, f"{module} is imported but {dist} is missing from requirements.txt"


def test_bundled_examples_are_tracked_and_well_formed():
    # `reports/` is gitignored, so examples must live in a tracked directory.
    for slug in ("batteries", "nvda", "amd"):
        data = json.loads((ROOT / "web" / "examples" / f"{slug}.json").read_text())
        assert data["query"] and data["sources"]
        assert (ROOT / "web" / "examples" / f"{slug}.md").read_text().strip()
