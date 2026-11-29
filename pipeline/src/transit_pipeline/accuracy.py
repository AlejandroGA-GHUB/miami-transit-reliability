"""Data-derived accuracy checks for inferred arrivals (docs/methodology.md §7).

These use the same vehicle GPS the estimates come from, so they are NOT independent ground truth. They
measure the interpolation error, not GPS error or a mislabeled trip, and every published figure says so.

1. Leave-one-out: hide each interior report of a track, interpolate its time from its neighbours at its
   distance along the shape, and compare with the real report time. The neighbours are ~2 minutes apart,
   twice the normal spacing, so this overstates the error of estimates made from all reports. Brackets
   longer than twice `max_interp_gap_s` (vehicles that went silent) are left out.
2. Stop events: for each stop visit the feed marks STOPPED_AT, hide the first such report, estimate the
   arrival at that stop from the rest of the track, and compare. Only fresh arrivals count: the report
   before it must be short of the stop radius. Otherwise the report says how long the vehicle had been
   sitting there (repeat reports during a dwell, or a vehicle that parked by the stop and only later
   said STOPPED_AT), which is dwell time, not estimation error: on Nov 18 that put a 2-hour "error" in
   the tail. A report also counts only when the stop it names is the trip's stop nearest the vehicle's own
   GPS position at that moment: some vehicles' stop labels run ahead of the vehicle (route 602 on
   Nov 24 reported STOPPED_AT its last stop while 18 km short of it), and such a report isn't an
   arrival at that stop. The report comes at or after the true arrival, so a small negative median is
   expected.
"""

from __future__ import annotations

import numpy as np

from .arrivals import Track, TripTrack, crossing_times
from .config import Thresholds

SOURCE_NOTE = "Measured against the vehicles' own GPS reports, not independent field observations."
MIN_MOVE_M = 50.0  # leave-one-out skips points where the vehicle barely moved (dwells): no time is defined


def leave_one_out(tracks: list[TripTrack], max_bracket_s: float) -> tuple[np.ndarray, np.ndarray]:
    """Only where the two neighbours are at most `max_bracket_s` apart: twice the gap estimates are trusted
    with, so the check covers the normal reporting regime rather than vehicles that went silent."""
    errors, brackets = [], []
    for tt in tracks:
        t, a = tt.track.t, tt.track.a
        if len(t) < 3:
            continue
        a0, a1, ak = a[:-2], a[2:], a[1:-1]
        t0, t1, tk = t[:-2], t[2:], t[1:-1]
        ok = (a1 - a0 >= MIN_MOVE_M) & (ak > a0) & (ak < a1) & (t1 - t0 <= max_bracket_s)
        pred = t0[ok] + (ak[ok] - a0[ok]) / (a1[ok] - a0[ok]) * (t1[ok] - t0[ok])
        errors.append(pred - tk[ok])
        brackets.append(t1[ok] - t0[ok])
    if not errors:
        return np.array([]), np.array([])
    return np.concatenate(errors), np.concatenate(brackets)


def stop_event_errors(tracks: list[TripTrack], th: Thresholds) -> tuple[np.ndarray, np.ndarray]:
    errors, brackets = [], []
    for tt in tracks:
        if not tt.stopped_at:
            continue
        targets = tt.stop_dist - th.stop_radius_m  # arrival: entering the stop radius
        t, a = tt.track.t, tt.track.a
        first: dict[int, int] = {}  # stop index -> earliest STOPPED_AT report time
        for ts, idx in tt.stopped_at:
            if idx > 0:  # vehicles lay over at the first stop; there is no arrival to estimate
                first[idx] = min(first.get(idx, ts), ts)
        for idx, ts in sorted(first.items()):
            k = int(np.searchsorted(t, ts))
            if k == 0 or a[k - 1] >= targets[idx]:  # not a fresh arrival: already at the stop before
                continue
            if k >= len(t) or t[k] != ts or int(np.argmin(np.abs(tt.stop_dist - a[k]))) != idx:
                continue  # the label disagrees with the vehicle's GPS about which stop it is at
            keep = t != ts
            est, gap = crossing_times(Track(t[keep], a[keep]), targets[idx : idx + 1])
            if not np.isnan(est[0]) and gap[0] <= th.max_interp_gap_s:
                errors.append(est[0] - ts)
                brackets.append(gap[0])
    return np.array(errors), np.array(brackets)


def _summary(errors: np.ndarray, brackets: np.ndarray) -> dict:
    if errors.size == 0:
        return {"n": 0}
    abs_e = np.abs(errors)
    return {
        "n": int(errors.size),
        "median_abs_s": round(float(np.median(abs_e)), 1),
        "p90_abs_s": round(float(np.quantile(abs_e, 0.9, method="nearest")), 1),
        "max_abs_s": round(float(abs_e.max()), 1),
        "median_signed_s": round(float(np.median(errors)), 1),
        "median_bracket_s": round(float(np.median(brackets)), 1),
    }


def accuracy_summary(tracks: list[TripTrack], th: Thresholds) -> dict:
    return {
        "source": SOURCE_NOTE,
        "leave_one_out": _summary(*leave_one_out(tracks, 2 * th.max_interp_gap_s)),
        "stopped_at_events": _summary(*stop_event_errors(tracks, th)),
    }
