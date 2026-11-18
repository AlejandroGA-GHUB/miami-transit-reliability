"""Golden day: a full hand-built service day with known answers, run through the real pipeline."""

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

# Fixture plus: T5 (R1, 08:00-08:20 EST) inside a collector gap, T6 on route "TROLLEY" (not in the RT feed).
GOLDEN_FILES = {
    **FILES,
    "routes.txt": FILES["routes.txt"] + "R9,TROLLEY,City trolley,3\n",
    "trips.txt": FILES["trips.txt"] + "R1,WK,T5,0,S1\nR9,WK,T6,0,S9\n",
    "stop_times.txt": FILES["stop_times.txt"]
    + "T5,08:00:00,08:00:00,A,1,1\nT5,08:20:00,08:20:00,C,2,1\n"
    + "T6,09:00:00,09:00:00,X,1,1\nT6,09:30:00,09:30:00,Y,2,1\n",
}
GAP = (datetime(2026, 11, 17, 12, 55, tzinfo=UTC), datetime(2026, 11, 17, 13, 25, tzinfo=UTC))  # 7:55-8:25 AM EST


def vp_snapshot(t: datetime, i: int) -> bytes:
    m = rt.FeedMessage()
    m.header.gtfs_realtime_version, m.header.timestamp = "2.0", int(t.timestamp())

    def vehicle(vid: str, trip_id: str, k: int) -> None:
        v = m.entity.add(id=vid).vehicle
        v.vehicle.id, v.trip.trip_id, v.trip.start_date = vid, trip_id, "20261117"
        v.position.latitude, v.position.longitude = 25.70 + 0.001 * k, -80.30
        v.current_stop_sequence, v.timestamp = 1 + k // 10, int(t.timestamp())

    if datetime(2026, 11, 17, 11, 0, tzinfo=UTC) <= t <= datetime(2026, 11, 17, 11, 30, tzinfo=UTC):
        vehicle("BUS1", "T1", i)  # T1 runs 6:00-6:30 AM EST
    if datetime(2026, 11, 17, 14, 0, tzinfo=UTC) <= t <= datetime(2026, 11, 17, 14, 5, tzinfo=UTC):
        vehicle("BUS9", "X99", i)  # a trip_id the schedule doesn't have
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


THRESHOLDS = Thresholds(not_in_realtime_feed=frozenset({"TROLLEY"}))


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
    }  # T4 is weekend-only: not scheduled on a Tuesday
    t1 = out.trips.filter(pl.col("trip_id") == "T1").row(0, named=True)
    assert t1["n_reports"] == 31 and t1["collector_coverage"] == 1.0
    assert out.trips.filter(pl.col("trip_id") == "T5")["collector_coverage"][0] == 0.0

    m = {r["route_id"]: r for r in out.metrics.iter_rows(named=True)}
    assert (m["ALL"]["scheduled"], m["ALL"]["judged"], m["ALL"]["unobserved"]) == (4, 3, 1)
    assert m["ALL"]["unobserved_rate"] == 1 / 3 and m["ALL"]["canceled_rate"] == 1 / 3
    assert m["R9"]["not_tracked"] == 1 and m["R9"]["unobserved_rate"] is None

    assert out.unmatched["trip_id"].to_list() == ["X99"]
    assert out.meta["schedule"]["key"] == "gtfs/miami/fetched/2026-11-01T000000Z.zip"
    assert out.meta["status_counts"] == {
        "canceled": 1,
        "no_data": 1,
        "not_tracked": 1,
        "observed": 1,
        "unobserved": 1,
    }
    assert out.meta["decode_failures"] == [] and out.meta["final"] is True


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


def test_refuses_a_day_whose_data_is_not_final() -> None:
    import pytest

    from transit_pipeline.run import DataNotFinal

    with pytest.raises(DataNotFinal):
        process_service_date(golden_store(), AGENCIES["miami"], D, THRESHOLDS, datetime(2026, 11, 18, 6, tzinfo=UTC))
