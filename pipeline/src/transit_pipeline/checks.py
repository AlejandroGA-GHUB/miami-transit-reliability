"""Data checks run on every daily output before it is published (spec §12.2).

Errors block publishing (the date stays pending and the workflow fails). Flags are published with the run
record for review: they are signals, not proof that something is wrong.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date

import polars as pl

STATUSES = {"observed", "canceled", "unobserved", "no_data", "not_tracked"}
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def independent_trip_count(zip_bytes: bytes, service_date: date) -> int:
    """Trips scheduled on `service_date`, counted with the csv module only (no shared code with schedule.py)."""
    d = service_date.strftime("%Y%m%d")
    weekday = _WEEKDAYS[service_date.weekday()]
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        names = set(z.namelist())

        def rows(name: str) -> list[dict[str, str]]:
            if name not in names:
                return []
            return list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig")))

        active = {
            r["service_id"]
            for r in rows("calendar.txt")
            if r["start_date"].strip() <= d <= r["end_date"].strip() and r[weekday].strip() == "1"
        }
        for r in rows("calendar_dates.txt"):
            if r["date"].strip() == d:
                if r["exception_type"].strip() == "1":
                    active.add(r["service_id"])
                else:
                    active.discard(r["service_id"])
        return sum(1 for r in rows("trips.txt") if r["service_id"] in active)


def metric_jumps(today: pl.DataFrame, previous: pl.DataFrame | None, max_points: float, min_judged: int) -> list[dict]:
    """Routes whose unobserved rate moved more than `max_points` (0.15 = 15 points) since the previous day."""
    if previous is None or previous.is_empty():
        return []
    cols = ["route_id", "judged", "unobserved_rate"]
    j = today.select(cols).join(previous.select(cols), on="route_id", suffix="_prev")
    j = j.filter(
        (pl.col("judged") >= min_judged)
        & (pl.col("judged_prev") >= min_judged)
        & ((pl.col("unobserved_rate") - pl.col("unobserved_rate_prev")).abs() > max_points)
    )
    return [
        {
            "check": "unobserved_rate_jump",
            "route_id": r["route_id"],
            "previous": round(r["unobserved_rate_prev"], 4),
            "today": round(r["unobserved_rate"], 4),
        }
        for r in j.sort("route_id").iter_rows(named=True)
    ]


def run_checks(
    trips: pl.DataFrame,
    metrics: pl.DataFrame,
    zip_bytes: bytes,
    service_date: date,
    previous_metrics: pl.DataFrame | None,
    *,
    jump_points: float,
    jump_min_judged: int,
) -> dict:
    errors: list[str] = []
    independent = independent_trip_count(zip_bytes, service_date)
    if trips.height != independent:
        errors.append(f"scheduled trips {trips.height} != independent count {independent}")
    dupes = trips.height - trips["trip_id"].n_unique()
    if dupes:
        errors.append(f"{dupes} trip_ids appear more than once (a trip in two statuses)")
    unknown = sorted(set(trips["status"].unique().to_list()) - STATUSES)
    if unknown:
        errors.append(f"unknown trip statuses: {unknown}")
    if "judged_share" not in metrics.columns or metrics.height == 0:
        errors.append("daily metrics have no coverage column")
    else:
        system = metrics.filter(pl.col("route_id") == "ALL")
        if system.height != 1:
            errors.append("daily metrics have no system-wide (ALL) row")
    return {
        "independent_scheduled_trips": independent,
        "errors": errors,
        "flags": metric_jumps(metrics, previous_metrics, jump_points, jump_min_judged),
    }
