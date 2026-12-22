"""Matches real-time observations to scheduled trips and assigns each trip a status.

Statuses (docs/methodology.md):
  observed    enough position reports with forward progress
  canceled    CANCELED in trip updates, not taken back before its start (and not observed)
  no_data     not observed, and the collector missed too much of the trip's span to judge it
  unobserved  everything else ("didn't appear in the feed", which is not the same as "didn't run")
  not_tracked the route is left out of every rate (see scope.py: not in Swiftly's route list, or a config
              exception that hasn't joined automatically). Applies to all its trips, observed or not.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from datetime import date, datetime, timedelta

import polars as pl

from .config import Thresholds
from .gtfs_time import format_gtfs_date

STATUSES = ("observed", "canceled", "no_data", "unobserved", "not_tracked")
EARTH_RADIUS_M = 6_371_000.0


def _haversine_m(lat1: pl.Expr, lon1: pl.Expr, lat2: pl.Expr, lon2: pl.Expr) -> pl.Expr:
    p1, p2 = lat1.radians(), lat2.radians()
    dlat, dlon = (lat2 - lat1).radians(), (lon2 - lon1).radians()
    a = (dlat / 2).sin().pow(2) + p1.cos() * p2.cos() * (dlon / 2).sin().pow(2)
    return 2 * EARTH_RADIUS_M * a.sqrt().arcsin()


def trip_observations(vp: pl.DataFrame, service_date: date) -> pl.DataFrame:
    """Per trip_id on the service date: report count, vehicles, first/last seen, progress.

    `n_report_minutes` counts reports at most once per vehicle per snapshot minute, so the observed rule means
    the same with positions fetched every 60 s (where it equals `n_reports`) or every 20 s (from 2026-11-27).
    """
    d = format_gtfs_date(service_date)
    reports = (
        vp.filter(pl.col("trip_id").is_not_null() & (pl.col("start_date") == d))
        .with_columns(
            report_utc=pl.coalesce(
                pl.from_epoch(pl.col("ts"), time_unit="s").dt.replace_time_zone("UTC"), pl.col("snapshot_utc")
            )
        )
        # The same report appears in consecutive snapshots until the vehicle sends a new one.
        .unique(subset=["trip_id", "vehicle_id", "report_utc"], keep="first", maintain_order=True)
        .sort("trip_id", "report_utc", "vehicle_id")
    )
    return (
        reports.group_by("trip_id")
        .agg(
            n_reports=pl.len(),
            n_report_minutes=pl.struct("vehicle_id", pl.col("snapshot_utc").dt.truncate("1m")).n_unique(),
            n_vehicles=pl.col("vehicle_id").n_unique(),
            first_seen_utc=pl.col("report_utc").min(),
            last_seen_utc=pl.col("report_utc").max(),
            stop_sequence_advance=(pl.col("current_stop_sequence").max() - pl.col("current_stop_sequence").min()),
            first_lat=pl.col("lat").drop_nulls().first(),
            first_lon=pl.col("lon").drop_nulls().first(),
            last_lat=pl.col("lat").drop_nulls().last(),
            last_lon=pl.col("lon").drop_nulls().last(),
        )
        .with_columns(
            straight_line_m=_haversine_m(
                pl.col("first_lat"), pl.col("first_lon"), pl.col("last_lat"), pl.col("last_lon")
            )
        )
        .drop("first_lat", "first_lon", "last_lat", "last_lon")
        .sort("trip_id")
    )


def canceled_trip_ids(tu: pl.DataFrame, service_date: date, scheduled: pl.DataFrame) -> pl.DataFrame:
    """Scheduled trips the feed ever marked CANCELED, and whether it took that back.

    A cancellation is withdrawn when the feed lists the trip as SCHEDULED again before its scheduled start and
    doesn't cancel it after that. A trip that only disappears from trip updates stays canceled.
    `canceled_first_seen_utc` is when the cancellation that stood began: null if it was withdrawn.
    """
    d = format_gtfs_date(service_date)
    at, canceled = pl.col("snapshot_utc"), pl.col("schedule_relationship") == "CANCELED"
    restored = (pl.col("schedule_relationship") == "SCHEDULED") & (at < pl.col("start_utc"))
    return (
        tu.filter((pl.col("start_date") == d) | pl.col("start_date").is_null())
        .join(scheduled.select("trip_id", "start_utc"), on="trip_id")
        .with_columns(last_restored=at.filter(restored).max().over("trip_id"))
        .filter(canceled)
        .group_by("trip_id")
        .agg(
            canceled_first_seen_utc=at.filter(pl.col("last_restored").is_null() | (at > pl.col("last_restored"))).min()
        )
        .with_columns(cancellation_withdrawn=pl.col("canceled_first_seen_utc").is_null())
        .sort("trip_id")
    )


class CapturedMinutes:
    """Answers "what share of the minutes in [start, end] did the collector capture?" in O(log n)."""

    def __init__(self, minutes: Iterable[datetime]) -> None:
        self._m = sorted({int(m.timestamp()) // 60 for m in minutes})

    def share(self, start: datetime, end: datetime) -> float:
        a, b = int(start.timestamp()) // 60, int(end.timestamp()) // 60
        if b < a:
            a, b = b, a
        total = b - a + 1
        got = bisect_right(self._m, b) - bisect_left(self._m, a)
        return got / total


def observed_expr(t: Thresholds) -> pl.Expr:
    progressed = (pl.col("stop_sequence_advance").fill_null(0) >= t.min_stop_sequence_advance) | (
        pl.col("straight_line_m").fill_null(0) >= t.min_straight_line_m
    )
    return (pl.col("n_report_minutes") >= t.min_reports) & progressed


def status_expr(t: Thresholds) -> pl.Expr:
    """A trip's status if its route counts, from the trips table's own columns."""
    return (
        pl.when(observed_expr(t))
        .then(pl.lit("observed"))
        .when(pl.col("canceled_in_feed"))
        .then(pl.lit("canceled"))
        .when(pl.col("collector_coverage") < t.min_trip_collector_coverage)
        .then(pl.lit("no_data"))
        .otherwise(pl.lit("unobserved"))
    )


def classify_trips(
    scheduled: pl.DataFrame,
    observations: pl.DataFrame,
    canceled: pl.DataFrame,
    captured: CapturedMinutes,
    t: Thresholds,
    not_tracked_routes: Iterable[str] | None = None,
) -> pl.DataFrame:
    """`not_tracked_routes` (route short names) defaults to the config list; pass an empty set to judge every
    route, as the run does before deciding which routes count (scope.route_scope)."""
    df = (
        scheduled.select(
            "service_date",
            "trip_id",
            "route_id",
            "route_short_name",
            "route_type",
            "direction_id",
            "service_id",
            "start_utc",
            "end_utc",
            "stop_count",
        )
        .join(observations, on="trip_id", how="left")
        .join(canceled, on="trip_id", how="left")
        .with_columns(
            n_reports=pl.col("n_reports").fill_null(0),
            n_report_minutes=pl.col("n_report_minutes").fill_null(0),
            n_vehicles=pl.col("n_vehicles").fill_null(0),
            canceled_in_feed=pl.col("canceled_first_seen_utc").is_not_null(),
            cancellation_withdrawn=pl.col("cancellation_withdrawn").fill_null(False),
            collector_coverage=pl.struct("start_utc", "end_utc").map_elements(
                lambda r: round(captured.share(r["start_utc"], r["end_utc"]), 4), return_dtype=pl.Float64
            ),
        )
    )
    routes = t.not_in_realtime_feed if not_tracked_routes is None else not_tracked_routes
    not_tracked = pl.col("route_short_name").is_in(sorted(routes))
    return df.with_columns(
        # The whole route is in or out: counting only the trips that happened to report would add a route's
        # successes to the rates and none of its misses.
        status=pl.when(not_tracked).then(pl.lit("not_tracked")).otherwise(status_expr(t)),
        seen_briefly=(pl.col("n_reports") > 0) & ~observed_expr(t),
    ).sort("route_id", "start_utc", "trip_id")


def leave_out_routes(trips: pl.DataFrame, routes: Iterable[str]) -> pl.DataFrame:
    """Marks every trip on `routes` not_tracked (statuses otherwise unchanged; seen_briefly keeps the evidence)."""
    return trips.with_columns(
        status=pl.when(pl.col("route_short_name").is_in(sorted(routes)))
        .then(pl.lit("not_tracked"))
        .otherwise(pl.col("status"))
    )


def unmatched_trip_ids(observations: pl.DataFrame, scheduled: pl.DataFrame) -> pl.DataFrame:
    """Trips the feed reported for this service date that the selected schedule doesn't contain."""
    return observations.join(scheduled.select("trip_id"), on="trip_id", how="anti").sort("trip_id")


def observation_window(scheduled: pl.DataFrame) -> tuple[datetime, datetime] | None:
    """UTC span of real-time data needed for a service date (scheduled span plus a margin)."""
    if scheduled.is_empty():
        return None
    return (
        scheduled["start_utc"].min() - timedelta(hours=1),  # type: ignore[operator]
        scheduled["end_utc"].max() + timedelta(hours=1),  # type: ignore[operator]
    )
