from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import polars as pl
from gtfs_fixture import gtfs_zip
from hypothesis import given, settings
from hypothesis import strategies as st

from transit_pipeline.config import Thresholds
from transit_pipeline.match import (
    STATUSES,
    CapturedMinutes,
    canceled_trip_ids,
    classify_trips,
    trip_observations,
    unmatched_trip_ids,
)
from transit_pipeline.realtime import TU_SCHEMA, VP_SCHEMA
from transit_pipeline.schedule import load_feed, scheduled_trips

NY = ZoneInfo("America/New_York")
D = date(2026, 11, 17)
SCHED = scheduled_trips(load_feed(gtfs_zip()), D, NY)  # T1 06:00-06:30, T2 24:50-25:10, T3 07:00-07:20 (EST)
T1_START = datetime(2026, 11, 17, 11, 0, tzinfo=UTC)


def vp(trip_id, minute_offsets, *, start=T1_START, seq_step=1, move=0.002, start_date="20261117", vehicle="V1"):
    rows = []
    for i, m in enumerate(minute_offsets):
        t = start + timedelta(minutes=m)
        rows.append(
            {
                "snapshot_utc": t, "feed_ts": int(t.timestamp()), "vehicle_id": vehicle, "trip_id": trip_id,
                "route_id": "R1", "direction_id": 0, "start_date": start_date, "start_time": None,
                "trip_schedule_relationship": "SCHEDULED", "lat": 25.77 + i * move, "lon": -80.19,
                "bearing": None, "speed": None, "current_stop_sequence": 1 + i * seq_step, "stop_id": None,
                "current_status": None, "ts": int(t.timestamp()),
            }
        )  # fmt: skip
    return pl.DataFrame(rows, schema=VP_SCHEMA, orient="row")


def tu(trip_id, relationship="CANCELED", start_date="20261117", minute=0):
    row = {
        "snapshot_utc": T1_START + timedelta(minutes=minute), "feed_ts": 0,
        "trip_id": trip_id, "route_id": "R1", "direction_id": 0,
        "start_date": start_date, "start_time": None, "schedule_relationship": relationship,
        "vehicle_id": None, "ts": None, "stop_time_updates": 0,
    }  # fmt: skip
    return pl.DataFrame([row], schema=TU_SCHEMA, orient="row")


ALL_DAY = CapturedMinutes(T1_START - timedelta(hours=6) + timedelta(minutes=i) for i in range(24 * 60))


DEFAULTS = Thresholds()


def classify(vp_df, tu_df=None, captured=ALL_DAY, t=DEFAULTS):
    tu_df = tu_df if tu_df is not None else pl.DataFrame(schema=TU_SCHEMA)
    out = classify_trips(SCHED, trip_observations(vp_df, D), canceled_trip_ids(tu_df, D, SCHED), captured, t)
    return {r["trip_id"]: r for r in out.iter_rows(named=True)}


def test_observed_requires_enough_reports_and_progress() -> None:
    r = classify(vp("T1", [0, 2, 4, 6]))
    assert r["T1"]["status"] == "observed" and r["T1"]["n_reports"] == 4 and not r["T1"]["seen_briefly"]
    stuck = classify(vp("T1", [0, 2, 4, 6], seq_step=0, move=0))
    assert stuck["T1"]["status"] == "unobserved" and stuck["T1"]["seen_briefly"]
    brief = classify(vp("T1", [0, 2]))
    assert brief["T1"]["status"] == "unobserved" and brief["T1"]["seen_briefly"]


def test_moving_without_stop_sequence_still_counts_as_progress() -> None:
    r = classify(vp("T1", [0, 2, 4, 6], seq_step=0, move=0.001))  # ~330 m north
    assert r["T1"]["status"] == "observed"


def test_repeated_reports_across_snapshots_count_once() -> None:
    same = vp("T1", [0, 0, 0, 5])  # identical vehicle timestamp seen in three snapshots
    obs = trip_observations(same, D)
    assert obs.row(0, named=True)["n_reports"] == 2


def test_reports_count_once_per_vehicle_per_minute_for_the_observed_rule() -> None:
    # Three new positions within one minute (20 s polling): enough reports, but seen for only a minute.
    fast = classify(vp("T1", [0, 1 / 3, 2 / 3]))
    assert fast["T1"]["n_reports"] == 3 and fast["T1"]["n_report_minutes"] == 1
    assert fast["T1"]["status"] == "unobserved" and fast["T1"]["seen_briefly"]
    # Spread over three minutes it is observed, as with 60 s polling.
    spread = classify(vp("T1", [0, 1 / 3, 1, 4 / 3, 2]))
    assert spread["T1"]["n_report_minutes"] == 3 and spread["T1"]["status"] == "observed"
    # At 60 s polling the two counts are the same.
    once = trip_observations(vp("T1", [0, 2, 4, 6]), D).row(0, named=True)
    assert once["n_reports"] == once["n_report_minutes"] == 4


def test_reports_for_other_service_dates_are_ignored() -> None:
    r = classify(vp("T1", [0, 2, 4, 6], start_date="20261116"))
    assert r["T1"]["status"] == "unobserved" and r["T1"]["n_reports"] == 0


def test_canceled_unobserved_and_no_data() -> None:
    r = classify(vp("T1", [0, 2, 4, 6]), tu("T2"))
    assert (r["T1"]["status"], r["T2"]["status"], r["T3"]["status"]) == ("observed", "canceled", "unobserved")
    assert r["T2"]["canceled_in_feed"]

    gap = CapturedMinutes([])  # collector captured nothing
    r = classify(vp("T1", [0, 2, 4, 6]), captured=gap)
    assert r["T1"]["status"] == "observed"  # positive evidence beats a collector gap
    assert r["T3"]["status"] == "no_data" and r["T3"]["collector_coverage"] == 0.0


def test_observed_beats_canceled() -> None:
    r = classify(vp("T1", [0, 2, 4, 6]), tu("T1"))
    assert r["T1"]["status"] == "observed" and r["T1"]["canceled_in_feed"]


def updates(*steps, trip="T1"):
    """Trip updates for one trip: (minutes from its 06:00 start, relationship)."""
    return pl.concat([tu(trip, relationship, minute=m) for m, relationship in steps])


def test_a_cancellation_withdrawn_before_the_start_does_not_count() -> None:
    # Overnight, the feed repeats the previous day's cancellations under the new date and clears them by morning.
    back = updates((-300, "CANCELED"), (-240, "CANCELED"), (-60, "SCHEDULED"))
    r = classify(vp("T3", [0, 2]), back)["T1"]
    assert r["status"] == "unobserved" and r["cancellation_withdrawn"]
    assert not r["canceled_in_feed"] and r["canceled_first_seen_utc"] is None
    ran = classify(vp("T1", [0, 2, 4, 6]), back)["T1"]
    assert ran["status"] == "observed" and ran["cancellation_withdrawn"] and not ran["canceled_in_feed"]


def test_a_cancellation_that_was_not_withdrawn_in_time_stands() -> None:
    none = vp("T3", [0, 2])
    vanished = classify(none, updates((-300, "SCHEDULED"), (-240, "CANCELED")))["T1"]  # then no more updates
    too_late = classify(none, updates((-30, "CANCELED"), (0, "SCHEDULED")))["T1"]
    after_start = classify(none, updates((-30, "SCHEDULED"), (5, "CANCELED"), (10, "SCHEDULED")))["T1"]
    for r in (vanished, too_late, after_start):
        assert r["status"] == "canceled" and r["canceled_in_feed"] and not r["cancellation_withdrawn"]
    assert after_start["canceled_first_seen_utc"] == T1_START + timedelta(minutes=5)


def test_a_trip_canceled_again_counts_from_the_second_cancellation() -> None:
    again = updates((-300, "CANCELED"), (-200, "SCHEDULED"), (-40, "CANCELED"), (-35, "CANCELED"))
    r = classify(vp("T3", [0, 2]), again)["T1"]
    assert r["status"] == "canceled" and not r["cancellation_withdrawn"]
    assert r["canceled_first_seen_utc"] == T1_START - timedelta(minutes=40)


def test_unmatched_trip_ids_are_reported() -> None:
    obs = trip_observations(pl.concat([vp("T1", [0, 2, 4]), vp("GHOST-ID", [0, 2, 4])]), D)
    assert unmatched_trip_ids(obs, SCHED)["trip_id"].to_list() == ["GHOST-ID"]


def test_captured_minutes_share() -> None:
    c = CapturedMinutes([T1_START + timedelta(minutes=m) for m in (0, 1, 2, 4)])
    assert c.share(T1_START, T1_START + timedelta(minutes=4)) == 4 / 5
    assert c.share(T1_START + timedelta(minutes=10), T1_START + timedelta(minutes=19)) == 0


@settings(max_examples=60, deadline=None)
@given(
    st.dictionaries(st.sampled_from(["T1", "T2", "T3"]), st.lists(st.integers(0, 40), max_size=6)),
    st.sets(st.sampled_from(["T1", "T2", "T3"])),
    st.floats(0, 1),
)
def test_every_trip_gets_exactly_one_status(reports, canceled, coverage_cut) -> None:
    frames = [vp(t, mins) for t, mins in reports.items() if mins]
    vp_df = pl.concat(frames) if frames else pl.DataFrame(schema=VP_SCHEMA)
    tu_df = pl.concat([tu(t) for t in canceled]) if canceled else None
    r = classify(vp_df, tu_df, t=Thresholds(min_trip_collector_coverage=coverage_cut))
    assert set(r) == {"T1", "T2", "T3"}
    assert all(row["status"] in STATUSES for row in r.values())
    assert all(0.0 <= row["collector_coverage"] <= 1.0 for row in r.values())


def test_routes_outside_the_realtime_feed_are_not_tracked_not_unobserved() -> None:
    t = Thresholds(not_in_realtime_feed=frozenset({"2"}))  # fixture route R2 has short name "2"
    r = classify(vp("T1", [0, 2, 4, 6]), t=t)
    assert r["T3"]["status"] == "not_tracked"
    assert r["T1"]["status"] == "observed"


def test_a_not_tracked_route_is_left_out_whole_even_where_trips_report() -> None:
    # Counting only its reporting trips would add the route's successes and none of its misses.
    t = Thresholds(not_in_realtime_feed=frozenset({"1"}))
    r = classify(vp("T1", [0, 2, 4, 6]), t=t)
    assert r["T1"]["status"] == "not_tracked" and r["T1"]["n_reports"] == 4
    assert r["T2"]["status"] == "not_tracked"
