"""Processes one service date end to end: schedule -> observations -> trip statuses -> metrics."""

from __future__ import annotations

import functools
import hashlib
import io
import json
import os
import platform
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import polars as pl

from .accuracy import accuracy_summary
from .agencies import Agency, FeedSchedule
from .arrivals import infer_arrivals
from .config import DidNotRun, Thresholds, load_did_not_run
from .gtfs_time import service_day_origin
from .match import (
    CapturedMinutes,
    canceled_trip_ids,
    classify_trips,
    leave_out_routes,
    observation_window,
    trip_observations,
    unmatched_trip_ids,
)
from .metrics import daily_route_metrics, routes_needing_review
from .performance import classify_arrivals, headway_metrics, on_time_metrics
from .realtime import decode_members, snapshot_time
from .schedule import scheduled_trips
from .scope import route_alerts, route_scope, select_route_list
from .snapshots import load_day_members
from .storage import Store
from .versions import FeedCache, list_versions, select_version

# Data for a UTC day is final once its last snapshot is in and the collector's grace period passed.
FINAL_AFTER = timedelta(minutes=15)
# Earlier run records read for route scope, alerts and day-type comparisons.
HISTORY_DAYS = 14


class DataNotFinal(RuntimeError):
    pass


@dataclass
class RunOutput:
    trips: pl.DataFrame
    metrics: pl.DataFrame
    unmatched: pl.DataFrame
    arrivals: pl.DataFrame
    headways: pl.DataFrame
    meta: dict
    history: list[dict] = field(default_factory=list)  # earlier run records, newest first


def load_history(store: Store, agency: str, service_date: date) -> list[dict]:
    """Published run records of the HISTORY_DAYS dates before `service_date`, newest first."""
    out = []
    for i in range(1, HISTORY_DAYS + 1):
        key = f"processed/{agency}/{run_record_path((service_date - timedelta(days=i)).isoformat())}"
        if store.exists(key):
            out.append(json.loads(store.get(key).body))
    return out


def _utc_days(start: datetime, end: datetime) -> list[str]:
    days, d = [], start.date()
    while d <= end.date():
        days.append(d.isoformat())
        d += timedelta(days=1)
    return days


def expected_slots(start: datetime, end: datetime, feed: FeedSchedule, collection_start: datetime) -> int:
    """Collector fetches scheduled in [start, end], from collection start, at the feed's cadence on each date."""
    return len(feed.slots(max(start, collection_start), end))


@functools.cache
def pipeline_version() -> str:
    """The code's git SHA, looked up once per process so every run in it records the same value."""
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5, check=True)
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


@functools.cache
def environment() -> dict:
    """Besides the code, what can change floating-point results: Python, the platform and the numeric libraries.
    Published days come from one environment (constraints.txt on GitHub's Linux runner)."""
    from importlib.metadata import version

    return {
        "python": platform.python_version(),
        "platform": f"{sys.platform}-{platform.machine().lower()}",
        "packages": {p: version(p) for p in ("numpy", "polars", "protobuf")},
    }


def process_service_date(
    store: Store,
    agency: Agency,
    service_date: date,
    thresholds: Thresholds,
    now: datetime,
    *,
    allow_partial: bool = False,
    did_not_run: Sequence[DidNotRun] | None = None,
) -> RunOutput:
    cache = FeedCache(store)
    sel = select_version(list_versions(store, agency.key), cache.get, service_date, agency.timezone)
    listed = scheduled_trips(sel.feed, service_date, agency.timezone)
    # Reviewed days (or mornings) a route didn't run although the schedule lists it: its trips leave the schedule,
    # as if the schedule had the exception. Reports that still name those trips stay matched (see `unmatched` below).
    scheduled, did_not_run_record = listed, []
    for e in load_did_not_run() if did_not_run is None else did_not_run:
        if e.service_date == service_date:
            removed = pl.col("route_short_name") == e.route
            record = {"route": e.route, "reason": e.reason, "source": e.source}
            if e.before_s is not None:
                starts_at = service_day_origin(service_date, agency.timezone) + timedelta(seconds=e.before_s)
                removed &= pl.col("start_utc") < starts_at
                record["before"] = e.before
            did_not_run_record.append({**record, "trips": scheduled.filter(removed).height})
            scheduled = scheduled.filter(~removed)
    window = observation_window(scheduled)
    if window is None:
        raise LookupError(f"no trips scheduled on {service_date}")
    final_at = window[1].replace(minute=0, second=0, microsecond=0) + timedelta(hours=1) + FINAL_AFTER
    final = now >= final_at
    if not final and not allow_partial:
        raise DataNotFinal(f"real-time data for {service_date} is not final until after {window[1].isoformat()}")

    frames: dict[str, list[pl.DataFrame]] = {"vehicle-positions": [], "trip-updates": []}
    inputs: dict[str, int] = {}
    decode_failures: list[str] = []
    captured: list[datetime] = []
    collector = {
        f.name: {
            "expected": expected_slots(*window, f, agency.collection_start),
            "captured": 0,
            "failed": 0,
        }
        for f in agency.feeds
    }
    for feed in frames:
        for day in _utc_days(*window):
            # Only snapshots inside the observation window: a day still being collected (or one compacted
            # later) must not change what the run reads or records.
            members = [
                m
                for m in load_day_members(store, agency.key, feed, day)
                if window[0] <= snapshot_time(day, m.name) <= window[1]
            ]
            inputs[f"{feed}/{day}"] = len(members)
            if feed in collector:  # counted from collection start, like "expected"
                counted = [m for m in members if snapshot_time(day, m.name) >= agency.collection_start]
                collector[feed]["captured"] += sum(m.name.endswith(".pb") for m in counted)
                collector[feed]["failed"] += sum(m.name.endswith(".err.json") for m in counted)
            df, failed = decode_members(feed, day, members)
            frames[feed].append(df)
            decode_failures += [f"{feed}/{day}/{n}" for n in failed]
            if feed == "vehicle-positions":
                bad = set(failed)
                captured += [
                    snapshot_time(day, m.name) for m in members if m.name.endswith(".pb") and m.name not in bad
                ]
    vp = pl.concat(frames["vehicle-positions"])
    tu = pl.concat(frames["trip-updates"])

    obs = trip_observations(vp, service_date)
    minutes = CapturedMinutes(captured)
    canceled = canceled_trip_ids(tu, service_date, scheduled)
    judged_all = classify_trips(scheduled, obs, canceled, minutes, thresholds, not_tracked_routes=frozenset())
    history = load_history(store, agency.key, service_date)
    route_list = select_route_list(store, agency.key, final_at)
    left_out, scope = route_scope(judged_all, route_list, thresholds, history, service_date)
    trips = leave_out_routes(judged_all, left_out).with_columns(schedule_sha256=pl.lit(sel.sha256))
    unmatched = unmatched_trip_ids(obs, listed)

    origin = service_day_origin(service_date, agency.timezone)
    raw_arrivals, tracks, arrival_stats = infer_arrivals(sel.feed, trips, vp, service_date, thresholds)
    classified = classify_arrivals(raw_arrivals, trips, origin, thresholds)
    metrics = daily_route_metrics(trips).join(
        on_time_metrics(classified, thresholds.on_time_min_timepoints_for_rate), on="route_id", how="left"
    )
    headways = headway_metrics(sel.feed, trips, classified, minutes, origin, thresholds)
    arrivals = classified.select(
        "trip_id", "route_id", "direction_id", "vehicle_id", "stop_sequence", "stop_id", "timepoint",
        "is_first", "is_last", pl.col("stop_dist_m").round(1), "arrival_utc", "departure_utc",
        "arrival_gap_s", "departure_gap_s", "scheduled_event_utc", "event_utc", pl.col("delay_s").round(1),
        "uncertain", "otp_class",
    ).sort("trip_id", "stop_sequence")  # fmt: skip

    meta = {
        "agency": agency.key,
        "service_date": service_date.isoformat(),
        "final": final,
        "pipeline_version": pipeline_version(),
        "environment": environment(),
        "thresholds": {k: sorted(v) if isinstance(v, frozenset) else v for k, v in thresholds.__dict__.items()},
        "schedule": {"key": sel.version.key, "sha256": sel.sha256, "selection": sel.reason},
        "observation_window_utc": [w.isoformat() for w in window],
        "input_snapshots": inputs,
        # Collector runs in the observation window: scheduled, stored, and fetches that failed (docs/methodology.md §8).
        "collector": collector,
        "decode_failures": decode_failures,
        "scheduled_trips": trips.height,
        "did_not_run": did_not_run_record,
        "status_counts": dict(sorted(trips.group_by("status").len().iter_rows())),
        "unmatched_trip_ids": unmatched.height,
        "routes_needing_review": routes_needing_review(metrics, thresholds.review_zero_observation_min_judged),
        "route_scope": scope,
        "arrivals": {
            **dict(sorted(arrival_stats.items())),
            "stop_estimates": arrivals.height,
            "departures_estimated": int(arrivals["departure_utc"].is_not_null().sum()),
            "events_uncertain": int((arrivals["event_utc"].is_not_null() & arrivals["uncertain"]).sum()),
            "timepoints_judged": int(arrivals["otp_class"].is_not_null().sum()),
        },
        "frequent_route_directions": headways.height,
        "accuracy": accuracy_summary(tracks, thresholds),
    }
    meta["alerts"] = route_alerts(meta, history, final_at)
    return RunOutput(trips, metrics, unmatched, arrivals, headways, meta, history)


def parquet_bytes(df: pl.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.write_parquet(buf, compression="zstd", compression_level=9, statistics=True)
    return buf.getvalue()


ARRIVAL_TIME_COLUMNS = ("arrival_utc", "departure_utc", "scheduled_event_utc")


def published_arrivals(arrivals: pl.DataFrame) -> pl.DataFrame:
    """The stored form of the arrivals table: every stop, times to the whole second, gaps and distances to the
    whole second / meter. Interpolation error is ~17 s (median), so nothing measurable is lost. Two columns
    are left out because they are exact functions of the others:
    event_utc = departure_utc, or arrival_utc at a trip's last stop; delay_s = event_utc - scheduled_event_utc.
    """
    whole_s = [pl.col(c).dt.round("1s").dt.cast_time_unit("ms") for c in ARRIVAL_TIME_COLUMNS]
    return arrivals.drop("event_utc", "delay_s").with_columns(
        *whole_s,
        *(pl.col(c).round(0).cast(pl.Int32) for c in ("arrival_gap_s", "departure_gap_s", "stop_dist_m")),
    )


def render_outputs(out: RunOutput) -> dict[str, bytes]:
    """Every output file for a run, by path relative to the agency folder. The run record comes last and holds
    the SHA-256 of every data file. No wall-clock values are written, so re-running a date with the same
    inputs and code gives byte-identical files."""
    d = out.meta["service_date"]
    files = {
        f"trips/service_date={d}/part.parquet": parquet_bytes(out.trips),
        f"daily_metrics/service_date={d}/part.parquet": parquet_bytes(out.metrics),
        f"unmatched_trips/service_date={d}/part.parquet": parquet_bytes(out.unmatched),
        f"arrivals/service_date={d}/part.parquet": parquet_bytes(published_arrivals(out.arrivals)),
        f"headways/service_date={d}/part.parquet": parquet_bytes(out.headways),
    }
    meta = {**out.meta, "outputs": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}}
    files[run_record_path(d)] = (json.dumps(meta, indent=2, sort_keys=True) + "\n").encode()
    return files


def run_record_path(service_date: str) -> str:
    return f"runs/service_date={service_date}.json"


def write_outputs(out: RunOutput, out_dir: Path) -> dict[str, str]:
    """Writes the files from `render_outputs` under out_dir/{agency}/; returns {relative path: sha256}."""
    files = render_outputs(out)
    for rel, data in files.items():
        path = out_dir / out.meta["agency"] / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return {rel: hashlib.sha256(data).hexdigest() for rel, data in files.items()}


def utcnow() -> datetime:
    return datetime.now(UTC)
