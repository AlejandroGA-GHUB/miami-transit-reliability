"""Golden day: a full hand-built service day with known answers, run through the real pipeline."""

import math
from datetime import UTC, date, datetime, timedelta

import polars as pl
from google.transit import gtfs_realtime_pb2 as rt
from gtfs_fixture import FILES, gtfs_zip

from transit_pipeline.agencies import AGENCIES
from transit_pipeline.config import Thresholds
from transit_pipeline.run import process_service_date, write_outputs
from transit_pipeline.storage import MemoryStore, StoredObject

D = date(2026, 11, 17)  # Tuesday
NOW = datetime(2026, 11, 19, 12, tzinfo=UTC)

# Fixture plus: T5 (R1, 08:00-08:20 EST) inside a collector gap, T6 on route "TROLLEY" (not in the RT feed),
# T7 (R1) running 8 minutes late, and R3: a frequent route (every 10 min, 09:00-09:50 EST) where T10 runs
# 8 minutes late and bunches with T11, and T13 is a ghost whose missing bus leaves a gap before T14 (1 min late).
# These trips run stop A -> B (timepoint, +15 min) -> C (+30 min) north along shape S1 at constant speed;
# T1 (from the base fixture) has B untimed.
R3_TRIPS = {"T10": (9, 0), "T11": (9, 10), "T12": (9, 20), "T13": (9, 30), "T14": (9, 40), "T15": (9, 50)}


def _bus_stop_times(trip: str, hh: int, mm: int) -> str:
    end_h, end_m = hh + (mm + 30) // 60, (mm + 30) % 60
    mid_h, mid_m = hh + (mm + 15) // 60, (mm + 15) % 60
    return (
        f"{trip},{hh:02d}:{mm:02d}:00,{hh:02d}:{mm:02d}:00,A,1,1\n"
        f"{trip},{mid_h:02d}:{mid_m:02d}:00,{mid_h:02d}:{mid_m:02d}:00,B,2,1\n"
        f"{trip},{end_h:02d}:{end_m:02d}:00,{end_h:02d}:{end_m:02d}:00,C,3,1\n"
    )


GOLDEN_FILES = {
    **FILES,
    "routes.txt": FILES["routes.txt"] + "R9,TROLLEY,City trolley,3\nR3,3,Three,3\n",
    "trips.txt": FILES["trips.txt"]
    + "R1,WK,T5,0,S1\nR9,WK,T6,0,S9\nR1,WK,T7,0,S1\n"
    + "".join(f"R3,WK,{t},0,S1\n" for t in R3_TRIPS),
    "stop_times.txt": FILES["stop_times.txt"]
    + "T5,08:00:00,08:00:00,A,1,1\nT5,08:20:00,08:20:00,C,2,1\n"
    + "T6,09:00:00,09:00:00,X,1,1\nT6,09:30:00,09:30:00,Y,2,1\n"
    + _bus_stop_times("T7", 7, 0)
    + "".join(_bus_stop_times(t, hh, mm) for t, (hh, mm) in R3_TRIPS.items()),
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nA,A,25.700,-80.30\nB,B,25.715,-80.30\nC,C,25.730,-80.30\n",
    "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
    + "S1,25.700,-80.30,1\nS1,25.715,-80.30,2\nS1,25.730,-80.30,3\n",
}
GAP = (datetime(2026, 11, 17, 12, 55, tzinfo=UTC), datetime(2026, 11, 17, 13, 25, tzinfo=UTC))  # 7:55-8:25 AM EST

# Actual starts (UTC) of the buses the feed reports. EST = UTC-5.
RUNS = {
    "T1": ("BUS1", datetime(2026, 11, 17, 11, 0, tzinfo=UTC)),  # on time
    "T7": ("BUS2", datetime(2026, 11, 17, 12, 8, tzinfo=UTC)),  # 8 min late
    "T10": ("BUS3", datetime(2026, 11, 17, 14, 8, tzinfo=UTC)),  # 8 min late: bunches with T11
    "T11": ("BUS4", datetime(2026, 11, 17, 14, 10, tzinfo=UTC)),
    "T12": ("BUS5", datetime(2026, 11, 17, 14, 20, tzinfo=UTC)),
    "T14": ("BUS6", datetime(2026, 11, 17, 14, 41, tzinfo=UTC)),  # 1 min late, after the ghost T13
    "T15": ("BUS7", datetime(2026, 11, 17, 14, 50, tzinfo=UTC)),
}
M_PER_MIN = 6_371_000 * math.pi / 180 * 0.001  # 0.001 degrees of latitude per minute
STOP_RADIUS_S = 25 / M_PER_MIN * 60  # 13.49 s to cover the 25 m stop radius


def vp_snapshot(t: datetime, i: int) -> bytes:
    m = rt.FeedMessage()
    m.header.gtfs_realtime_version, m.header.timestamp = "2.0", int(t.timestamp())

    def vehicle(vid: str, trip_id: str, k: int, lat: float) -> None:
        v = m.entity.add(id=vid).vehicle
        v.vehicle.id, v.trip.trip_id, v.trip.start_date = vid, trip_id, "20261117"
        v.position.latitude, v.position.longitude = lat, -80.30
        v.current_stop_sequence, v.timestamp = 1 + (k >= 15) + (k >= 30), int(t.timestamp())
        if k in (15, 30):  # at stops B and C
            v.current_status = rt.VehiclePosition.STOPPED_AT

    for trip_id, (vid, start) in RUNS.items():
        k = int((t - start).total_seconds() // 60)
        if 0 <= k <= 30:
            vehicle(vid, trip_id, k, 25.70 + 0.001 * k)
    if datetime(2026, 11, 17, 14, 0, tzinfo=UTC) <= t <= datetime(2026, 11, 17, 14, 5, tzinfo=UTC):
        vehicle("BUS9", "X99", i, 25.8)  # a trip_id the schedule doesn't have
    idle = m.entity.add(id="IDLE").vehicle  # an out-of-service bus with no trip
    idle.vehicle.id, idle.position.latitude, idle.position.longitude = "IDLE", 25.8, -80.2
    return m.SerializeToString()


def tu_snapshot(t: datetime) -> bytes:
    m = rt.FeedMessage()
    m.header.gtfs_realtime_version, m.header.timestamp = "2.0", int(t.timestamp())
    c = m.entity.add(id="c").trip_update
    c.trip.trip_id, c.trip.start_date = "T2", "20261117"
    c.trip.schedule_relationship = rt.TripDescriptor.CANCELED
    return m.SerializeToString()


def golden_store() -> MemoryStore:
    s = MemoryStore()
    s.objects["gtfs/miami/fetched/2026-11-01T000000Z.zip"] = StoredObject(gtfs_zip(GOLDEN_FILES))
    t, end = datetime(2026, 11, 17, 10, 0, tzinfo=UTC), datetime(2026, 11, 18, 8, 0, tzinfo=UTC)
    i = 0
    while t <= end:
        if not (GAP[0] <= t <= GAP[1]):
            key = f"{t:%Y-%m-%d}/{t:%H%M%S}.pb"
            s.objects[f"raw/miami/vehicle-positions/{key}"] = StoredObject(vp_snapshot(t, i))
            if t.minute % 5 == 0:
                s.objects[f"raw/miami/trip-updates/{key}"] = StoredObject(tu_snapshot(t))
        t += timedelta(minutes=1)
        i += 1
    return s


THRESHOLDS = Thresholds(not_in_realtime_feed=frozenset({"TROLLEY"}), on_time_min_timepoints_for_rate=1)


def run(store: MemoryStore):
    return process_service_date(store, AGENCIES["miami"], D, THRESHOLDS, NOW)


def test_golden_day_statuses_and_metrics() -> None:
    out = run(golden_store())
    status = dict(out.trips.select("trip_id", "status").iter_rows())
    assert status == {
        "T1": "observed",  # 31 reports, moving, stop sequence advancing
        "T2": "canceled",  # CANCELED in trip updates; runs 24:50-25:10 (after midnight)
        "T3": "unobserved",  # the ghost: collector was capturing, no vehicle ever reported it
        "T5": "no_data",  # scheduled entirely inside the collector gap
        "T6": "not_tracked",  # route not carried by the real-time feed
        "T7": "observed",
        "T10": "observed",
        "T11": "observed",
        "T12": "observed",
        "T13": "unobserved",  # the frequent route's ghost
        "T14": "observed",
        "T15": "observed",
    }  # T4 is weekend-only: not scheduled on a Tuesday
    t1 = out.trips.filter(pl.col("trip_id") == "T1").row(0, named=True)
    assert t1["n_reports"] == 31 and t1["collector_coverage"] == 1.0
    assert out.trips.filter(pl.col("trip_id") == "T5")["collector_coverage"][0] == 0.0

    m = {r["route_id"]: r for r in out.metrics.iter_rows(named=True)}
    assert (m["ALL"]["scheduled"], m["ALL"]["judged"], m["ALL"]["unobserved"]) == (11, 10, 2)
    assert m["ALL"]["unobserved_rate"] == 2 / 10 and m["ALL"]["canceled_rate"] == 1 / 10
    assert m["R9"]["not_tracked"] == 1 and m["R9"]["unobserved_rate"] is None

    assert out.unmatched["trip_id"].to_list() == ["X99"]
    assert out.meta["schedule"]["key"] == "gtfs/miami/fetched/2026-11-01T000000Z.zip"
    assert out.meta["status_counts"] == {
        "canceled": 1,
        "no_data": 1,
        "not_tracked": 1,
        "observed": 7,
        "unobserved": 2,
    }
    assert out.meta["decode_failures"] == [] and out.meta["final"] is True


def test_golden_day_arrivals_and_on_time() -> None:
    out = run(golden_store())
    a = {(r["trip_id"], r["stop_id"]): r for r in out.arrivals.iter_rows(named=True)}
    # Constant speed, so interpolation is exact. Departure = leaving the 25 m stop radius (13.5 s after
    # passing the stop); arrival = entering it (13.5 s before). The last stop is judged by arrival, 150 m out.
    assert a[("T1", "A")]["delay_s"] == round(STOP_RADIUS_S, 1)  # departure, but first stops aren't judged
    assert a[("T1", "A")]["otp_class"] is None
    assert abs(a[("T1", "C")]["delay_s"] + 6 * STOP_RADIUS_S) < 0.2  # the last stop is reached 150 m out
    assert a[("T7", "B")]["delay_s"] == round(480 + STOP_RADIUS_S, 1)
    assert a[("T1", "B")]["otp_class"] is None and a[("T1", "B")]["departure_utc"] is not None  # untimed
    late = sorted({(t, s) for (t, s), r in a.items() if r["otp_class"] == "late"})
    assert late == [("T10", "B"), ("T10", "C"), ("T7", "B"), ("T7", "C")]
    assert not any(r["uncertain"] for r in a.values() if r["event_utc"] is not None)

    m = {r["route_id"]: r for r in out.metrics.iter_rows(named=True)}
    # T1: C; T7 and the five observed R3 trips: B and C.
    assert (m["ALL"]["timepoints_judged"], m["ALL"]["on_time"], m["ALL"]["late"], m["ALL"]["early"]) == (13, 9, 4, 0)
    assert m["R1"]["on_time_rate"] == 1 / 3


def test_a_reviewed_did_not_run_day_removes_the_route_from_the_schedule() -> None:
    from transit_pipeline.config import DidNotRun

    base = run(golden_store())
    skip = [
        DidNotRun("3", D, "holiday", "https://example.org/r3"),
        DidNotRun("3", D + timedelta(days=1), "another day", "https://example.org/r3"),
    ]
    out = process_service_date(golden_store(), AGENCIES["miami"], D, THRESHOLDS, NOW, did_not_run=skip)
    assert set(out.trips["trip_id"]) == set(base.trips["trip_id"]) - set(R3_TRIPS)
    assert out.meta["did_not_run"] == [
        {"route": "3", "trips": 6, "reason": "holiday", "source": "https://example.org/r3"}
    ]
    assert out.meta["unmatched_trip_ids"] == base.meta["unmatched_trip_ids"]  # R3's reports aren't "unknown trips"
    assert "R3" not in set(out.metrics["route_id"]) and out.headways.height == 0
    assert base.meta["did_not_run"] == []


def test_a_did_not_run_entry_can_cover_only_the_trips_before_a_time() -> None:
    from transit_pipeline.config import DidNotRun

    base = run(golden_store())
    skip = [DidNotRun("3", D, "late start", "https://example.org/r3", before="09:30")]
    out = process_service_date(golden_store(), AGENCIES["miami"], D, THRESHOLDS, NOW, did_not_run=skip)
    # The 9:30 trip runs: service begins at that time.
    assert set(base.trips["trip_id"]) - set(out.trips["trip_id"]) == {"T10", "T11", "T12"}
    assert out.meta["did_not_run"] == [
        {"route": "3", "trips": 3, "before": "09:30", "reason": "late start", "source": "https://example.org/r3"}
    ]
    kept = {r["trip_id"]: r["status"] for r in base.trips.iter_rows(named=True)}
    assert all(kept[r["trip_id"]] == r["status"] for r in out.trips.iter_rows(named=True))


def test_did_not_run_before_must_be_a_quoted_time(tmp_path) -> None:
    import pytest

    from transit_pipeline.config import load_did_not_run

    cfg = tmp_path / "config.yaml"
    entry = 'did_not_run:\n  - {{route: X, date: "2026-11-26", reason: r, source: s, before: {}}}\n'
    cfg.write_text(entry.format('"14:00"'), encoding="utf-8")
    assert load_did_not_run(cfg)[0].before_s == 14 * 3600
    for wrong in ("14:00", '"2 PM"'):  # unquoted, YAML reads 14:00 as a number
        cfg.write_text(entry.format(wrong), encoding="utf-8")
        with pytest.raises(ValueError, match="before"):
            load_did_not_run(cfg)


def test_did_not_run_entries_need_a_source(tmp_path) -> None:
    import pytest

    from transit_pipeline.config import load_did_not_run

    cfg = tmp_path / "config.yaml"
    cfg.write_text('did_not_run:\n  - {route: X, date: "2026-11-26", reason: "holiday"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="source"):
        load_did_not_run(cfg)
    entries = load_did_not_run()  # the real config
    assert all(e.reason and e.source.startswith("https://") for e in entries)


def test_on_time_rates_need_enough_judged_timepoints() -> None:
    from dataclasses import replace

    out = process_service_date(
        golden_store(), AGENCIES["miami"], D, replace(THRESHOLDS, on_time_min_timepoints_for_rate=4), NOW
    )
    m = {r["route_id"]: r for r in out.metrics.iter_rows(named=True)}
    assert m["R1"]["timepoints_judged"] == 3 and m["R1"]["on_time_rate"] is None  # counts kept, rate blank
    assert m["R3"]["timepoints_judged"] == 10 and m["R3"]["on_time_rate"] == 8 / 10


def test_golden_day_headways_on_the_frequent_route() -> None:
    headways = run(golden_store()).headways
    assert headways.height == 1  # R1 runs hourly: not frequent
    hw = headways.row(0, named=True)
    assert (hw["route_id"], hw["scheduled_headway_median_s"]) == ("R3", 600)
    # Departures at B (first and last stops aren't used): 120 s (T10-T11, bunched), 600, 1260 (T12-T14
    # across the ghost T13: a gap, > 2 x 600) and 540 s.
    assert (hw["headways"], hw["bunched"], hw["gaps"]) == (4, 1, 1)
    # Average wait sum(h^2)/(2 sum(h)) = 2,253,600 / 5,040 = 447.14 s vs 300 s scheduled.
    assert abs(hw["excess_wait_s"] - (2_253_600 / 5_040 - 300)) < 1e-6
    assert hw["observed_share"] == 5 / 6 and hw["low_coverage"] is False  # T13 unobserved


def test_golden_day_accuracy_checks() -> None:
    acc = run(golden_store()).meta["accuracy"]
    assert "not independent" in acc["source"]
    loo = acc["leave_one_out"]
    # Constant speed: hiding a report loses nothing, up to GTFS-RT's float32 coordinates.
    assert loo["n"] > 0 and loo["max_abs_s"] <= 0.5
    # The hidden STOPPED_AT report at B is at the stop; the estimate is the moment the bus entered its radius.
    stops = acc["stopped_at_events"]
    assert stops["n"] == 7 and stops["median_signed_s"] == round(-STOP_RADIUS_S, 1)


def test_golden_day_is_byte_identical_across_runs(tmp_path) -> None:
    first = write_outputs(run(golden_store()), tmp_path / "a")
    second = write_outputs(run(golden_store()), tmp_path / "b")
    assert first == second
    for rel in first:
        assert (tmp_path / "a" / "miami" / rel).read_bytes() == (tmp_path / "b" / "miami" / rel).read_bytes()


def test_golden_day_gives_the_same_answer_after_compaction(tmp_path) -> None:
    from transit_pipeline.compact import compact_day

    raw_store = golden_store()
    before = write_outputs(run(raw_store), tmp_path / "raw")
    for feed in ("vehicle-positions", "trip-updates"):
        for day in ("2026-11-17", "2026-11-18"):
            compact_day(raw_store, "miami", feed, day, NOW, level=3)
    assert not any(k.startswith("raw/") for k in raw_store.objects)
    after = write_outputs(run(raw_store), tmp_path / "archived")
    assert before == after


def test_snapshots_collected_after_the_window_change_nothing(tmp_path) -> None:
    store = golden_store()
    before = write_outputs(run(store), tmp_path / "a")
    late = datetime(2026, 11, 18, 9, 30, tzinfo=UTC)  # after the window (last trip 06:10 UTC + 1 h)
    store.objects[f"raw/miami/vehicle-positions/{late:%Y-%m-%d}/{late:%H%M%S}.pb"] = StoredObject(vp_snapshot(late, 0))
    assert write_outputs(run(store), tmp_path / "b") == before


def test_refuses_a_day_whose_data_is_not_final() -> None:
    import pytest

    from transit_pipeline.run import DataNotFinal

    with pytest.raises(DataNotFinal):
        process_service_date(golden_store(), AGENCIES["miami"], D, THRESHOLDS, datetime(2026, 11, 18, 6, tzinfo=UTC))


def test_stored_arrivals_keep_every_stop_to_the_second(tmp_path) -> None:
    out = run(golden_store())
    write_outputs(out, tmp_path)
    stored = pl.read_parquet(tmp_path / "miami" / f"arrivals/service_date={D}/part.parquet")
    assert stored.height == out.arrivals.height
    assert "event_utc" not in stored.columns and "delay_s" not in stored.columns  # exact functions of others
    assert stored.schema["arrival_utc"] == pl.Datetime("ms", "UTC") and stored.schema["stop_dist_m"] == pl.Int32
    t7 = stored.filter((pl.col("trip_id") == "T7") & (pl.col("stop_id") == "B")).row(0, named=True)
    # delay = departure - scheduled, recomputed from the stored columns: 480 s late + 13.5 s, to the second.
    assert abs((t7["departure_utc"] - t7["scheduled_event_utc"]).total_seconds() - (480 + STOP_RADIUS_S)) <= 1
    assert t7["otp_class"] == "late"


def test_run_record_counts_collector_slots_in_the_window() -> None:
    from dataclasses import replace

    early = replace(AGENCIES["miami"], collection_start=datetime(2026, 11, 1, tzinfo=UTC))
    c = process_service_date(golden_store(), early, D, THRESHOLDS, NOW).meta["collector"]
    # Window 10:00 UTC Nov 17 - 07:10 UTC Nov 18 (first trip 06:00 EST - 1 h; last 25:10 EST + 1 h): 1,271
    # minutes. The fixture skips the GAP minutes; trip updates are every 5 minutes.
    gap = int((GAP[1] - GAP[0]).total_seconds() // 60) + 1
    assert c["vehicle-positions"] == {"expected": 1271, "captured": 1271 - gap, "failed": 0}
    assert c["trip-updates"]["expected"] == 255 and c["trip-updates"]["failed"] == 0
    # With the real collection start (Nov 17 20:39 UTC), earlier minutes are neither expected nor counted.
    assert run(golden_store()).meta["collector"]["vehicle-positions"] == {"expected": 632, "captured": 632, "failed": 0}
