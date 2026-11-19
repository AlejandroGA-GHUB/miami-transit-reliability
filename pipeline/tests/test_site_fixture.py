"""Contract between the pipeline and the dashboard: site/src/fixtures/golden is the site data built from the
golden days. The site's tests render it, so if the JSON shape changes here, this test fails until the fixture
is regenerated (REGEN_SITE_FIXTURE=1 pytest tests/test_site_fixture.py) and the site is updated to match."""

import os
from pathlib import Path

from test_daily import MIAMI, daily
from test_golden_day import golden_store

import transit_pipeline.run as run_module
from transit_pipeline.site_data import build_site_data, dump, load_processed

FIXTURE = Path(__file__).resolve().parents[2] / "site" / "src" / "fixtures" / "golden" / "miami"


def golden_site_files() -> dict[str, bytes]:
    store = golden_store()
    assert {r["status"] for r in daily(store)} == {"published"}
    return {rel: dump(obj) for rel, obj in build_site_data(load_processed(store, "miami"), MIAMI.timezone).items()}


def test_site_fixture_matches_the_pipeline(monkeypatch) -> None:
    # Run records name the code's git SHA, which differs per commit and per checkout: pin it for the fixture.
    monkeypatch.setattr(run_module, "pipeline_version", lambda: "golden-fixture")
    files = golden_site_files()
    if os.environ.get("REGEN_SITE_FIXTURE"):
        for rel, data in files.items():
            (FIXTURE / rel).parent.mkdir(parents=True, exist_ok=True)
            (FIXTURE / rel).write_bytes(data)
    on_disk = {p.relative_to(FIXTURE).as_posix(): p.read_bytes() for p in FIXTURE.rglob("*.json")}
    assert on_disk.keys() == files.keys()
    for rel, data in files.items():
        assert on_disk[rel] == data, f"{rel} differs: regenerate the site fixture"
