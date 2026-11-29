"""Builds the dashboard's JSON from the published outputs in processed/.

The site never reads raw data or R2 directly: this build runs before each Pages deploy and its files are
baked into the deploy (static, free to serve). Every number is recomputed from counts (rates are never
averaged across days), and every summary carries how much of the period it speaks for: days with data,
judged trips, and the share of tracked trips that could be judged.

Files, under {out}/{agency}/:
  index.json         dates, routes, thresholds (for the methodology page)
  overview.json      system and mode summaries for the latest day / 7 / 30 days, per-route summaries, daily series,
                     and trip detail per window (time of day, on time, cancellation notice, "canceled, then ran")
  routes/{slug}.json one route: daily series, trip detail per window (time of day, direction), a list of its
                     unobserved, canceled and canceled-then-ran trips, headways
  days/{date}.json   one service date, shaped like overview.json's windows (every published date; trip detail only
                     for the last 30 days)
  days/{date}-routes.json  that date's trip detail per route (last 30 days), loaded only for a route's breakdowns
  frequent.json      frequent route-directions: daily headway, bunching, gap and excess-wait figures
  feed-health.json   per date: collector coverage, decode failures, unmatched trips, accuracy, check flags

No wall-clock values are written, so the same published data gives byte-identical files.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl

from .config import load_direction_names
from .directions import direction_names
from .metrics import MODES, SYSTEM
from .publish import processed_key, published_dates
from .run import run_record_path
from .storage import Store

SCHEMA_VERSION = 3
WINDOWS = {"1d": 1, "7d": 7, "30d": 30}
TRIP_DETAIL_DAYS = 30  # trip detail (time of day, direction, cancellation notice) and trip lists cover this many days
RANK_MIN_JUDGED = 20  # routes with fewer judged trips in a window aren't ranked best/worst
MODE_OF_ROUTE_TYPE = {"3": "bus", "1": "rail", "2": "rail", "0": "mover"}
# Time-of-day bands by local scheduled start (hours from the service day's midnight; after midnight = night).
BANDS = (
    ("early", "Before 6 AM", 0, 6),
    ("am_peak", "6 to 9 AM", 6, 9),
    ("midday", "9 AM to 3 PM", 9, 15),
    ("pm_peak", "3 to 7 PM", 15, 19),
    ("evening", "7 to 10 PM", 19, 22),
    ("night", "10 PM and later", 22, 48),
)
TRIP_COUNTS = ("scheduled", "observed", "canceled", "unobserved", "no_data", "not_tracked", "unobserved_seen_briefly")
OTP_COUNTS = ("timepoints_judged", "on_time", "early", "late")
# Canceled trips by how long before the scheduled start the feed first showed the cancellation. The observation
# window opens an hour before the day's first trip, so "1 hour or more" is always observable.
NOTICE_COUNTS = (
    "canceled_notice_1h_plus",
    "canceled_notice_15_60m",
    "canceled_notice_under_15m",
    "canceled_after_start",
)
DETAIL_COUNTS = (*TRIP_COUNTS, "canceled_then_ran", *NOTICE_COUNTS, *OTP_COUNTS)
AGGREGATE_ROUTE_TYPES = {SYSTEM: None, **MODES}
HEADWAY_COLS = (
    "scheduled_headway_median_s", "headways", "headways_excluded", "observed_headway_median_s", "bunched", "gaps",
    "bunching_rate", "gap_rate", "excess_wait_s", "observed_share", "low_coverage",
)  # fmt: skip


@dataclass
class Processed:
    dates: list[str]
    runs: dict[str, dict]
    metrics: pl.DataFrame  # every date; column "key" = route_short_name, or the aggregate row's route_id
    headways: pl.DataFrame  # every date, with "key"
    trips: pl.DataFrame  # the last TRIP_DETAIL_DAYS dates only
    route_names: dict[str, str]  # route_short_name -> route_long_name, from the latest date's schedule
    # route_short_name -> {direction_id: rider-facing name}: from the schedule, then config.yaml's reviewed names
    direction_names: dict[str, dict[str, str]] = field(default_factory=dict)


def _parquet(store: Store, key: str) -> pl.DataFrame:
    return pl.read_parquet(io.BytesIO(store.get(key).body))


def _schedule_names(store: Store, schedule_key: str | None) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """Route long names and direction names from the schedule; reviewed direction names from config win."""
    reviewed = load_direction_names()
    if not schedule_key or not store.exists(schedule_key):
        return {}, reviewed
    with zipfile.ZipFile(io.BytesIO(store.get(schedule_key).body)) as z:
        rows = csv.DictReader(io.TextIOWrapper(z.open("routes.txt"), encoding="utf-8-sig"))
        names = {r["route_short_name"].strip(): r.get("route_long_name", "").strip() for r in rows}
        return names, {**direction_names(z), **reviewed}


def load_processed(
    store: Store,
    agency: str,
    trip_days: int = TRIP_DETAIL_DAYS,
    keep: Callable[[str, str, bytes, dict], None] | None = None,
) -> Processed:
    """Reads the published outputs: 1 LIST, 3 GETs per date, 2 more per recent date (trips, arrivals), 1 for the
    schedule. `keep` (downloads.py) also gets each trips and arrivals file as published, (table, date, bytes, run
    record), and the trips of dates that aren't recent: 1 more GET for each of those."""
    dates = sorted(published_dates(store, agency))
    if not dates:
        raise LookupError(f"nothing published under processed/{agency}/")
    runs = {d: json.loads(store.get(processed_key(agency, run_record_path(d))).body) for d in dates}
    key = pl.coalesce("route_short_name", "route_id").alias("key")
    metrics, headways, trips = [], [], []
    for d in dates:
        m = _parquet(store, processed_key(agency, f"daily_metrics/service_date={d}/part.parquet")).with_columns(key)
        metrics.append(m)
        h = _parquet(store, processed_key(agency, f"headways/service_date={d}/part.parquet"))
        headways.append(
            h.join(m.select("route_id", "key", "route_type"), on="route_id", how="left").with_columns(
                service_date=pl.lit(date.fromisoformat(d))
            )
        )

    def table(name: str, d: str) -> bytes:
        data = store.get(processed_key(agency, f"{name}/service_date={d}/part.parquet")).body
        if keep is not None:
            keep(name, d, data, runs[d])
        return data

    if keep is not None:
        for d in dates[:-trip_days]:
            table("trips", d)
    for d in dates[-trip_days:]:
        t = pl.read_parquet(io.BytesIO(table("trips", d)))
        a = pl.read_parquet(io.BytesIO(table("arrivals", d)))
        otp = (
            a.filter(pl.col("otp_class").is_not_null())
            .group_by("trip_id")
            .agg(
                pl.len().alias("timepoints_judged"),
                *((pl.col("otp_class") == c).sum().alias(c) for c in ("on_time", "early", "late")),
            )
        )
        trips.append(
            t.select(
                "service_date", "trip_id", "route_short_name", "route_id", "route_type", "direction_id",
                "start_utc", "status", "seen_briefly", "canceled_in_feed", "canceled_first_seen_utc",
            )
            .join(otp, on="trip_id", how="left")
            .with_columns(key, *(pl.col(c).fill_null(0).cast(pl.Int64) for c in OTP_COUNTS))
        )  # fmt: skip
    route_names, dir_names = _schedule_names(store, runs[dates[-1]].get("schedule", {}).get("key"))
    return Processed(
        dates=dates,
        runs=runs,
        metrics=pl.concat(metrics, how="diagonal_relaxed"),
        headways=pl.concat(headways, how="diagonal_relaxed"),
        trips=pl.concat(trips, how="diagonal_relaxed"),
        route_names=route_names,
        direction_names=dir_names,
    )


def _with_rates(df: pl.DataFrame, min_timepoints: int) -> pl.DataFrame:
    judged = pl.col("scheduled") - pl.col("no_data") - pl.col("not_tracked")
    tracked = pl.col("scheduled") - pl.col("not_tracked")
    out = df.with_columns(judged=judged).with_columns(
        unobserved_rate=pl.when(pl.col("judged") > 0).then(pl.col("unobserved") / pl.col("judged")),
        canceled_rate=pl.when(pl.col("judged") > 0).then(pl.col("canceled") / pl.col("judged")),
        observed_rate=pl.when(pl.col("judged") > 0).then(pl.col("observed") / pl.col("judged")),
        judged_share=pl.when(tracked > 0).then(pl.col("judged") / tracked),
    )
    if "timepoints_judged" in df.columns:
        n = pl.col("timepoints_judged")
        enough = n >= max(min_timepoints, 1)
        out = out.with_columns(
            on_time_rate=pl.when(enough).then(pl.col("on_time") / n),
            early_rate=pl.when(enough).then(pl.col("early") / n),
            late_rate=pl.when(enough).then(pl.col("late") / n),
        )
    return out


def summarize_metrics(metrics: pl.DataFrame, by: list[str], min_timepoints: int) -> pl.DataFrame:
    """Sums daily counts per group and recomputes every rate from the sums."""
    counts = [pl.col(c).fill_null(0).sum().alias(c) for c in (*TRIP_COUNTS, *OTP_COUNTS)]
    agg = metrics.group_by(by).agg(*counts, pl.col("service_date").n_unique().alias("days"))
    return _with_rates(agg, min_timepoints).sort(by)


def summarize_trips(trips: pl.DataFrame, by: list[str]) -> pl.DataFrame:
    s = pl.col("status")
    agg = trips.group_by(by).agg(
        pl.len().alias("scheduled"),
        *((s == name).sum().alias(name) for name in ("observed", "canceled", "unobserved", "no_data", "not_tracked")),
        ((s == "unobserved") & pl.col("seen_briefly")).sum().alias("unobserved_seen_briefly"),
        pl.col("service_date").n_unique().alias("days"),
    )
    return _with_rates(agg, 1).sort(by)


def summarize_trip_detail(trips: pl.DataFrame, by: list[str], min_timepoints: int) -> pl.DataFrame:
    """Trip-status counts plus what only the trips table knows: on-time counts at timepoints (observed trips),
    canceled trips by how much notice the feed gave, and trips shown canceled that ran anyway."""
    s = pl.col("status")
    canceled = s == "canceled"
    notice = (pl.col("start_utc") - pl.col("canceled_first_seen_utc")).dt.total_seconds()
    observed = s == "observed"
    agg = trips.group_by(by).agg(
        pl.len().alias("scheduled"),
        *((s == name).sum().alias(name) for name in ("observed", "canceled", "unobserved", "no_data", "not_tracked")),
        ((s == "unobserved") & pl.col("seen_briefly")).sum().alias("unobserved_seen_briefly"),
        (observed & pl.col("canceled_in_feed")).sum().alias("canceled_then_ran"),
        (canceled & (notice >= 3600)).sum().alias("canceled_notice_1h_plus"),
        (canceled & (notice >= 900) & (notice < 3600)).sum().alias("canceled_notice_15_60m"),
        (canceled & (notice >= 0) & (notice < 900)).sum().alias("canceled_notice_under_15m"),
        (canceled & (notice < 0)).sum().alias("canceled_after_start"),
        *(pl.when(observed).then(pl.col(c)).otherwise(0).sum().alias(c) for c in OTP_COUNTS),
        pl.col("service_date").n_unique().alias("days"),
    )
    return _with_rates(agg, min_timepoints).sort(by)


def _band_expr() -> pl.Expr:
    """Band of each trip's local scheduled start; hours count from the service day's midnight (25 = 1 AM next day)."""
    hours = (pl.col("start_local").dt.date() - pl.col("service_date")).dt.total_days() * 24 + pl.col(
        "start_local"
    ).dt.hour().cast(pl.Int64)
    expr = pl.lit(None, pl.String)
    for name, _, lo, hi in reversed(BANDS):
        expr = pl.when((hours >= lo) & (hours < hi)).then(pl.lit(name)).otherwise(expr)
    return expr.alias("band")


def _window_summary(rows: pl.DataFrame, end: date, days: int, min_timepoints: int) -> dict | None:
    """One summary over the `days` service dates ending at `end`, or None when none of them has data."""
    w = rows.filter(pl.col("service_date") >= end - timedelta(days=days - 1))
    if w.is_empty():
        return None
    return _records(summarize_metrics(w.with_columns(_one=pl.lit(1)), ["_one"], min_timepoints), ("_one",))[0]


def _clean(v):  # noqa: ANN001, ANN202 - JSON-ready values: rounded floats, ISO dates, no NaN
    if isinstance(v, float):
        return None if math.isnan(v) or math.isinf(v) else round(v, 4)
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_clean(x) for x in v]
    return v


def _records(df: pl.DataFrame, drop: tuple[str, ...] = ()) -> list[dict]:
    return [_clean(r) for r in df.drop([c for c in drop if c in df.columns]).iter_rows(named=True)]


def slug(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", key)


def _bands(df: pl.DataFrame) -> list[dict]:
    order = {name: i for i, (name, *_) in enumerate(BANDS)}
    labels = {name: label for name, label, *_ in BANDS}
    rows = ({**x, "label": labels[x["band"]]} for x in _records(df) if x["band"] is not None)
    return sorted(rows, key=lambda x: order[x["band"]])


def trip_detail(trips: pl.DataFrame, min_timepoints: int, *, directions: bool) -> dict | None:
    """Totals and time-of-day split (and direction split for one route) of a window's trips, or None if empty."""
    if trips.is_empty():
        return None
    out = {
        "totals": _records(
            summarize_trip_detail(trips.with_columns(_one=pl.lit(1)), ["_one"], min_timepoints), ("_one",)
        )[0],
        "time_of_day": _bands(summarize_trip_detail(trips, ["band"], min_timepoints)),
    }
    if directions:
        out["directions"] = _records(summarize_trip_detail(trips, ["direction_id"], min_timepoints))
    return out


def _by_date(df: pl.DataFrame) -> dict[str, pl.DataFrame]:
    return {str(d): g for (d,), g in df.group_by("service_date", maintain_order=True)}


def _by_date_and_key(df: pl.DataFrame) -> dict[tuple[str, str], pl.DataFrame]:
    return {(str(d), k): g for (d, k), g in df.group_by("service_date", "key", maintain_order=True)}


def day_files(m: pl.DataFrame, trips: pl.DataFrame, min_timepoints: int) -> dict[str, dict]:
    """One file per service date, so the site can show any single day: the same summaries as a window's, and the
    trip detail of the dates `trips` covers (per route in a second file)."""
    drop = ("service_date",)
    is_agg = pl.col("route_id").is_in([SYSTEM, *MODES])
    modes = _by_date(summarize_metrics(m.filter(is_agg), ["service_date", "key"], min_timepoints))
    routes = _by_date(summarize_metrics(m.filter(~is_agg), ["service_date", "key"], min_timepoints))
    files: dict[str, dict] = {}
    for d, g in modes.items():
        per_route = routes[d].filter(pl.col("scheduled") > pl.col("not_tracked")) if d in routes else g.clear()
        files[f"days/{d}.json"] = {
            "service_date": d,
            "window": {
                "start": d,
                "end": d,
                "days_expected": 1,
                "days_with_data": 1,
                "modes": {r["key"]: r for r in _records(g, drop)},
                "routes": _records(per_route, drop),
            },
            "trip_detail": {},
        }
    tracked = trips.filter(pl.col("status") != "not_tracked")  # as daily_metrics' aggregate rows
    for agg_key, types in AGGREGATE_ROUTE_TYPES.items():
        sel = tracked if types is None else tracked.filter(pl.col("route_type").is_in(types))
        bands = _by_date(summarize_trip_detail(sel, ["service_date", "band"], min_timepoints))
        for d, g in _by_date(summarize_trip_detail(sel, ["service_date"], min_timepoints)).items():
            files[f"days/{d}.json"]["trip_detail"][agg_key] = {
                "totals": _records(g, drop)[0],
                "time_of_day": _bands(bands[d].drop("service_date")),
            }
    by_key = ("service_date", "key")
    bands = _by_date_and_key(summarize_trip_detail(tracked, [*by_key, "band"], min_timepoints))
    directions = _by_date_and_key(summarize_trip_detail(tracked, [*by_key, "direction_id"], min_timepoints))
    for (d, k), g in _by_date_and_key(summarize_trip_detail(tracked, [*by_key], min_timepoints)).items():
        f = files.setdefault(f"days/{d}-routes.json", {"service_date": d, "routes": {}})
        f["routes"][k] = {
            "totals": _records(g, by_key)[0],
            "time_of_day": _bands(bands[d, k].drop(by_key)),
            "directions": _records(directions[d, k], by_key),
        }
    return files


def under_review(day: pl.DataFrame, routes: list[str]) -> dict | None:
    """The latest day's tracked routes with no observed trips, which wait for the owner's review while counted as
    unobserved, and the system's unobserved rate without them, so a feed gap can't pass for missing service."""
    if not routes:
        return None
    rev = day.filter(pl.col("key").is_in(routes))
    system = day.filter(pl.col("route_id") == SYSTEM)
    if system.height != 1:
        return None
    judged = int(system["judged"][0]) - int(rev["judged"].sum())
    unobserved = int(system["unobserved"][0]) - int(rev["unobserved"].sum())
    return {
        "service_date": day["service_date"][0],
        "routes": sorted(routes),
        "trips": int(rev["judged"].sum()),
        "unobserved_rate_without": unobserved / judged if judged > 0 else None,
    }


def build_site_data(p: Processed, tz: ZoneInfo) -> dict[str, dict]:
    """Every site file as {relative path: JSON-ready object} (dates as ISO strings, floats rounded)."""
    latest = p.runs[p.dates[-1]]
    th = latest.get("thresholds", {})
    min_tp = int(th.get("on_time_min_timepoints_for_rate", 20))
    end = date.fromisoformat(p.dates[-1])
    aggregates = [SYSTEM, *MODES]
    m = p.metrics
    routes_m = m.filter(~pl.col("route_id").is_in(aggregates))

    def window(n: int) -> tuple[date, pl.DataFrame]:
        start = end - timedelta(days=n - 1)
        return start, m.filter(pl.col("service_date") >= start)

    overview_windows = {}
    for name, n in WINDOWS.items():
        start, wm = window(n)
        modes = summarize_metrics(wm.filter(pl.col("route_id").is_in(aggregates)), ["key"], min_tp)
        per_route = summarize_metrics(wm.filter(~pl.col("route_id").is_in(aggregates)), ["key"], min_tp)
        overview_windows[name] = {
            "start": start,
            "end": end,
            "days_expected": n,
            "days_with_data": wm["service_date"].n_unique(),
            "modes": {r["key"]: r for r in _records(modes)},
            "routes": _records(per_route.filter(pl.col("scheduled") > pl.col("not_tracked"))),
        }
    trips = p.trips.with_columns(start_local=pl.col("start_utc").dt.convert_time_zone(tz.key)).with_columns(
        _band_expr()
    )

    def trip_window(t: pl.DataFrame, n: int) -> pl.DataFrame:
        return t.filter(pl.col("service_date") >= end - timedelta(days=n - 1))

    overview_detail = {}
    for name, n in WINDOWS.items():
        wt = trip_window(trips, n).filter(pl.col("status") != "not_tracked")  # as daily_metrics' aggregate rows
        overview_detail[name] = {}
        for agg_key, types in AGGREGATE_ROUTE_TYPES.items():
            sel = wt if types is None else wt.filter(pl.col("route_type").is_in(types))
            detail = trip_detail(sel, min_tp, directions=False)
            if detail is not None:
                overview_detail[name][agg_key] = detail
    daily_modes = summarize_metrics(m.filter(pl.col("route_id").is_in(aggregates)), ["service_date", "key"], min_tp)
    overview = {
        "latest_date": end,
        "rank_min_judged": RANK_MIN_JUDGED,
        "under_review": under_review(m.filter(pl.col("service_date") == end), latest.get("routes_needing_review", [])),
        "windows": overview_windows,
        "trip_detail_days": trips["service_date"].n_unique(),
        "trip_detail": overview_detail,
        "daily": [
            {"service_date": d, "modes": {r["key"]: r for r in _records(g, ("service_date",))}}
            for (d,), g in daily_modes.group_by("service_date", maintain_order=True)
        ],
    }

    # Route metadata: latest appearance of each route.
    meta = (
        routes_m.sort("service_date")
        .group_by("key", maintain_order=True)
        .agg(pl.col("route_type").last(), (pl.col("scheduled") > pl.col("not_tracked")).any().alias("tracked"))
        .sort("key")
    )
    headways = p.headways
    routes_index, route_files = [], {}
    for r in meta.iter_rows(named=True):
        k = r["key"]
        f = f"routes/{slug(k)}.json"
        mode = MODE_OF_ROUTE_TYPE.get(r["route_type"] or "", "other")
        routes_index.append(
            {
                "key": k,
                "long_name": p.route_names.get(k) or None,
                "route_type": r["route_type"],
                "mode": mode,
                "tracked": r["tracked"],
                "file": f,
                "directions": p.direction_names.get(k, {}),
            }
        )
        rm = routes_m.filter(pl.col("key") == k)
        daily = summarize_metrics(rm, ["service_date"], min_tp).join(
            rm.group_by("service_date").agg(pl.col("median_delay_s").first(), pl.col("p90_delay_s").first()),
            on="service_date",
            how="left",
        )
        rt = trips.filter(pl.col("key") == k)
        listed = rt.with_columns(
            kind=pl.when(pl.col("status") == "unobserved")
            .then(pl.lit("unobserved"))
            .when(pl.col("status") == "canceled")
            .then(pl.lit("canceled"))
            .when((pl.col("status") == "observed") & pl.col("canceled_in_feed"))
            .then(pl.lit("canceled_then_ran")),
            notice_s=(pl.col("start_utc") - pl.col("canceled_first_seen_utc")).dt.total_seconds(),
        ).filter(pl.col("kind").is_not_null())
        listed = listed.sort("service_date", "start_utc", "trip_id")
        route_files[f] = {
            "key": k,
            "long_name": p.route_names.get(k) or None,
            "mode": mode,
            "route_type": r["route_type"],
            "tracked": r["tracked"],
            "daily": _records(daily.sort("service_date")),
            "windows": {name: _window_summary(rm, end, n, min_tp) for name, n in WINDOWS.items()},
            "trip_detail_days": rt["service_date"].n_unique(),
            "trip_detail": {
                name: trip_detail(trip_window(rt, n), min_tp, directions=True) for name, n in WINDOWS.items()
            },
            "trip_list": [
                {
                    "service_date": x["service_date"],
                    "trip_id": x["trip_id"],
                    "direction_id": x["direction_id"],
                    "start_local": x["start_local"],
                    "kind": x["kind"],
                    "seen_briefly": x["seen_briefly"],
                    "notice_s": x["notice_s"] if x["kind"] != "unobserved" else None,
                }
                for x in _records(listed)
            ],
            "headways": _records(
                headways.filter(pl.col("key") == k)
                .sort("service_date", "direction_id")
                .select("service_date", "direction_id", *HEADWAY_COLS)
            ),
        }

    frequent = []
    for (k, direction), g in headways.sort("key", "direction_id").group_by(
        ["key", "direction_id"], maintain_order=True
    ):
        g = g.sort("service_date")
        last7 = g.filter(pl.col("service_date") >= end - timedelta(days=6))
        # Days with too few of the route's vehicles in the feed measure the feed, not the spacing (the gaps
        # between the cars that do report look long): they stay in "daily", flagged, but out of the window.
        usable = last7.filter(~pl.col("low_coverage"))
        n, bunched, gaps = int(usable["headways"].sum()), int(usable["bunched"].sum()), int(usable["gaps"].sum())
        frequent.append(
            {
                "key": k,
                "direction_id": direction,
                "mode": MODE_OF_ROUTE_TYPE.get(g["route_type"][0] or "", "other"),
                "daily": _records(g.select("service_date", *HEADWAY_COLS)),
                "window_7d": {
                    "days": last7.height,
                    "days_used": usable.height,
                    "headways": n,
                    "bunched": bunched,
                    "gaps": gaps,
                    "bunching_rate": bunched / n if n else None,
                    "gap_rate": gaps / n if n else None,
                    "low_coverage_days": int(last7["low_coverage"].sum()),
                },
            }
        )

    health = []
    for d in p.dates:
        run = p.runs[d]
        day = m.filter(pl.col("service_date") == date.fromisoformat(d))
        system = day.filter(pl.col("route_id") == SYSTEM)
        key_of = dict(day.select("route_id", "key").iter_rows())  # the checks name routes by the schedule's internal ID
        collector = {
            feed: {**c, "coverage": c["captured"] / c["expected"] if c["expected"] else None}
            for feed, c in sorted((run.get("collector") or {}).items())
        }
        health.append(
            {
                "service_date": d,
                "collector": collector or None,
                "judged_share": system["judged_share"][0] if system.height else None,
                "decode_failures": len(run.get("decode_failures", [])),
                "unmatched_trip_ids": run.get("unmatched_trip_ids"),
                "routes_needing_review": run.get("routes_needing_review", []),
                "flags": [
                    {**f, "key": key_of.get(f["route_id"], f["route_id"])}
                    for f in (run.get("checks") or {}).get("flags", [])
                ],
                "alerts": run.get("alerts", []),
                "accuracy": run.get("accuracy"),
                "schedule_sha256": run.get("schedule", {}).get("sha256"),
                "pipeline_version": run.get("pipeline_version"),
            }
        )

    index = {
        "schema_version": SCHEMA_VERSION,
        "agency": latest.get("agency"),
        "timezone": tz.key,
        "first_date": p.dates[0],
        "latest_date": p.dates[-1],
        "dates": p.dates,
        "windows": WINDOWS,
        "trip_detail_days": TRIP_DETAIL_DAYS,
        "time_of_day_bands": [{"band": b, "label": label} for b, label, *_ in BANDS],
        "routes": routes_index,
        "thresholds": th,
        "pipeline_version": latest.get("pipeline_version"),
        "accuracy_source": (latest.get("accuracy") or {}).get("source"),
    }
    files = {
        "index.json": index,
        "overview.json": overview,
        "frequent.json": {"latest_date": end, "route_directions": frequent},
        "feed-health.json": {"daily": health},
        **day_files(m, trips, min_tp),
        **route_files,
    }
    return {k: _clean(v) for k, v in files.items()}


def dump(obj: dict) -> bytes:
    return (json.dumps(_clean(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def write_site_data(files: dict[str, dict], out_dir: Path, agency: str) -> dict[str, int]:
    """Writes each file under out_dir/agency/; returns {relative path: bytes}."""
    sizes = {}
    for rel, obj in sorted(files.items()):
        data = dump(obj)
        path = out_dir / agency / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        sizes[rel] = len(data)
    return sizes
