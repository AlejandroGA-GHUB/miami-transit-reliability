"""Static GTFS loading and the set of trips scheduled on a service date."""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

import polars as pl

from .gtfs_time import format_gtfs_date, service_day_origin

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
SCHEMAS: dict[str, tuple[str, ...]] = {
    "calendar.txt": ("service_id", *WEEKDAYS, "start_date", "end_date"),
    "calendar_dates.txt": ("service_id", "date", "exception_type"),
    "routes.txt": ("route_id", "route_short_name", "route_long_name", "route_type"),
    "trips.txt": ("route_id", "service_id", "trip_id", "direction_id", "shape_id"),
}


@dataclass(frozen=True)
class GtfsFeed:
    calendar: pl.DataFrame
    calendar_dates: pl.DataFrame
    routes: pl.DataFrame
    trips: pl.DataFrame
    trip_times: pl.DataFrame  # trip_id, first_departure_s, last_arrival_s, stop_count

    def service_range(self) -> tuple[str | None, str | None]:
        """Earliest and latest dates any service is defined for (YYYYMMDD)."""
        starts = [*self.calendar["start_date"].to_list(), *self.calendar_dates["date"].to_list()]
        ends = [*self.calendar["end_date"].to_list(), *self.calendar_dates["date"].to_list()]
        return (min(starts) if starts else None, max(ends) if ends else None)


def _read(z: zipfile.ZipFile, name: str, columns: tuple[str, ...]) -> pl.DataFrame:
    """Reads a GTFS table as strings, keeping only known columns (missing optional ones become null)."""
    empty = pl.DataFrame(schema={c: pl.String for c in columns})
    if name not in z.namelist():
        return empty
    raw = z.read(name)
    if not raw.strip():  # some feeds ship empty optional files
        return empty
    df = pl.read_csv(raw, infer_schema=False, encoding="utf8-lossy")
    df = df.rename({c: c.strip().lstrip("﻿") for c in df.columns})
    return df.select([pl.col(c) if c in df.columns else pl.lit(None, pl.String).alias(c) for c in columns])


def _seconds(col: str) -> pl.Expr:
    """GTFS 'HH:MM:SS' (hours may exceed 23) -> seconds; empty -> null."""
    parts = pl.col(col).str.strip_chars().str.split(":")
    return (
        pl.when(pl.col(col).str.strip_chars().str.len_chars() > 0)
        .then(
            parts.list.get(0).cast(pl.Int32) * 3600
            + parts.list.get(1).cast(pl.Int32) * 60
            + parts.list.get(2).cast(pl.Int32)
        )
        .otherwise(None)
    )


def load_feed(data: bytes) -> GtfsFeed:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        tables = {name: _read(z, name, cols) for name, cols in SCHEMAS.items()}
        stop_times = _read(z, "stop_times.txt", ("trip_id", "arrival_time", "departure_time", "stop_sequence"))

    trip_times = (
        stop_times.with_columns(arr=_seconds("arrival_time"), dep=_seconds("departure_time"))
        .with_columns(arr=pl.coalesce("arr", "dep"), dep=pl.coalesce("dep", "arr"))
        .group_by("trip_id")
        .agg(
            first_departure_s=pl.col("dep").min(),
            last_arrival_s=pl.col("arr").max(),
            stop_count=pl.len(),
        )
        .sort("trip_id")
    )
    return GtfsFeed(
        calendar=tables["calendar.txt"],
        calendar_dates=tables["calendar_dates.txt"],
        routes=tables["routes.txt"],
        trips=tables["trips.txt"],
        trip_times=trip_times,
    )


def active_service_ids(feed: GtfsFeed, service_date: date) -> set[str]:
    """calendar.txt (weekday flag within the date range) plus calendar_dates.txt exceptions."""
    d = format_gtfs_date(service_date)
    weekday = WEEKDAYS[service_date.weekday()]
    base = set(
        feed.calendar.filter(
            (pl.col("start_date") <= d) & (pl.col("end_date") >= d) & (pl.col(weekday).str.strip_chars() == "1")
        )["service_id"].to_list()
    )
    exceptions = feed.calendar_dates.filter(pl.col("date") == d)
    added = set(exceptions.filter(pl.col("exception_type").str.strip_chars() == "1")["service_id"].to_list())
    removed = set(exceptions.filter(pl.col("exception_type").str.strip_chars() == "2")["service_id"].to_list())
    return (base | added) - removed


def scheduled_trips(feed: GtfsFeed, service_date: date, tz: ZoneInfo) -> pl.DataFrame:
    """One row per trip scheduled on the service date, with absolute UTC start and end times."""
    services = sorted(active_service_ids(feed, service_date))
    origin = service_day_origin(service_date, tz)
    return (
        feed.trips.filter(pl.col("service_id").is_in(services))
        .join(feed.routes.select("route_id", "route_short_name", "route_type"), on="route_id", how="left")
        .join(feed.trip_times, on="trip_id", how="left")
        .with_columns(
            service_date=pl.lit(service_date),
            start_utc=pl.lit(origin) + pl.duration(seconds=pl.col("first_departure_s")),
            end_utc=pl.lit(origin) + pl.duration(seconds=pl.col("last_arrival_s")),
        )
        .sort("route_id", "first_departure_s", "trip_id")
    )
