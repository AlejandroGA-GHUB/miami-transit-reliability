"""Site JSON built from two published golden days (Nov 17 with data, Nov 18 with none collected)."""

import pytest
from test_daily import D1, MIAMI, D, daily
from test_golden_day import golden_store

from transit_pipeline.site_data import build_site_data, dump, load_processed
from transit_pipeline.storage import DirStore


@pytest.fixture(scope="module")
def published():
    s = golden_store()
    assert {r["status"] for r in daily(s)} == {"published"}
    return s


@pytest.fixture(scope="module")
def site(published):
    return build_site_data(load_processed(published, "miami"), MIAMI.timezone)


def test_index_lists_dates_routes_and_thresholds(site) -> None:
    i = site["index.json"]
    assert i["dates"] == [str(D), str(D1)] and i["latest_date"] == str(D1)
    routes = {r["key"]: r for r in i["routes"]}
    assert sorted(routes) == ["1", "2", "3", "TROLLEY"]
    assert routes["1"]["long_name"] == "One" and routes["1"]["file"] == "routes/1.json"
    assert routes["TROLLEY"]["tracked"] is False and routes["3"]["tracked"] is True
    assert i["thresholds"]["on_time_late_s"] == 300 and "not independent" in i["accuracy_source"]


def test_windows_sum_counts_and_recompute_rates(site) -> None:
    w = site["overview.json"]["windows"]
    assert w["1d"]["start"] == w["1d"]["end"] == str(D1)
    # Nov 18 has no collected data: every tracked trip is no_data, so nothing is judged and no rate is shown.
    assert w["1d"]["modes"]["ALL"]["judged"] == 0 and w["1d"]["modes"]["ALL"]["unobserved_rate"] is None
    assert w["1d"]["modes"]["ALL"]["judged_share"] == 0
    seven = w["7d"]["modes"]["ALL"]
    assert (w["7d"]["days_with_data"], seven["judged"], seven["unobserved"]) == (2, 10, 2)
    assert seven["unobserved_rate"] == 0.2 and seven["on_time_rate"] == round(9 / 13, 4)
    assert [x["key"] for x in w["7d"]["routes"]] == ["1", "2", "3"]  # TROLLEY isn't tracked
    assert [d["service_date"] for d in site["overview.json"]["daily"]] == [str(D), str(D1)]


def test_route_file_splits_and_lists_trips(site) -> None:
    r1 = site["routes/1.json"]
    tod = r1["trip_detail"]["30d"]["time_of_day"]
    bands = {b["band"]: b["scheduled"] for b in tod}
    # T1 06:00, T5 08:00 and T7 (morning) on both days; T2 at 24:50 counts as night.
    assert bands["night"] == 2 and tod[-1]["label"] == "10 PM and later"
    assert [d["service_date"] for d in r1["daily"]] == [str(D), str(D1)] and r1["trip_detail_days"] == 2
    assert {d["direction_id"] for d in r1["trip_detail"]["30d"]["directions"]} >= {"0"}
    r2 = site["routes/2.json"]
    assert [(t["trip_id"], t["start_local"], t["kind"]) for t in r2["trip_list"]] == [
        ("T3", "2026-11-17T07:00:00-05:00", "unobserved")
    ]
    r3 = site["routes/3.json"]
    assert [t["trip_id"] for t in r3["trip_list"] if t["kind"] == "unobserved"] == ["T13"]
    assert [(h["direction_id"], h["headways"], h["bunched"], h["gaps"]) for h in r3["headways"]] == [
        ("0", 4, 1, 1),
        ("0", 0, 0, 0),  # Nov 18: frequent by schedule, nothing collected
    ]


def test_trip_detail_agrees_with_the_daily_metrics(site) -> None:
    """The trips table and daily_metrics are separate outputs: their counts must agree for every window."""
    o = site["overview.json"]
    for w in ("1d", "7d", "30d"):
        for key, detail in o["trip_detail"][w].items():
            daily = o["windows"][w]["modes"][key]
            for c in ("scheduled", "observed", "canceled", "unobserved", "no_data", "not_tracked"):
                assert detail["totals"][c] == daily[c], (w, key, c)
            for c in ("timepoints_judged", "on_time", "early", "late"):
                assert detail["totals"][c] == daily[c], (w, key, c)
            assert sum(b["scheduled"] for b in detail["time_of_day"]) == daily["scheduled"]
    for r in site["index.json"]["routes"]:
        rf = site[r["file"]]
        if rf["trip_detail"]["30d"] and rf["windows"]["30d"]:
            assert rf["trip_detail"]["30d"]["totals"]["on_time"] == rf["windows"]["30d"]["on_time"]


def test_day_files_match_the_windows(site) -> None:
    """A picked day shows the same figures as the window that covers only that day."""
    o = site["overview.json"]
    latest = site[f"days/{D1}.json"]
    assert latest["window"] == o["windows"]["1d"] and latest["trip_detail"] == o["trip_detail"]["1d"]
    first = site[f"days/{D}.json"]
    assert first["window"]["modes"]["ALL"]["judged"] == 10 and first["window"]["modes"]["ALL"]["unobserved"] == 2
    assert [r["key"] for r in first["window"]["routes"]] == ["1", "2", "3"]  # TROLLEY isn't tracked
    per_route = site[f"days/{D1}-routes.json"]["routes"]
    assert sorted(per_route) == ["1", "2", "3"]
    for k, detail in per_route.items():
        assert detail == site[f"routes/{k}.json"]["trip_detail"]["1d"]


def test_flags_name_the_route_riders_know(published) -> None:
    p = load_processed(published, "miami")
    day = p.metrics.filter(p.metrics["service_date"] == D)
    route_id = day.filter(day["key"] == "3")["route_id"][0]
    flag = {"check": "unobserved_rate_jump", "previous": 0.1, "today": 0.4}
    p.runs[str(D)]["checks"]["flags"] = [{**flag, "route_id": route_id}, {**flag, "route_id": "ALL_RAIL"}]
    flags = build_site_data(p, MIAMI.timezone)["feed-health.json"]["daily"][0]["flags"]
    assert [f["key"] for f in flags] == ["3", "ALL_RAIL"]


def test_frequent_and_feed_health(site) -> None:
    (fd,) = site["frequent.json"]["route_directions"]
    assert (fd["key"], fd["window_7d"]["headways"], fd["window_7d"]["bunching_rate"]) == ("3", 4, 0.25)
    # Nov 18 is low coverage (too few of R3's trips observed): kept in "daily", left out of the window.
    w = fd["window_7d"]
    assert (w["days"], w["days_used"], w["low_coverage_days"]) == (2, 1, 1)
    h = {x["service_date"]: x for x in site["feed-health.json"]["daily"]}
    vp = h[str(D)]["collector"]["vehicle-positions"]
    assert vp["expected"] == 632 and vp["failed"] == 0  # from the real collection start, Nov 17 20:39 UTC
    assert h[str(D)]["unmatched_trip_ids"] == 1 and h[str(D)]["accuracy"]["leave_one_out"]["n"] > 0


def test_site_data_is_byte_identical_and_reads_local_folders(published, site, tmp_path) -> None:
    again = build_site_data(load_processed(published, "miami"), MIAMI.timezone)
    assert all(dump(site[k]) == dump(again[k]) for k in site) and site.keys() == again.keys()

    for key, obj in published.objects.items():  # mirror processed/ into a local folder
        if key.startswith("processed/"):
            path = tmp_path / key.removeprefix("processed/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(obj.body)
    local = build_site_data(load_processed(DirStore(tmp_path, strip="processed/"), "miami"), MIAMI.timezone)
    assert dump(local["overview.json"]) == dump(site["overview.json"])
    assert local["index.json"]["routes"][0]["long_name"] is None  # the schedule zip isn't in the folder


def test_dir_store_is_read_only(tmp_path) -> None:
    (tmp_path / "miami").mkdir()
    (tmp_path / "miami" / "x.json").write_text("{}")
    s = DirStore(tmp_path, strip="processed/")
    assert [o.key for o in s.list("processed/miami/")] == ["processed/miami/x.json"]
    assert s.exists("processed/miami/x.json") and not s.exists("other/x.json")
    with pytest.raises(PermissionError):
        s.put("processed/miami/y.json", None)
