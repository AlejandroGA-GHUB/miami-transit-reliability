"""Inferred stop arrival times from position reports (docs/methodology.md §4).

For each observed trip: project its vehicle's reports onto the trip's shape, clean the track so it only
moves forward, then interpolate when the vehicle entered (arrival) and left (departure) each stop's radius.
The feed usually relabels a vehicle to its next trip shortly before it reaches the last stop, so a track
that ends within `continue_max_short_m` of the last stop, but short of arriving, continues with the same
vehicle's next reports (whatever their label) for up to `continue_into_next_s`, until one leaves the trip's
shape. Arrival at the last stop is coming within `last_stop_radius_m` of it, because vehicles often wait in
the terminal short of the stop itself.
Each estimate carries the time between its bracketing reports; downstream metrics leave out estimates whose
gap exceeds `max_interp_gap_s`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import polars as pl

from .config import Thresholds
from .geometry import ShapeLine, stop_distances
from .gtfs_time import format_gtfs_date
from .schedule import GtfsFeed

DROP_REASONS = ("off_shape", "backward", "jump", "same_time", "other_run")

ARRIVAL_SCHEMA = {
    "trip_id": pl.String,
    "vehicle_id": pl.String,
    "stop_sequence": pl.Int32,
    "stop_id": pl.String,
    "timepoint": pl.Boolean,
    "is_first": pl.Boolean,
    "is_last": pl.Boolean,
    "stop_dist_m": pl.Float64,
    "scheduled_arrival_s": pl.Int32,  # seconds from the service-day origin
    "scheduled_departure_s": pl.Int32,
    "arrival_utc": pl.Datetime("us", "UTC"),
    "arrival_gap_s": pl.Float64,  # time between the reports bracketing the estimate
    "departure_utc": pl.Datetime("us", "UTC"),
    "departure_gap_s": pl.Float64,
}


@dataclass
class Track:
    """A cleaned track: report times (epoch s, increasing) and meters along the shape (non-decreasing)."""

    t: np.ndarray
    a: np.ndarray
    drops: Counter = field(default_factory=Counter)


@dataclass
class TripTrack:
    trip_id: str
    vehicle_id: str
    track: Track
    stop_dist: np.ndarray  # meters along the shape, per stop in sequence order
    stop_seq: np.ndarray
    stopped_at: list[tuple[int, int]]  # (report time, stop index) for STOPPED_AT reports kept in the track


def choose_along(
    line: ShapeLine,
    lat: np.ndarray,
    lon: np.ndarray,
    hint_lo: np.ndarray,
    hint_hi: np.ndarray,
    off_shape_m: float,
) -> np.ndarray:
    """Distance along the shape for each report; NaN when it is farther than `off_shape_m` from the shape.

    Where the shape passes near a point more than once (loops, out-and-back), the vehicle's reported stop
    picks the pass: the candidate closest to [hint_lo, hint_hi], the stretch between its previous and next
    stop. Without a hint, the pass nearest the previous report wins, then the nearest to the shape.
    """
    along, off = line.project(lat, lon)
    out = np.full(len(lat), np.nan)
    prev = np.nan
    for i in range(len(lat)):
        near = np.flatnonzero(off[i] <= off_shape_m)
        if not near.size:
            continue
        # A pass is a run of consecutive nearby segments; its candidate is the segment closest to the report.
        # (A segment's clamped endpoint is "near" too, but never closer than the segment the report is on.)
        runs = np.split(near, np.flatnonzero(np.diff(near) > 1) + 1)
        best_seg = np.array([r[np.argmin(off[i][r])] for r in runs])
        cand, cand_off = along[i][best_seg], off[i][best_seg]
        if not np.isnan(hint_lo[i]):
            score = np.maximum.reduce([hint_lo[i] - cand, np.zeros_like(cand), cand - hint_hi[i]])
        elif not np.isnan(prev):
            score = np.abs(cand - prev)
        else:
            score = np.zeros_like(cand)
        best = np.lexsort((cand_off, score))[0]
        prev = out[i] = cand[best]
    return out


def clean_track(t: np.ndarray, a: np.ndarray, back_jitter_m: float, max_speed_mps: float, max_gap_s: float) -> Track:
    """Keeps reports in time order that move forward at a plausible speed; small backward jitter is flattened.

    Starting from the first report is right unless that report isn't part of the run. A bus is often labeled with
    its trip while still driving to the first stop, and where that drive touches the route partway along, every
    report of the real run would then look "backward". So when reports were dropped as backward, the run with the
    most forward progress is kept instead, if it makes more than the first one does.
    """
    first = _track_from_first_report(t, a, back_jitter_m, max_speed_mps)
    if not first.drops["backward"]:
        return first
    longest = _longest_run(t, a, back_jitter_m, max_speed_mps, max_gap_s)
    if _progress_m(longest, max_gap_s) <= _progress_m(first, max_gap_s) + back_jitter_m:
        return first
    return longest


def _progress_m(track: Track, max_gap_s: float) -> float:
    """Meters covered between reports close enough in time to estimate stop times from."""
    return float(np.diff(track.a)[np.diff(track.t) <= max_gap_s].sum())


def _track_from_first_report(t: np.ndarray, a: np.ndarray, back_jitter_m: float, max_speed_mps: float) -> Track:
    drops: Counter = Counter()
    kt: list[float] = []
    ka: list[float] = []
    for ti, ai in zip(t.tolist(), a.tolist(), strict=True):
        if np.isnan(ai):
            drops["off_shape"] += 1
            continue
        if kt:
            if ti <= kt[-1]:
                drops["same_time"] += 1
                continue
            if ai < ka[-1] - back_jitter_m:
                drops["backward"] += 1
                continue
            if (ai - ka[-1]) / (ti - kt[-1]) > max_speed_mps:
                drops["jump"] += 1
                continue
            ai = max(ai, ka[-1])
        kt.append(ti)
        ka.append(ai)
    return Track(np.array(kt, dtype=float), np.array(ka, dtype=float), drops)


def _longest_run(t: np.ndarray, a: np.ndarray, back_jitter_m: float, max_speed_mps: float, max_gap_s: float) -> Track:
    """The sequence of reports with the most forward progress, under the same rules as `_track_from_first_report`
    but starting anywhere and skipping any report. Progress across gaps over `max_gap_s` doesn't count: no stop time
    can be estimated there. Each report adds a meter, so of two equal runs the one with more reports wins."""
    on = ~np.isnan(a)
    drops: Counter = Counter(off_shape=int((~on).sum()))
    tt, aa = t[on].astype(float), a[on].astype(float)
    n = len(tt)
    reach = aa.copy()  # how far along the best run ending at each report has got (jitter flattened)
    score = np.zeros(n)
    prev = np.full(n, -1)
    for j in range(1, n):
        dt, step = tt[j] - tt[:j], aa[j] - reach[:j]
        ok = (dt > 0) & (step >= -back_jitter_m) & (step <= max_speed_mps * dt)
        if not ok.any():
            continue
        gain = np.where(dt <= max_gap_s, np.maximum(step, 0.0), 0.0) + 1.0
        total = np.where(ok, score[:j] + gain, -1.0)
        i = int(np.argmax(total))
        score[j], prev[j], reach[j] = total[i], i, max(aa[j], reach[i])
    keep: list[int] = []
    j = int(np.argmax(score)) if n else -1
    while j >= 0:
        keep.append(j)
        j = int(prev[j])
    keep.reverse()
    drops["other_run"] = n - len(keep)
    return Track(tt[keep], reach[keep], drops)


def crossing_times(track: Track, targets: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """When the track first reached each target distance, by linear interpolation between the bracketing
    reports, and the time between those reports. NaN where the track doesn't bracket the target."""
    t, a = track.t, track.a
    est = np.full(len(targets), np.nan)
    gap = np.full(len(targets), np.nan)
    if len(t) < 2:
        return est, gap
    k = np.searchsorted(a, targets, side="left")  # first report at or past the target
    ok = (k > 0) & (k < len(a))
    k0, k1 = k[ok] - 1, k[ok]
    frac = (targets[ok] - a[k0]) / (a[k1] - a[k0])  # a[k0] < target <= a[k1], so the denominator is > 0
    est[ok] = t[k0] + frac * (t[k1] - t[k0])
    gap[ok] = t[k1] - t[k0]
    return est, gap


def _utc_us(seconds: np.ndarray) -> pl.Series:
    us = pl.Series(np.round(seconds * 1e6)).fill_nan(None).cast(pl.Int64)
    return pl.from_epoch(us, time_unit="us").dt.replace_time_zone("UTC")


class ShapeCache:
    def __init__(self, feed: GtfsFeed) -> None:
        self._parts = {k[0]: v for k, v in feed.shapes.partition_by("shape_id", as_dict=True).items()}
        self._lines: dict[str, ShapeLine | None] = {}

    def get(self, shape_id: str | None) -> ShapeLine | None:
        if shape_id is None:
            return None
        if shape_id not in self._lines:
            part = self._parts.get(shape_id)
            line = None
            if part is not None and part.height >= 2:
                dist = part["dist"].to_numpy() if part["dist"].null_count() == 0 else None
                line = ShapeLine.from_points(part["lat"].to_numpy(), part["lon"].to_numpy(), dist)
            self._lines[shape_id] = line
        return self._lines[shape_id]


def _reports(vp: pl.DataFrame, service_date: date, trip_ids: list[str]) -> pl.DataFrame:
    d = format_gtfs_date(service_date)
    return (
        vp.filter(
            pl.col("trip_id").is_in(trip_ids)
            & (pl.col("start_date") == d)
            & pl.col("lat").is_not_null()
            & pl.col("ts").is_not_null()
        )
        .unique(subset=["trip_id", "vehicle_id", "ts"], keep="first", maintain_order=True)
        .select("trip_id", "vehicle_id", "ts", "lat", "lon", "current_stop_sequence", "current_status")
        .sort("trip_id", "ts", "vehicle_id")
    )


def arrival_targets(dist: np.ndarray, th: Thresholds) -> np.ndarray:
    """Where along the shape a vehicle counts as arrived at each stop: `stop_radius_m` before it, and
    `last_stop_radius_m` before the last one (never before leaving the stop ahead of it)."""
    out = dist - th.stop_radius_m
    out[-1] = min(out[-1], max(dist[-1] - th.last_stop_radius_m, dist[-2] + th.stop_radius_m))
    return out


def _by_vehicle(vp: pl.DataFrame) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Every report of each vehicle, any trip label, in time order: (epoch s, lat, lon)."""
    v = (
        vp.filter(pl.col("vehicle_id").is_not_null() & pl.col("lat").is_not_null() & pl.col("ts").is_not_null())
        .unique(subset=["vehicle_id", "ts"], keep="first", maintain_order=True)
        .select("vehicle_id", "ts", "lat", "lon")
        .sort("vehicle_id", "ts")
    )
    return {
        k[0]: (g["ts"].to_numpy().astype(float), g["lat"].to_numpy(), g["lon"].to_numpy())
        for k, g in v.partition_by("vehicle_id", as_dict=True).items()
    }


def continuation(
    line: ShapeLine,
    after_s: float,
    from_along: float,
    end_along: float,
    reports: tuple[np.ndarray, np.ndarray, np.ndarray],
    th: Thresholds,
) -> tuple[np.ndarray, np.ndarray]:
    """The vehicle's reports in the `continue_into_next_s` after `after_s`, projected onto this trip's shape
    (the pass between `from_along` and `end_along`), up to the first one off the shape: (times, along)."""
    t, lat, lon = reports
    sel = (t > after_s) & (t <= after_s + th.continue_into_next_s)
    if not sel.any():
        return np.array([]), np.array([])
    n = int(sel.sum())
    along = choose_along(line, lat[sel], lon[sel], np.full(n, from_along), np.full(n, end_along), th.off_shape_m)
    off = np.flatnonzero(np.isnan(along))
    stop = int(off[0]) if off.size else n
    return t[sel][:stop], along[:stop]


def infer_arrivals(
    feed: GtfsFeed,
    trips: pl.DataFrame,
    vp: pl.DataFrame,
    service_date: date,
    th: Thresholds,
) -> tuple[pl.DataFrame, list[TripTrack], Counter]:
    """Arrival estimates for every stop of every observed trip, plus the tracks (for accuracy checks)."""
    observed = (
        trips.filter(pl.col("status") == "observed")
        .select("trip_id")
        .join(feed.trips.select("trip_id", "shape_id"), on="trip_id", how="left")
    )
    trip_ids = observed["trip_id"].to_list()
    stats: Counter = Counter()
    if not trip_ids:
        return pl.DataFrame(schema=ARRIVAL_SCHEMA), [], stats

    shape_of = dict(observed.iter_rows())
    shapes = ShapeCache(feed)
    stop_times = (
        feed.stop_times.filter(pl.col("trip_id").is_in(trip_ids))
        .join(feed.stops, on="stop_id", how="left")
        .partition_by("trip_id", as_dict=True)
    )
    reports = {k[0]: v for k, v in _reports(vp, service_date, trip_ids).partition_by("trip_id", as_dict=True).items()}
    by_vehicle = _by_vehicle(vp) if th.continue_into_next_s > 0 else {}

    rows: list[pl.DataFrame] = []
    tracks: list[TripTrack] = []
    for trip_id in trip_ids:
        st = stop_times.get((trip_id,))
        rep = reports.get(trip_id)
        line = shapes.get(shape_of[trip_id])
        if st is None or rep is None or line is None or st.height < 2:
            stats["trips_without_shape_or_stops"] += 1
            continue
        st = st.sort("stop_sequence")
        if st["lat"].null_count() and st["shape_dist"].null_count() > 1:
            stats["trips_without_stop_locations"] += 1
            continue
        dist = stop_distances(line, st["lat"].to_numpy(), st["lon"].to_numpy(), st["shape_dist"].to_numpy())

        # One vehicle per trip: the one with the most reports (trips occasionally show two).
        vehicle = rep.group_by("vehicle_id").len().sort(["len", "vehicle_id"], descending=[True, False])[0, 0]
        if rep["vehicle_id"].n_unique() > 1:
            stats["trips_with_multiple_vehicles"] += 1
        rep = rep.filter(pl.col("vehicle_id") == vehicle)

        seqs = st["stop_sequence"].to_numpy()
        idx_of = {int(s): i for i, s in enumerate(seqs)}
        idx = np.array([idx_of.get(int(s), -1) if s is not None else -1 for s in rep["current_stop_sequence"]])
        status = rep["current_status"].to_list()
        lo, hi = np.full(len(idx), np.nan), np.full(len(idx), np.nan)
        for i, j in enumerate(idx):
            if j >= 0:
                hi[i] = dist[j]
                lo[i] = dist[j] if status[i] == "STOPPED_AT" else dist[max(j - 1, 0)]
        along = choose_along(line, rep["lat"].to_numpy(), rep["lon"].to_numpy(), lo, hi, th.off_shape_m)
        ts = rep["ts"].to_numpy().astype(float)
        track = clean_track(ts, along, th.back_jitter_m, th.max_speed_mps, th.max_interp_gap_s)
        continued = False
        targets = arrival_targets(dist, th)
        if len(track.a) and dist[-1] - th.continue_max_short_m <= track.a[-1] < targets[-1] and vehicle in by_vehicle:
            ct, ca = continuation(line, float(ts.max()), float(track.a[-1]), float(dist[-1]), by_vehicle[vehicle], th)
            if ct.size:
                track = clean_track(
                    np.concatenate([ts, ct]),
                    np.concatenate([along, ca]),
                    th.back_jitter_m,
                    th.max_speed_mps,
                    th.max_interp_gap_s,
                )
                continued = True
                stats["trips_continued"] += 1
        stats.update({f"reports_dropped_{k}": v for k, v in track.drops.items()})
        stats["reports_kept"] += len(track.t)
        kept = set(track.t.tolist())
        stopped = [
            (int(ts[i]), int(idx[i]))
            for i in range(len(ts))
            if status[i] == "STOPPED_AT" and idx[i] >= 0 and ts[i] in kept
        ]
        tracks.append(TripTrack(trip_id, vehicle, track, dist, seqs, stopped))

        arr, arr_gap = crossing_times(track, targets)  # entering the stop radius
        dep, dep_gap = crossing_times(track, dist + th.stop_radius_m)  # leaving it
        if continued and not np.isnan(arr[-1]):
            stats["last_stops_reached_by_continuation"] += 1
        tp = st["timepoint"]
        n = len(seqs)
        rows.append(
            pl.DataFrame(
                {
                    "trip_id": trip_id,
                    "vehicle_id": vehicle,
                    "stop_sequence": seqs,
                    "stop_id": st["stop_id"],
                    "timepoint": (tp == 1) | (tp.is_null() & st["arrival_s"].is_not_null()),
                    "is_first": np.arange(n) == 0,
                    "is_last": np.arange(n) == n - 1,
                    "stop_dist_m": dist,
                    "scheduled_arrival_s": st["arrival_s"].fill_null(st["departure_s"]),
                    "scheduled_departure_s": st["departure_s"].fill_null(st["arrival_s"]),
                    "arrival_utc": _utc_us(arr),
                    "arrival_gap_s": pl.Series(arr_gap).fill_nan(None),
                    "departure_utc": _utc_us(dep),
                    "departure_gap_s": pl.Series(dep_gap).fill_nan(None),
                }
            )
        )
    stats["trips_tracked"] = len(tracks)
    if not rows:
        return pl.DataFrame(schema=ARRIVAL_SCHEMA), tracks, stats
    out = pl.concat(rows).select(list(ARRIVAL_SCHEMA)).cast(ARRIVAL_SCHEMA)  # type: ignore[arg-type]
    return out.sort("trip_id", "stop_sequence"), tracks, stats
