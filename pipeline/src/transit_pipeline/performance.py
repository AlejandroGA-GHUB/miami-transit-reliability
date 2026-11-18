"""On-time performance at timepoints and headway metrics for frequent routes (spec §5).

Both are built from inferred arrivals (arrivals.py), so they inherit its limits: estimates come from the
vehicles' own GPS reports about once a minute, and uncertain estimates (long gaps between reports) are left
out. Headways describe vehicles *observed* in the feed; a bus whose GPS is off looks like a gap.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import polars as pl

from .config import Thresholds
from .match import CapturedMinutes
from .metrics import MODES, SYSTEM
from .schedule import GtfsFeed

OTP_CLASSES = ("early", "on_time", "late")
# A trip with no usable estimate at a stop within this long of a headway makes that headway unknowable.
AMBIGUITY_PAD_S = 300


def average_wait(headways: np.ndarray) -> float:
    """Expected wait for a passenger arriving at random: sum(h^2) / (2 * sum(h))."""
    h = np.asarray(headways, dtype=float)
    return float((h * h).sum() / (2 * h.sum())) if h.size and h.sum() > 0 else float("nan")


def classify_arrivals(arrivals: pl.DataFrame, trips: pl.DataFrame, origin: datetime, th: Thresholds) -> pl.DataFrame:
    """Adds route fields, scheduled time, delay and an on-time class (null where not judged)."""
    judged = (
        pl.col("timepoint")
        & ~pl.col("uncertain").fill_null(True)
        & pl.col("estimated_utc").is_not_null()
        & pl.col("scheduled_s").is_not_null()
    )
    delay = pl.col("delay_s")
    return (
        arrivals.join(
            trips.select("trip_id", "route_id", "route_short_name", "route_type", "direction_id"),
            on="trip_id",
            how="left",
        )
        .with_columns(scheduled_utc=pl.lit(origin) + pl.duration(seconds=pl.col("scheduled_s")))
        .with_columns(delay_s=(pl.col("estimated_utc") - pl.col("scheduled_utc")).dt.total_milliseconds() / 1000)
        .with_columns(
            otp_class=pl.when(~judged)
            .then(None)
            .when(delay < -th.on_time_early_s)
            .then(pl.lit("early"))
            .when(delay > th.on_time_late_s)
            .then(pl.lit("late"))
            .otherwise(pl.lit("on_time"))
        )
    )


def _otp(df: pl.DataFrame, by: list[str]) -> pl.DataFrame:
    c = pl.col("otp_class")
    j = df.filter(c.is_not_null())
    exprs = [
        pl.len().alias("timepoint_arrivals"),
        (c == "on_time").sum().alias("on_time"),
        (c == "early").sum().alias("early"),
        (c == "late").sum().alias("late"),
        pl.col("delay_s").median().alias("median_delay_s"),
        pl.col("delay_s").quantile(0.9, "nearest").alias("p90_delay_s"),
    ]
    return j.group_by(by).agg(exprs) if by else j.select(exprs)


def on_time_metrics(classified: pl.DataFrame) -> pl.DataFrame:
    """Per route plus ALL / mode aggregates: judged timepoint arrivals and the share early, on time, late."""
    per_route = _otp(classified, ["route_id"])
    agg = [_otp(classified, []).with_columns(route_id=pl.lit(SYSTEM))]
    for name, types in MODES.items():
        agg.append(_otp(classified.filter(pl.col("route_type").is_in(types)), []).with_columns(route_id=pl.lit(name)))
    out = pl.concat([*(a.select(per_route.columns) for a in agg), per_route], how="vertical_relaxed")
    n = pl.col("timepoint_arrivals")
    return out.with_columns(
        on_time_rate=pl.when(n > 0).then(pl.col("on_time") / n),
        early_rate=pl.when(n > 0).then(pl.col("early") / n),
        late_rate=pl.when(n > 0).then(pl.col("late") / n),
    )


def _median_headway(times: np.ndarray, lo: float, hi: float) -> float | None:
    t = np.sort(times)
    h = np.diff(t)
    mid = (t[:-1] + t[1:]) / 2
    sel = h[(mid >= lo) & (mid < hi) & (h > 0)]
    return float(np.median(sel)) if sel.size else None


def headway_metrics(
    feed: GtfsFeed,
    trips: pl.DataFrame,
    classified: pl.DataFrame,
    captured: CapturedMinutes,
    origin: datetime,
    th: Thresholds,
) -> pl.DataFrame:
    """One row per frequent route direction: observed headways at timepoints vs the schedule.

    A headway (time between consecutive observed vehicles at a stop) is left out when the collector
    missed any minute inside it, or when a trip that was not reliably tracked at that stop (no data, or
    observed but no confident estimate there) was scheduled within 5 minutes of it.
    """
    scope = trips.filter(pl.col("status") != "not_tracked").select("trip_id", "route_id", "direction_id", "status")
    sched = (
        feed.stop_times.join(scope, on="trip_id", how="inner")
        .filter((pl.col("timepoint") == 1) | (pl.col("timepoint").is_null() & pl.col("arrival_s").is_not_null()))
        .with_columns(sched_s=pl.coalesce("arrival_s", "departure_s"))
        .filter(pl.col("sched_s").is_not_null())
        .join(
            classified.select("trip_id", "stop_sequence", "estimated_utc", "uncertain"),
            on=["trip_id", "stop_sequence"],
            how="left",
        )
        .sort("route_id", "direction_id", "stop_id", "sched_s", "trip_id")
    )
    origin_s = origin.timestamp()
    rows = []
    for (route_id, direction_id), g in sched.group_by(["route_id", "direction_id"], maintain_order=False):
        per_stop = g.partition_by("stop_id", as_dict=True)
        meds = [
            m
            for s in per_stop.values()
            if (
                m := _median_headway(
                    s["sched_s"].to_numpy().astype(float), th.frequent_window_start_s, th.frequent_window_end_s
                )
            )
            is not None
        ]
        if not meds or float(np.median(meds)) > th.frequent_max_headway_s:
            continue
        sched_med = float(np.median(meds))
        kept_h, refs, wait_actual, wait_sched, weights = [], [], [], [], []
        excluded = 0
        for s in per_stop.values():
            s_times = np.sort(s["sched_s"].to_numpy().astype(float))
            ok = s.filter(pl.col("estimated_utc").is_not_null() & ~pl.col("uncertain").fill_null(True))
            est = np.sort(ok["estimated_utc"].dt.epoch("ms").to_numpy() / 1000 - origin_s)
            amb = (
                s.filter(
                    (pl.col("status") == "no_data")
                    | (
                        (pl.col("status") == "observed")
                        & (pl.col("estimated_utc").is_null() | pl.col("uncertain").fill_null(True))
                    )
                )["sched_s"]
                .to_numpy()
                .astype(float)
            )
            if est.size < 2:
                continue
            s_h = np.diff(s_times)
            s_mid = (s_times[:-1] + s_times[1:]) / 2
            stop_h = []
            for a, b in zip(est[:-1], est[1:], strict=True):
                if b <= a:
                    continue
                if amb.size and ((amb >= a - AMBIGUITY_PAD_S) & (amb <= b + AMBIGUITY_PAD_S)).any():
                    excluded += 1
                    continue
                t0 = origin + timedelta(seconds=float(a))
                t1 = origin + timedelta(seconds=float(b))
                if captured.share(t0, t1) < 1.0:
                    excluded += 1
                    continue
                near = s_h[(np.abs(s_mid - b) <= 1800) & (s_h > 0)]
                ref = float(np.median(near)) if near.size else sched_med
                stop_h.append(b - a)
                refs.append(ref)
            if not stop_h:
                continue
            kept_h += stop_h
            span = (est[0], est[-1])
            inside = s_h[(s_times[:-1] >= span[0]) & (s_times[1:] <= span[1]) & (s_h > 0)]
            if inside.size:
                wait_actual.append(average_wait(np.array(stop_h)))
                wait_sched.append(average_wait(inside))
                weights.append(float(np.sum(stop_h)))
        h, r = np.array(kept_h), np.array(refs)
        ewt = float(np.average(np.array(wait_actual) - np.array(wait_sched), weights=weights)) if weights else None
        rows.append(
            {
                "route_id": route_id,
                "direction_id": direction_id,
                "scheduled_headway_median_s": sched_med,
                "headways": int(h.size),
                "headways_excluded": excluded,
                "observed_headway_median_s": float(np.median(h)) if h.size else None,
                "bunched": int((h < th.bunch_ratio * r).sum()),
                "gaps": int((h > th.gap_ratio * r).sum()),
                "excess_wait_s": ewt,
            }
        )
    schema = {
        "route_id": pl.String,
        "direction_id": pl.String,
        "scheduled_headway_median_s": pl.Float64,
        "headways": pl.Int64,
        "headways_excluded": pl.Int64,
        "observed_headway_median_s": pl.Float64,
        "bunched": pl.Int64,
        "gaps": pl.Int64,
        "excess_wait_s": pl.Float64,
    }
    out = pl.DataFrame(rows, schema=schema)
    n = pl.col("headways")
    return out.with_columns(
        bunching_rate=pl.when(n > 0).then(pl.col("bunched") / n),
        gap_rate=pl.when(n > 0).then(pl.col("gaps") / n),
    ).sort("route_id", "direction_id")
