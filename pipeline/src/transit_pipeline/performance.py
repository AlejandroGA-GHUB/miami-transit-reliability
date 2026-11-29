"""On-time performance at timepoints and headway metrics for frequent routes (docs/methodology.md).

Both are built from inferred stop times (arrivals.py), so they inherit its limits: estimates come from the
vehicles' own GPS reports about once a minute, and estimates bracketed by long report gaps are left out.

Choices, each from measuring the 2026-11-18 data (docs/decisions.md):
- A stop is judged by its **departure** (a bus that leaves early is the one riders miss; buses arriving early
  at a timepoint and holding are on time), except the last stop, judged by arrival.
- The **first stop is not judged**: vehicles reposition around terminals before leaving, and minute-level
  GPS can't tell that from a departure.
- On-time is judged only for `on_time_route_types` (buses). Rail and Metromover trip labels in the feed
  don't follow the timetable trip-for-trip, so those modes are measured by headways instead.
- Headways describe vehicles *observed* in the feed; a bus whose GPS is off looks like a gap.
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
    """Adds route fields, the judged event (departure, or arrival at the last stop), its delay, whether it is
    uncertain, and an on-time class (null where not judged)."""
    last = pl.col("is_last")
    event_s = pl.when(last).then(pl.col("scheduled_arrival_s")).otherwise(pl.col("scheduled_departure_s"))
    judged = (
        pl.col("timepoint")
        & ~pl.col("is_first")
        & pl.col("route_type").is_in(sorted(th.on_time_route_types))
        & ~pl.col("uncertain")
        & pl.col("event_utc").is_not_null()
        & pl.col("scheduled_event_utc").is_not_null()
    )
    delay = pl.col("delay_s")
    return (
        arrivals.join(
            trips.select("trip_id", "route_id", "route_short_name", "route_type", "direction_id"),
            on="trip_id",
            how="left",
        )
        .with_columns(
            event_utc=pl.when(last).then(pl.col("arrival_utc")).otherwise(pl.col("departure_utc")),
            event_gap_s=pl.when(last).then(pl.col("arrival_gap_s")).otherwise(pl.col("departure_gap_s")),
            scheduled_event_utc=pl.lit(origin) + pl.duration(seconds=event_s),
        )
        .with_columns(
            delay_s=(pl.col("event_utc") - pl.col("scheduled_event_utc")).dt.total_milliseconds() / 1000,
            uncertain=pl.col("event_gap_s").is_null() | (pl.col("event_gap_s") > th.max_interp_gap_s),
        )
        .with_columns(
            otp_class=pl.when(~judged)
            .then(None)
            .when((delay < -th.on_time_early_s) & ~(last & th.on_time_early_ok_at_last_stop))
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
        pl.len().alias("timepoints_judged"),
        (c == "on_time").sum().alias("on_time"),
        (c == "early").sum().alias("early"),
        (c == "late").sum().alias("late"),
        pl.col("delay_s").median().alias("median_delay_s"),
        pl.col("delay_s").quantile(0.9, "nearest").alias("p90_delay_s"),
    ]
    return j.group_by(by).agg(exprs) if by else j.select(exprs)


def on_time_metrics(classified: pl.DataFrame, min_judged: int = 1) -> pl.DataFrame:
    """Per route plus ALL / mode aggregates: judged timepoints and the share early, on time, late.
    Rates are null below `min_judged` timepoints; the counts are always kept."""
    per_route = _otp(classified, ["route_id"])
    agg = [_otp(classified, []).with_columns(route_id=pl.lit(SYSTEM))]
    for name, types in MODES.items():
        agg.append(_otp(classified.filter(pl.col("route_type").is_in(types)), []).with_columns(route_id=pl.lit(name)))
    out = pl.concat([*(a.select(per_route.columns) for a in agg), per_route], how="vertical_relaxed")
    n = pl.col("timepoints_judged")
    enough = n >= max(min_judged, 1)
    return out.with_columns(
        on_time_rate=pl.when(enough).then(pl.col("on_time") / n),
        early_rate=pl.when(enough).then(pl.col("early") / n),
        late_rate=pl.when(enough).then(pl.col("late") / n),
    )


def _median_headway(times: np.ndarray, lo: float, hi: float) -> float | None:
    t = np.sort(times)
    h = np.diff(t)
    mid = (t[:-1] + t[1:]) / 2
    sel = h[(mid >= lo) & (mid < hi) & (h > 0)]
    return float(np.median(sel)) if sel.size else None


def merge_coupled(times: np.ndarray, window_s: float) -> np.ndarray:
    """Sorted pass times with passes within `window_s` of the previous kept pass merged into it: coupled
    cars that report as separate vehicles count as one train."""
    t = np.sort(times)
    if t.size == 0:
        return t
    keep = [t[0]]
    for x in t[1:]:
        if x - keep[-1] > window_s:
            keep.append(x)
    return np.array(keep)


HEADWAY_SCHEMA = {
    "route_id": pl.String,
    "direction_id": pl.String,
    "scheduled_headway_median_s": pl.Float64,
    "headways": pl.Int64,
    "headways_excluded": pl.Int64,
    "observed_headway_median_s": pl.Float64,
    "bunched": pl.Int64,
    "gaps": pl.Int64,
    "excess_wait_s": pl.Float64,
    "observed_share": pl.Float64,
}


def headway_metrics(
    feed: GtfsFeed,
    trips: pl.DataFrame,
    classified: pl.DataFrame,
    captured: CapturedMinutes,
    origin: datetime,
    th: Thresholds,
) -> pl.DataFrame:
    """One row per frequent route direction: observed departure headways at timepoints vs the schedule.

    Each trip's first and last stops are left out (layovers; nobody boards at the end). A headway is left
    out when the collector missed any minute inside it, or when a trip that was not reliably tracked at that
    stop (no data, or observed without a confident estimate there) was scheduled within 5 minutes of it.
    Excess wait time compares observed and scheduled average waits over each unbroken run of headways.
    `observed_share` is the share of judged trips that were observed; rows below `headway_min_observed_share`
    are flagged `low_coverage`.
    """
    scope = trips.filter(pl.col("status") != "not_tracked").select(
        "trip_id", "route_id", "route_type", "direction_id", "status"
    )
    sched = (
        feed.stop_times.join(scope, on="trip_id", how="inner")
        .with_columns(
            is_first=pl.col("stop_sequence") == pl.col("stop_sequence").min().over("trip_id"),
            is_last=pl.col("stop_sequence") == pl.col("stop_sequence").max().over("trip_id"),
        )
        .filter(
            ((pl.col("timepoint") == 1) | (pl.col("timepoint").is_null() & pl.col("arrival_s").is_not_null()))
            & ~pl.col("is_first")
            & ~pl.col("is_last")
        )
        .with_columns(sched_s=pl.coalesce("departure_s", "arrival_s"))
        .filter(pl.col("sched_s").is_not_null())
        .join(
            classified.select("trip_id", "stop_sequence", "departure_utc", "departure_gap_s"),
            on=["trip_id", "stop_sequence"],
            how="left",
        )
        .with_columns(
            usable=pl.col("departure_utc").is_not_null()
            & (pl.col("departure_gap_s") <= th.max_interp_gap_s).fill_null(False)
        )
        .sort("route_id", "direction_id", "stop_id", "sched_s", "trip_id")
    )
    judged = scope.filter(pl.col("status").is_in(["observed", "unobserved", "canceled"]))
    share_of = {
        (r, d): o / n
        for r, d, o, n in judged.group_by("route_id", "direction_id")
        .agg((pl.col("status") == "observed").sum(), pl.len())
        .iter_rows()
    }
    origin_s = origin.timestamp()
    window = (th.frequent_window_start_s, th.frequent_window_end_s)
    rows = []
    for (route_id, direction_id), g in sched.group_by(["route_id", "direction_id"], maintain_order=True):
        coupled = g["route_type"][0] in th.coupled_route_types
        per_stop = g.partition_by("stop_id", as_dict=True)
        meds = [
            m
            for s in per_stop.values()
            if (m := _median_headway(s["sched_s"].to_numpy().astype(float), *window)) is not None
        ]
        if not meds or float(np.median(meds)) > th.frequent_max_headway_s:
            continue
        sched_med = float(np.median(meds))
        kept_h: list[float] = []
        refs: list[float] = []
        run_waits: list[tuple[float, float, float]] = []  # (observed wait, scheduled wait, weight)
        excluded = 0
        for s in per_stop.values():
            s_times = np.sort(s["sched_s"].to_numpy().astype(float))
            est = s.filter(pl.col("usable"))["departure_utc"].dt.epoch("ms").to_numpy() / 1000 - origin_s
            est = merge_coupled(est, th.coupled_window_s) if coupled else np.sort(est)
            amb = (
                s.filter((pl.col("status") == "no_data") | ((pl.col("status") == "observed") & ~pl.col("usable")))[
                    "sched_s"
                ]
                .to_numpy()
                .astype(float)
            )
            if est.size < 2:
                continue
            s_h = np.diff(s_times)
            s_mid = (s_times[:-1] + s_times[1:]) / 2
            runs: list[list[tuple[float, float]]] = [[]]  # unbroken runs of kept (start, end) headways
            for a, b in zip(est[:-1], est[1:], strict=True):
                ambiguous = bool(amb.size) and bool(((amb >= a - AMBIGUITY_PAD_S) & (amb <= b + AMBIGUITY_PAD_S)).any())
                t0, t1 = origin + timedelta(seconds=float(a)), origin + timedelta(seconds=float(b))
                if ambiguous or captured.share(t0, t1) < 1.0:
                    excluded += 1
                    if runs[-1]:
                        runs.append([])
                    continue
                near = s_h[(np.abs(s_mid - b) <= 1800) & (s_h > 0)]
                refs.append(float(np.median(near)) if near.size else sched_med)
                kept_h.append(b - a)
                runs[-1].append((a, b))
            for run in runs:
                if not run:
                    continue
                h = np.array([b - a for a, b in run])
                lo, hi = run[0][0], run[-1][1]
                inside = s_h[(s_times[:-1] >= lo) & (s_times[1:] <= hi) & (s_h > 0)]
                if inside.size:
                    run_waits.append((average_wait(h), average_wait(inside), float(h.sum())))
        h, r = np.array(kept_h), np.array(refs)
        ewt = None
        if run_waits:
            w = np.array(run_waits)
            ewt = float(np.average(w[:, 0] - w[:, 1], weights=w[:, 2]))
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
                "observed_share": share_of.get((route_id, direction_id)),
            }
        )
    out = pl.DataFrame(rows, schema=HEADWAY_SCHEMA)
    n = pl.col("headways")
    return out.with_columns(
        bunching_rate=pl.when(n > 0).then(pl.col("bunched") / n),
        gap_rate=pl.when(n > 0).then(pl.col("gaps") / n),
        # Below this, gaps mostly measure what the feed is missing rather than the service.
        low_coverage=pl.col("observed_share").fill_null(0) < th.headway_min_observed_share,
    ).sort("route_id", "direction_id")
