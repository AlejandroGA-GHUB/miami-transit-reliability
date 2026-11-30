"""Leaving a route out from the stored results must match a rerun from raw that leaves it out."""

import io
import json
from dataclasses import replace

import polars as pl
import pytest
from test_daily import D1, MIAMI, SETTINGS, D, daily
from test_golden_day import NOW, THRESHOLDS, golden_store

import transit_pipeline.remove_route as rr
from transit_pipeline.daily import run_daily
from transit_pipeline.publish import processed_key, published_dates

WITHOUT_1 = replace(THRESHOLDS, not_in_realtime_feed=frozenset({"TROLLEY", "1"}))
TABLES = ("trips", "daily_metrics", "arrivals", "headways", "unmatched_trips")


def table(s, name, d=D) -> pl.DataFrame:
    return pl.read_parquet(io.BytesIO(s.objects[processed_key("miami", f"{name}/service_date={d}/part.parquet")].body))


def record(s, d=D) -> dict:
    return json.loads(s.objects[processed_key("miami", f"runs/service_date={d}.json")].body)


def remove(s, route="1", th=WITHOUT_1, **kw):
    return rr.remove_route(s, MIAMI, th, SETTINGS, route, "test", **kw)


def published():
    s = golden_store()
    daily(s)
    return s


def without_raw(s):
    for k in [k for k in s.objects if k.startswith(("raw/", "archive/"))]:
        del s.objects[k]
    return s


@pytest.mark.parametrize("route", ["1", "3"])  # 1 has judged stops; 3 is a frequent route, with headways
def test_matches_a_rerun_from_raw(route) -> None:
    th = replace(THRESHOLDS, not_in_realtime_feed=frozenset({"TROLLEY", route}))
    expected = golden_store()
    run_daily(expected, MIAMI, th, SETTINGS, NOW)
    s = without_raw(published())
    assert [r["status"] for r in remove(s, route, th)] == ["published", "published"]
    for d in (D, D1):
        for name in TABLES:
            got, want = table(s, name, d), table(expected, name, d)
            assert got.schema == want.schema
            if name == "daily_metrics":  # medians come from stored times, rounded to the second
                delays = ["median_delay_s", "p90_delay_s"]
                for c in delays:
                    diff = (got[c] - want[c]).abs().max()
                    assert got[c].is_null().equals(want[c].is_null()) and (diff is None or diff <= 1.0)
                got, want = got.drop(delays), want.drop(delays)
            assert got.equals(want), (name, d)
        a, b = record(s, d), record(expected, d)
        for k in ("status_counts", "routes_needing_review", "route_scope", "frequent_route_directions", "checks"):
            assert a[k] == b[k], k
        for k in ("stop_estimates", "departures_estimated", "events_uncertain", "timepoints_judged"):
            assert a["arrivals"][k] == b["arrivals"][k], k
        assert a["thresholds"] == b["thresholds"]
        assert a["adjustments"] == [
            {"action": "remove_route", "route": route, "reason": "test", "pipeline_version": a["pipeline_version"]}
        ]


def test_repeating_changes_nothing_and_an_interruption_can_be_finished(monkeypatch) -> None:
    s = published()
    real = s.put

    def failing(key, obj):
        if "daily_metrics" in key:
            raise OSError("upload failed")
        real(key, obj)

    monkeypatch.setattr(s, "put", failing)
    assert {r["status"] for r in remove(s)} == {"error"}  # arrivals written, the rest not
    monkeypatch.setattr(s, "put", real)
    assert {r["status"] for r in remove(s)} == {"published"}
    clean = published()
    remove(clean)
    for name in TABLES:
        assert table(s, name).equals(table(clean, name)), name
    before = dict(s.objects)
    assert {r["status"] for r in remove(s)} == {"unchanged"}
    assert {k: v.body for k, v in s.objects.items()} == {k: v.body for k, v in before.items()}


def test_refuses_what_it_cannot_do_safely() -> None:
    s = published()
    with pytest.raises(ValueError, match="not_in_realtime_feed"):
        remove(s, th=THRESHOLDS)  # new dates would count the route
    bad = table(s, "trips").with_columns(status=pl.lit("observed"))
    buf = io.BytesIO()
    bad.write_parquet(buf)
    key = processed_key("miami", f"trips/service_date={D}/part.parquet")
    s.objects[key] = replace(s.objects[key], body=buf.getvalue())
    first, second = remove(s)
    assert first["status"] == "error" and "don't follow" in first["error"]
    assert second["status"] == "published" and "adjustments" not in record(s)


def test_no_publish_writes_nothing(tmp_path) -> None:
    s = published()
    before = {k: v.body for k, v in s.objects.items()}
    assert {r["status"] for r in remove(s, publish=False, out_dir=tmp_path)} == {"processed"}
    assert {k: v.body for k, v in s.objects.items()} == before
    assert (tmp_path / "miami" / f"runs/service_date={D}.json").exists()


def test_a_rerun_without_its_raw_data_never_replaces_the_published_date() -> None:
    s = published()
    before = {k: v.body for k, v in s.objects.items() if k.startswith("processed/")}
    for k in [k for k in s.objects if k.startswith("raw/") and "2026-11-18" in k]:
        del s.objects[k]  # Nov 17's last hours (the fixture has no data of Nov 18's own)
    results = daily(s, dates=[D])
    assert {r["status"] for r in results} == {"error"} and "covers" in results[0]["error"]
    without_raw(s)
    assert {r["status"] for r in daily(s, dates=[D])} == {"error"}
    assert {k: v.body for k, v in s.objects.items() if k.startswith("processed/")} == before
    assert published_dates(s, "miami") == {str(D), str(D1)}
    full = published()
    assert {r["status"] for r in daily(full, dates=[D])} == {"published"}  # with its raw data, a rerun still works
