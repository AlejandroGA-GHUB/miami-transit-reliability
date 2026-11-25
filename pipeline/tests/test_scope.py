import io
import json
import zipfile
from datetime import UTC, date, datetime

import polars as pl

from transit_pipeline.agencies import AGENCIES
from transit_pipeline.checks import route_day_types
from transit_pipeline.config import Thresholds
from transit_pipeline.daily import comparison_metrics
from transit_pipeline.scope import RouteList, route_alerts, route_scope, select_route_list
from transit_pipeline.site_data import under_review
from transit_pipeline.storage import MemoryStore, StoredObject

D = date(2026, 12, 3)
FINAL = datetime(2026, 12, 4, 12, 15, tzinfo=UTC)
TH = Thresholds(not_in_realtime_feed=frozenset({"TROLLEY"}))


def trips(spec: dict[str, list[str]]) -> pl.DataFrame:
    """{route short name: statuses} with no route left out; route_id = "r" + short name."""
    rows = [(f"r{r}", r, s) for r, statuses in spec.items() for s in statuses]
    return pl.DataFrame(rows, schema=["route_id", "route_short_name", "status"], orient="row")


def listing(*short_names: str, fetched: datetime = FINAL) -> RouteList:
    return RouteList("k", "sha", fetched, frozenset(f"r{s}" for s in short_names), frozenset(short_names))


def record(service_date: date, scope: dict | None = None, review: list[str] | None = None) -> dict:
    return {"service_date": service_date.isoformat(), "route_scope": scope, "routes_needing_review": review or []}


def test_routes_missing_from_the_route_list_and_config_exceptions_are_left_out() -> None:
    t = trips({"1": ["observed", "unobserved"], "CITY": ["unobserved"], "TROLLEY": ["unobserved"]})
    left_out, scope = route_scope(t, listing("1", "TROLLEY"), TH, [], D)
    assert left_out == {"CITY", "TROLLEY"}
    assert scope["not_in_route_list"] == ["CITY"] and scope["config_not_tracked"] == ["TROLLEY"]


def test_without_a_route_list_only_the_config_applies() -> None:
    # Dates before the route list was collected keep their published answer.
    left_out, scope = route_scope(trips({"CITY": ["unobserved"], "TROLLEY": ["unobserved"]}), None, TH, [], D)
    assert left_out == {"TROLLEY"} and scope["route_list"] is None


def test_a_route_joins_after_three_consecutive_well_observed_days_and_stays() -> None:
    good = trips({"TROLLEY": ["observed"] * 9 + ["unobserved"]})  # 90% observed
    lst = listing("TROLLEY")
    history: list[dict] = []
    for day in (1, 2):
        left_out, scope = route_scope(good, lst, TH, history, date(2026, 12, day))
        assert "TROLLEY" in left_out
        history.insert(0, record(date(2026, 12, day), scope))
    left_out, scope = route_scope(good, lst, TH, history, D)
    assert left_out == set() and scope["auto_tracked"] == {"TROLLEY": "2026-12-03"}

    # Later bad days keep it tracked: it is a real route now, and silence is counted as unobserved.
    history.insert(0, record(D, scope))
    left_out, scope = route_scope(trips({"TROLLEY": ["unobserved"] * 10}), lst, TH, history, date(2026, 12, 4))
    assert left_out == set()


def test_a_partial_rollout_waits_for_review() -> None:
    partial = trips({"TROLLEY": ["observed"] * 5 + ["unobserved"] * 5})  # 50% observed
    history = [record(date(2026, 12, d), route_scope(partial, None, TH, [], date(2026, 12, d))[1]) for d in (2, 1)]
    left_out, scope = route_scope(partial, None, TH, history, D)
    assert left_out == {"TROLLEY"} and scope["candidate_shares"] == {"TROLLEY": 0.5}


def test_alerts_fire_once_per_event() -> None:
    lst = listing("1", "2", "TROLLEY")
    t = trips({"1": ["unobserved"] * 6, "TROLLEY": ["observed", "unobserved"]})
    _, scope = route_scope(t, lst, TH, [], D)
    meta = {"service_date": D.isoformat(), "routes_needing_review": ["1"], "route_scope": scope}
    kinds = {(a["alert"], a.get("route")) for a in route_alerts(meta, [], FINAL)}
    assert kinds == {("route_not_reporting", "1"), ("not_tracked_route_reporting", "TROLLEY")}

    # The next day the same situation raises nothing.
    history = [record(D, scope, ["1"])]
    next_meta = {**meta, "service_date": "2026-12-04"}
    assert route_alerts(next_meta, history, FINAL) == []


def test_route_list_changes_and_a_stale_list_raise_alerts() -> None:
    _, before = route_scope(trips({"1": ["observed"]}), listing("1", "2"), TH, [], date(2026, 12, 2))
    old = datetime(2026, 12, 1, 9, 15, tzinfo=UTC)
    _, today = route_scope(trips({"1": ["observed"]}), listing("1", "3", fetched=old), TH, [], D)
    meta = {"service_date": D.isoformat(), "routes_needing_review": [], "route_scope": today}
    alerts = route_alerts(meta, [record(date(2026, 12, 2), before)], FINAL)
    assert [(a["alert"], a.get("route")) for a in alerts] == [
        ("route_list_added", "3"),
        ("route_list_removed", "2"),
        ("route_list_stale", None),
    ]


def test_the_route_list_used_is_the_newest_fetched_before_the_date_was_final() -> None:
    store = MemoryStore()
    body = json.dumps({"data": {"routes": [{"id": "r1", "shortName": "1"}]}}).encode()
    for name in ("2026-12-03T091500Z", "2026-12-04T091500Z", "2026-12-05T091500Z"):
        store.objects[f"swiftly/miami/routes/{name}.json"] = StoredObject(body)
    chosen = select_route_list(store, "miami", FINAL)
    assert chosen is not None and chosen.key.endswith("2026-12-04T091500Z.json")
    assert chosen.short_names == {"1"} and chosen.route_ids == {"r1"}
    assert select_route_list(store, "miami", datetime(2026, 12, 1, tzinfo=UTC)) is None


def gtfs_zip() -> bytes:
    files = {
        "routes.txt": "route_id,route_short_name,route_type\nBUS,10,3\nMOVER,MMI,0\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        "WK,1,1,1,1,1,0,0,20261101,20270101\nSUN,0,0,0,0,0,0,1,20261101,20270101\n",
        # Thanksgiving: the bus runs its Sunday service, the mover keeps its weekday service.
        "calendar_dates.txt": "service_id,date,exception_type\nSUN,20261126,1\nWKB,20261126,2\n",
        "trips.txt": "route_id,service_id,trip_id\nBUS,WKB,b1\nBUS,SUN,b2\nBUS,SUN,b3\nMOVER,WK,m1\nMOVER,WK,m2\n",
    }
    files["calendar.txt"] += "WKB,1,1,1,1,1,0,0,20261101,20270101\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue()


def test_holiday_day_types_are_per_route() -> None:
    types = route_day_types(gtfs_zip(), date(2026, 11, 26))
    assert types["BUS"] == "sunday" and types["MOVER"] == "weekday"
    assert types["ALL_BUS"] == "sunday" and types["ALL_MOVER"] == "weekday"
    assert route_day_types(gtfs_zip(), date(2026, 11, 25))["BUS"] == "weekday"


def test_each_route_is_compared_with_its_last_day_of_the_same_type() -> None:
    store = MemoryStore()
    for d, rate in (("2026-11-22", 0.1), ("2026-11-25", 0.3)):
        m = pl.DataFrame({"route_id": ["BUS", "MOVER"], "judged": [50, 50], "unobserved_rate": [rate, rate]})
        buf = io.BytesIO()
        m.with_columns(service_date=pl.lit(date.fromisoformat(d))).write_parquet(buf)
        store.objects[f"processed/miami/daily_metrics/service_date={d}/part.parquet"] = StoredObject(buf.getvalue())
    history = [
        {"service_date": "2026-11-25", "route_day_types": {"BUS": "weekday", "MOVER": "weekday"}},
        {"service_date": "2026-11-22"},  # older record without day types: a Sunday
    ]
    prev = comparison_metrics(store, AGENCIES["miami"], {"BUS": "sunday", "MOVER": "weekday"}, history)
    assert prev is not None
    got = {r["route_id"]: str(r["service_date"]) for r in prev.iter_rows(named=True)}
    assert got == {"BUS": "2026-11-22", "MOVER": "2026-11-25"}


def test_the_site_shows_the_rate_without_routes_under_review() -> None:
    day = pl.DataFrame(
        {
            "service_date": [D] * 3,
            "route_id": ["ALL", "r1", "r2"],
            "key": ["ALL", "1", "2"],
            "judged": [100, 20, 80],
            "unobserved": [28, 20, 8],
        }
    )
    assert under_review(day, ["1"]) == {
        "service_date": D,
        "routes": ["1"],
        "trips": 20,
        "unobserved_rate_without": 0.1,
    }
    assert under_review(day, []) is None
