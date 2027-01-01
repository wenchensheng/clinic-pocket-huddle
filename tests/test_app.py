import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def test_app_json_covers_every_demo_date_and_is_out_of_sample():
    meta = json.loads((DOCS / "data" / "meta.json").read_text())
    assert meta["synthetic"] is True
    assert meta["default_date"] == meta["demo_dates"][-1] == meta["data_end"]
    assert meta["demo_dates"][0] >= meta["model"]["holdout_period"][0], "on-screen scores must come from the holdout"
    for c in meta["clinics"]:
        d = json.loads((DOCS / "data" / f"clinic_{c['clinic_id']}.json").read_text())
        assert set(d["days"]) == set(meta["demo_dates"])
        for date, day in d["days"].items():
            assert day["yesterday"]["date"] < date
            assert day["summary"]["booked"] == len(day["appts"])
            assert day["summary"]["booked"] + day["summary"]["open"] == day["summary"]["template_slots"]
            assert all(len(r) == len(d["appt_cols"]) for r in day["appts"])
        assert len(d["weekly"]["week_start"]) >= 12


def test_pwa_files_use_relative_paths():
    man = json.loads((DOCS / "manifest.webmanifest").read_text())
    assert man["display"] == "standalone" and man["scope"] == "./" and man["start_url"].startswith("./")
    for icon in man["icons"]:
        assert not icon["src"].startswith("/") and (DOCS / icon["src"]).exists()
    html = (DOCS / "index.html").read_text()
    for ref in re.findall(r'(?:href|src)="([^"]+)"', html):
        assert not ref.startswith("/"), f"absolute path breaks the /clinic-pocket-huddle/ subpath: {ref}"
        assert (DOCS / ref).exists(), ref
    assert 'name="apple-mobile-web-app-capable"' in html and 'rel="apple-touch-icon"' in html
    sw = (DOCS / "sw.js").read_text()
    assets = re.findall(r'"\./([^"]*)"', sw)
    for a in assets:
        assert a == "" or (DOCS / a).exists(), f"service worker precaches a missing file: {a}"


def test_repo_text_stays_generic():
    """Project files (not venvs, caches or generated raw data) never name a real employer, its systems, or unused tools."""
    banned = re.compile(r"northwell|soarian|sunrise|touchworks|teladoc|power ?bi|\bsas\b|snowflake|azure|\baws\b", re.IGNORECASE)
    skip = {".venv", "venv", ".git", ".pytest_cache", "__pycache__", "data", "tests"}
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT).parts
        if skip.intersection(rel[:1] + tuple(x for x in rel if x.startswith("."))) or not p.is_file():
            continue
        if p.suffix in {".py", ".sql", ".md", ".html", ".js", ".css", ".json", ".webmanifest", ".ipynb", ".txt"}:
            assert not banned.search(p.read_text(errors="ignore")), p
