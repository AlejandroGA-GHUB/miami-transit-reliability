from datetime import UTC, datetime

from google.transit import gtfs_realtime_pb2 as rt

from transit_pipeline.archive import Member
from transit_pipeline.realtime import decode_members, trip_update_rows, vehicle_rows

SNAP = datetime(2026, 11, 17, 20, 45, tzinfo=UTC)


def vp_feed() -> bytes:
    m = rt.FeedMessage()
    m.header.gtfs_realtime_version = "2.0"
    m.header.timestamp = 1794951900
    e = m.entity.add(id="1")
    v = e.vehicle
    v.trip.trip_id, v.trip.route_id, v.trip.direction_id = "T1", "R1", 1
    v.trip.start_date, v.trip.start_time = "20261117", "15:40:00"
    v.position.latitude, v.position.longitude, v.position.bearing = 25.77, -80.19, 90
    v.vehicle.id = "1001"
    v.current_status = rt.VehiclePosition.STOPPED_AT
    v.timestamp = 1794951890
    unassigned = m.entity.add(id="2").vehicle  # vehicle without a trip (out of service)
    unassigned.vehicle.id = "1002"
    unassigned.position.latitude, unassigned.position.longitude = 25.8, -80.2
    return m.SerializeToString()


def tu_feed() -> bytes:
    m = rt.FeedMessage()
    m.header.gtfs_realtime_version = "2.0"
    m.header.timestamp = 1794951900
    a = m.entity.add(id="a").trip_update
    a.trip.trip_id, a.trip.route_id = "T1", "R1"
    a.vehicle.id = "1001"
    a.stop_time_update.add(stop_sequence=3).arrival.time = 1794952000
    b = m.entity.add(id="b").trip_update
    b.trip.trip_id = "T9"
    b.trip.schedule_relationship = rt.TripDescriptor.CANCELED
    return m.SerializeToString()


def test_vehicle_rows_keep_optional_fields_null_not_zero() -> None:
    rows = vehicle_rows(vp_feed(), SNAP)
    assert rows[0] | {"lat": round(rows[0]["lat"], 2), "lon": round(rows[0]["lon"], 2)} == {
        "snapshot_utc": SNAP,
        "feed_ts": 1794951900,
        "vehicle_id": "1001",
        "trip_id": "T1",
        "route_id": "R1",
        "direction_id": 1,
        "start_date": "20261117",
        "start_time": "15:40:00",
        "trip_schedule_relationship": "SCHEDULED",
        "lat": 25.77,
        "lon": -80.19,
        "bearing": 90.0,
        "speed": None,
        "current_stop_sequence": None,
        "stop_id": None,
        "current_status": "STOPPED_AT",
        "ts": 1794951890,
    }
    assert rows[1]["trip_id"] is None and rows[1]["direction_id"] is None


def test_trip_update_rows_flag_cancellations() -> None:
    rows = trip_update_rows(tu_feed(), SNAP)
    assert [(r["trip_id"], r["schedule_relationship"], r["stop_time_updates"]) for r in rows] == [
        ("T1", "SCHEDULED", 1),
        ("T9", "CANCELED", 0),
    ]


def test_decode_members_skips_error_markers_and_records_corrupt_snapshots() -> None:
    members = [
        Member("204500.pb", "k1", vp_feed()),
        Member("204600.err.json", "k2", b"{}"),
        Member("204700.pb", "k3", b"\xff\xff not protobuf"),
    ]
    df, failed = decode_members("vehicle-positions", "2026-11-17", members)
    assert df.height == 2
    assert df["snapshot_utc"].unique().to_list() == [SNAP]
    assert failed == ["204700.pb"]
