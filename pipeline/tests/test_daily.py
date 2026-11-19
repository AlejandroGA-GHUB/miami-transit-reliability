"""The nightly job end to end on the golden day (spec phase 4: catch-up of a skipped day)."""

import json
from datetime import UTC, date, datetime

from test_golden_day import NOW, THRESHOLDS, golden_store

from transit_pipeline.agencies import AGENCIES
from transit_pipeline.config import DailySettings
from transit_pipeline.daily import run_daily
from transit_pipeline.publish import processed_key, published_dates

MIAMI = AGENCIES["miami"]
D, D1 = date(2026, 11, 17), date(2026, 11, 18)
SETTINGS = DailySettings(first_service_date=D, max_dates_per_run=7)


def daily(store, now=NOW, **kw):
    return run_daily(store, MIAMI, THRESHOLDS, SETTINGS, now, **kw)


def test_publishes_every_pending_date_then_finds_nothing() -> None:
    s = golden_store()
    results = daily(s)  # NOW is Nov 19 7 AM ET: Nov 17 and Nov 18 are final
    assert [(r["service_date"], r["status"]) for r in results] == [(str(D), "published"), (str(D1), "published")]
    assert results[0]["scheduled"] == 11 and results[0]["unobserved_rate"] == 2 / 10
    assert published_dates(s, "miami") == {str(D), str(D1)}
    record = json.loads(s.objects[processed_key("miami", f"runs/service_date={D}.json")].body)
    assert record["checks"]["errors"] == [] and record["checks"]["independent_scheduled_trips"] == 12
    assert set(record["outputs"]) == {
        f"{t}/service_date={D}/part.parquet"
        for t in ("trips", "daily_metrics", "unmatched_trips", "arrivals", "headways")
    }
    assert daily(s)[0]["status"] == "nothing-pending"


def test_a_skipped_day_is_caught_up() -> None:
    s = golden_store()
    assert daily(s, dates=[D1])[0]["status"] == "published"  # as if the night for Nov 17 never ran
    results = daily(s)
    assert [(r["service_date"], r["status"]) for r in results] == [(str(D), "published")]
    assert published_dates(s, "miami") == {str(D), str(D1)}


def test_dates_that_are_not_final_wait_for_a_later_night() -> None:
    s = golden_store()
    early = datetime(2026, 11, 18, 6, tzinfo=UTC)  # 1 AM ET: Nov 17's last trips are still running
    assert [r["status"] for r in daily(s, now=early)] == ["not-final"]
    assert published_dates(s, "miami") == set()


def test_failed_checks_block_publishing(monkeypatch) -> None:
    import transit_pipeline.daily as daily_mod

    real = daily_mod.run_checks
    monkeypatch.setattr(daily_mod, "run_checks", lambda *a, **k: {**real(*a, **k), "errors": ["forced"]})
    s = golden_store()
    results = daily(s)
    assert {r["status"] for r in results} == {"check-failed"} and results[0]["errors"] == ["forced"]
    assert not any(k.startswith("processed/") for k in s.objects)


def test_no_publish_writes_nothing_to_the_store(tmp_path) -> None:
    s = golden_store()
    results = daily(s, dates=[D], publish=False, out_dir=tmp_path)
    assert results[0]["status"] == "processed"
    assert not any(k.startswith("processed/") for k in s.objects)
    assert (tmp_path / "miami" / f"runs/service_date={D}.json").exists()
