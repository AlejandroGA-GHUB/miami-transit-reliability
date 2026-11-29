"""Data checks run on every daily output before it is published (docs/methodology.md §8).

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


DAY_TYPES = ("weekday", "saturday", "sunday")


def weekday_class(d: date) -> str:
    return {5: "saturday", 6: "sunday"}.get(d.weekday(), "weekday")


def route_day_types(zip_bytes: bytes, service_date: date) -> dict[str, str]:
    """Which regular service each route runs on a date: weekday, saturday or sunday, by the calendar pattern most
    of its trips follow, plus the same for the aggregate rows (all trips). Per route because holidays mix: on
    Thanksgiving 2026 Metrobus and Metrorail run Sunday service while Metromover runs weekday service. A route
    whose trips come only from one-off calendar dates gets the date's own weekday class."""
    from .metrics import MODES, SYSTEM

    d = service_date.strftime("%Y%m%d")
    weekday = _WEEKDAYS[service_date.weekday()]
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        names = set(z.namelist())

        def rows(name: str) -> list[dict[str, str]]:
            if name not in names:
                return []
            return list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig")))

        calendar = {r["service_id"]: r for r in rows("calendar.txt")}
        route_type = {r["route_id"]: r.get("route_type", "").strip() for r in rows("routes.txt")}
        active = {
            sid
            for sid, r in calendar.items()
            if r["start_date"].strip() <= d <= r["end_date"].strip() and r[weekday].strip() == "1"
        }
        for r in rows("calendar_dates.txt"):
            if r["date"].strip() == d:
                (active.add if r["exception_type"].strip() == "1" else active.discard)(r["service_id"])
        votes: dict[str, dict[str, int]] = {}
        for r in rows("trips.txt"):
            if r["service_id"] not in active:
                continue
            c = calendar.get(r["service_id"])
            kind = None
            if c is not None:
                if any(c[w].strip() == "1" for w in _WEEKDAYS[:5]):
                    kind = "weekday"
                elif c["saturday"].strip() == "1":
                    kind = "saturday"
                elif c["sunday"].strip() == "1":
                    kind = "sunday"
            v = votes.setdefault(r["route_id"], dict.fromkeys(DAY_TYPES, 0))
            if kind:
                v[kind] += 1
    fallback = weekday_class(service_date)

    def pick(v: dict[str, int]) -> str:
        best = max(DAY_TYPES, key=lambda k: v[k])
        return best if v[best] else fallback

    def summed(routes: list[str]) -> dict[str, int]:
        return {k: sum(votes[r][k] for r in routes) for k in DAY_TYPES}

    out = {route: pick(v) for route, v in votes.items()}
    out[SYSTEM] = pick(summed(list(votes)))
    for agg, types in MODES.items():
        out[agg] = pick(summed([r for r in votes if route_type.get(r) in types]))
    return dict(sorted(out.items()))


def metric_jumps(today: pl.DataFrame, previous: pl.DataFrame | None, max_points: float, min_judged: int) -> list[dict]:
    """Routes whose unobserved rate moved more than `max_points` (0.15 = 15 points) since the previous date of
    the same day type."""
    if previous is None or previous.is_empty():
        return []
    cols = ["route_id", "judged", "unobserved_rate"]
    prev_cols = [*cols, "service_date"] if "service_date" in previous.columns else cols
    j = today.select(cols).join(previous.select(prev_cols), on="route_id", suffix="_prev")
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
            "previous_date": str(r["service_date"]) if r.get("service_date") is not None else None,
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
    did_not_run_trips: int = 0,
) -> dict:
    """`did_not_run_trips`: trips the run removed from the schedule as reviewed did-not-run days; the
    independent count still includes them."""
    errors: list[str] = []
    independent = independent_trip_count(zip_bytes, service_date)
    if trips.height + did_not_run_trips != independent:
        removed = f" + {did_not_run_trips} did not run" if did_not_run_trips else ""
        errors.append(f"scheduled trips {trips.height}{removed} != independent count {independent}")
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
