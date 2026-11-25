"""Decodes GTFS-Realtime snapshots (raw protobuf, as stored by the collector) into tables."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime

import polars as pl
from google.transit import gtfs_realtime_pb2 as rt

from .archive import Member

VP_SCHEMA = {
    "snapshot_utc": pl.Datetime("us", "UTC"),
    "feed_ts": pl.Int64,
    "vehicle_id": pl.String,
    "trip_id": pl.String,
    "route_id": pl.String,
    "direction_id": pl.Int8,
    "start_date": pl.String,
    "start_time": pl.String,
    "trip_schedule_relationship": pl.String,
    "lat": pl.Float64,
    "lon": pl.Float64,
    "bearing": pl.Float32,
    "speed": pl.Float32,
    "current_stop_sequence": pl.Int32,
    "stop_id": pl.String,
    "current_status": pl.String,
    "ts": pl.Int64,
}

TU_SCHEMA = {
    "snapshot_utc": pl.Datetime("us", "UTC"),
    "feed_ts": pl.Int64,
    "trip_id": pl.String,
    "route_id": pl.String,
    "direction_id": pl.Int8,
    "start_date": pl.String,
    "start_time": pl.String,
    "schedule_relationship": pl.String,
    "vehicle_id": pl.String,
    "ts": pl.Int64,
    "stop_time_updates": pl.Int32,
}


def _feed(data: bytes) -> rt.FeedMessage:
    msg = rt.FeedMessage()
    msg.ParseFromString(data)
    return msg


def _opt(msg, field: str):
    return getattr(msg, field) if msg.HasField(field) else None


def _trip_fields(trip: rt.TripDescriptor) -> dict:
    return {
        "trip_id": trip.trip_id or None,
        "route_id": trip.route_id or None,
        "direction_id": _opt(trip, "direction_id"),
        "start_date": trip.start_date or None,
        "start_time": trip.start_time or None,
    }


def vehicle_rows(data: bytes, snapshot_utc: datetime) -> list[dict]:
    msg = _feed(data)
    rows = []
    for e in msg.entity:
        if not e.HasField("vehicle"):
            continue
        v = e.vehicle
        pos = v.position if v.HasField("position") else None
        rows.append(
            {
                "snapshot_utc": snapshot_utc,
                "feed_ts": msg.header.timestamp or None,
                "vehicle_id": (v.vehicle.id or None) if v.HasField("vehicle") else None,
                **_trip_fields(v.trip),
                "trip_schedule_relationship": rt.TripDescriptor.ScheduleRelationship.Name(v.trip.schedule_relationship)
                if v.HasField("trip")
                else None,
                "lat": pos.latitude if pos else None,
                "lon": pos.longitude if pos else None,
                "bearing": _opt(pos, "bearing") if pos else None,
                "speed": _opt(pos, "speed") if pos else None,
                "current_stop_sequence": _opt(v, "current_stop_sequence"),
                "stop_id": v.stop_id or None,
                "current_status": rt.VehiclePosition.VehicleStopStatus.Name(v.current_status)
                if v.HasField("current_status")
                else None,
                "ts": _opt(v, "timestamp"),
            }
        )
    return rows


def trip_update_rows(data: bytes, snapshot_utc: datetime) -> list[dict]:
    msg = _feed(data)
    rows = []
    for e in msg.entity:
        if not e.HasField("trip_update"):
            continue
        tu = e.trip_update
        rows.append(
            {
                "snapshot_utc": snapshot_utc,
                "feed_ts": msg.header.timestamp or None,
                **_trip_fields(tu.trip),
                "schedule_relationship": rt.TripDescriptor.ScheduleRelationship.Name(tu.trip.schedule_relationship),
                "vehicle_id": (tu.vehicle.id or None) if tu.HasField("vehicle") else None,
                "ts": _opt(tu, "timestamp"),
                "stop_time_updates": len(tu.stop_time_update),
            }
        )
    return rows


CHUNK_ROWS = 100_000


def snapshot_time(day: str, member_name: str) -> datetime:
    return datetime.strptime(f"{day}{member_name[:6]}", "%Y-%m-%d%H%M%S").replace(tzinfo=UTC)


def decode_members(feed: str, day: str, members: Iterable[Member]) -> tuple[pl.DataFrame, list[str]]:
    """Decodes every .pb member of a day; returns the table and the names that failed to decode."""
    decode, schema = (vehicle_rows, VP_SCHEMA) if feed == "vehicle-positions" else (trip_update_rows, TU_SCHEMA)
    # Rows become a table every CHUNK snapshots: a day of 20 s positions is ~2.5 million rows, too many to hold
    # as Python dicts at once on the CI runner.
    frames: list[pl.DataFrame] = [pl.DataFrame(schema=schema)]
    rows: list[dict] = []
    failed: list[str] = []
    for m in members:
        if not m.name.endswith(".pb"):
            continue
        try:
            rows.extend(decode(m.body, snapshot_time(day, m.name)))
        except Exception:  # noqa: BLE001 - a corrupt snapshot is recorded, not fatal
            failed.append(m.name)
        if len(rows) >= CHUNK_ROWS:
            frames.append(pl.DataFrame(rows, schema=schema, orient="row"))
            rows = []
    if rows:
        frames.append(pl.DataFrame(rows, schema=schema, orient="row"))
    return pl.concat(frames, rechunk=True), failed
