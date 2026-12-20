"""Loads metric thresholds from pipeline/config.yaml."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from .gtfs_time import parse_gtfs_time

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config.yaml"


@dataclass(frozen=True)
class Thresholds:
    min_reports: int = 3
    min_stop_sequence_advance: int = 1
    min_straight_line_m: float = 200.0
    min_trip_collector_coverage: float = 0.5
    min_day_coverage: float = 0.9
    not_in_realtime_feed: frozenset[str] = field(default_factory=frozenset)
    review_zero_observation_min_judged: int = 5
    # A not-tracked route joins once this share of its trips is observed on this many consecutive service days.
    auto_track_min_observed_share: float = 0.8
    auto_track_days: int = 3
    # Arrival inference (docs/methodology.md §4)
    off_shape_m: float = 100.0
    back_jitter_m: float = 50.0
    max_speed_mps: float = 40.0
    stop_radius_m: float = 25.0
    max_interp_gap_s: float = 180.0
    continue_into_next_s: float = 900.0
    continue_max_short_m: float = 500.0
    last_stop_radius_m: float = 150.0
    # On-time window at timepoints (docs/methodology.md)
    on_time_early_s: int = 60
    on_time_late_s: int = 300
    on_time_early_ok_at_last_stop: bool = True
    on_time_route_types: frozenset[str] = frozenset({"3"})
    on_time_min_timepoints_for_rate: int = 20
    # Headways (docs/methodology.md)
    frequent_max_headway_s: int = 900
    frequent_window_start_s: int = 7 * 3600
    frequent_window_end_s: int = 19 * 3600
    bunch_ratio: float = 0.25
    gap_ratio: float = 2.0
    coupled_route_types: frozenset[str] = frozenset({"0", "1", "2"})
    coupled_window_s: float = 30.0
    headway_min_observed_share: float = 0.8


def load_thresholds(path: Path | None = None) -> Thresholds:
    path = path or DEFAULT_PATH
    if not path.exists():
        return Thresholds()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    obs, cov, scope = raw.get("observed_trip", {}), raw.get("coverage", {}), raw.get("scope", {})
    arr, otp, hw = raw.get("arrivals", {}), raw.get("on_time", {}), raw.get("headways", {})
    d = Thresholds()
    return Thresholds(
        min_reports=int(obs.get("min_reports", 3)),
        min_stop_sequence_advance=int(obs.get("min_stop_sequence_advance", 1)),
        min_straight_line_m=float(obs.get("min_straight_line_m", 200)),
        min_trip_collector_coverage=float(cov.get("min_trip_collector_coverage", 0.5)),
        min_day_coverage=float(cov.get("min_day_coverage", 0.9)),
        not_in_realtime_feed=frozenset(str(r) for r in scope.get("not_in_realtime_feed", []) or []),
        review_zero_observation_min_judged=int(scope.get("review_zero_observation_min_judged", 5)),
        auto_track_min_observed_share=float(
            scope.get("auto_track_min_observed_share", d.auto_track_min_observed_share)
        ),
        auto_track_days=int(scope.get("auto_track_days", d.auto_track_days)),
        off_shape_m=float(arr.get("off_shape_m", d.off_shape_m)),
        back_jitter_m=float(arr.get("back_jitter_m", d.back_jitter_m)),
        max_speed_mps=float(arr.get("max_speed_mps", d.max_speed_mps)),
        stop_radius_m=float(arr.get("stop_radius_m", d.stop_radius_m)),
        max_interp_gap_s=float(arr.get("max_interp_gap_s", d.max_interp_gap_s)),
        continue_into_next_s=float(arr.get("continue_into_next_s", d.continue_into_next_s)),
        continue_max_short_m=float(arr.get("continue_max_short_m", d.continue_max_short_m)),
        last_stop_radius_m=float(arr.get("last_stop_radius_m", d.last_stop_radius_m)),
        on_time_early_s=int(otp.get("early_s", d.on_time_early_s)),
        on_time_late_s=int(otp.get("late_s", d.on_time_late_s)),
        on_time_early_ok_at_last_stop=bool(otp.get("early_ok_at_last_stop", d.on_time_early_ok_at_last_stop)),
        on_time_route_types=frozenset(str(x) for x in otp.get("route_types", sorted(d.on_time_route_types))),
        on_time_min_timepoints_for_rate=int(otp.get("min_timepoints_for_rate", d.on_time_min_timepoints_for_rate)),
        frequent_max_headway_s=int(hw.get("frequent_max_headway_s", d.frequent_max_headway_s)),
        frequent_window_start_s=int(hw.get("frequent_window_start_s", d.frequent_window_start_s)),
        frequent_window_end_s=int(hw.get("frequent_window_end_s", d.frequent_window_end_s)),
        bunch_ratio=float(hw.get("bunch_ratio", d.bunch_ratio)),
        gap_ratio=float(hw.get("gap_ratio", d.gap_ratio)),
        coupled_route_types=frozenset(str(x) for x in hw.get("coupled_route_types", sorted(d.coupled_route_types))),
        coupled_window_s=float(hw.get("coupled_window_s", d.coupled_window_s)),
        headway_min_observed_share=float(hw.get("min_observed_share", d.headway_min_observed_share)),
    )


def load_retention_days(path: Path | None = None) -> int:
    """retention.raw_archive_days from config.yaml (90 from 2026-11-18; 60 from 2026-11-25, with 20 s positions)."""
    path = path or DEFAULT_PATH
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    return int((raw or {}).get("retention", {}).get("raw_archive_days", 60))


@dataclass(frozen=True)
class DidNotRun:
    """A reviewed day, or the part of one before a set time, when a route the schedule lists did not run."""

    route: str  # route_short_name
    service_date: date
    reason: str
    source: str  # a public page that says the service doesn't run that day
    before: str | None = None  # "HH:MM" local: only trips scheduled to start before it; None = the whole day

    @property
    def before_s(self) -> int | None:
        """`before` as a GTFS time (seconds), to compare with scheduled departures."""
        return None if self.before is None else parse_gtfs_time(f"{self.before}:00")


def load_did_not_run(path: Path | None = None) -> tuple[DidNotRun, ...]:
    """The `did_not_run` list from config.yaml. Every entry needs a reason and a source."""
    path = path or DEFAULT_PATH
    raw = (yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}) or {}
    entries = []
    for e in raw.get("did_not_run") or []:
        d = e["date"]
        entry = DidNotRun(
            route=str(e["route"]),
            service_date=d if isinstance(d, date) else date.fromisoformat(str(d)),
            reason=str(e.get("reason") or ""),
            source=str(e.get("source") or ""),
            before=e.get("before"),
        )
        if not entry.reason or not entry.source:
            raise ValueError(f"did_not_run entry for {entry.route} on {entry.service_date} needs a reason and a source")
        # Unquoted, YAML 1.1 reads 14:00 as the number 840.
        if entry.before is not None and not re.fullmatch(r"\d\d:[0-5]\d", str(entry.before)):
            raise ValueError(f'did_not_run entry for {entry.route} on {entry.service_date}: before must be "HH:MM"')
        entries.append(entry)
    return tuple(entries)


def load_direction_names(path: Path | None = None) -> dict[str, dict[str, str]]:
    """Reviewed direction names from config.yaml: route_short_name -> {direction_id: name}."""
    path = path or DEFAULT_PATH
    raw = (yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}) or {}
    return {
        str(r): {str(d): str(n) for d, n in names.items()} for r, names in (raw.get("direction_names") or {}).items()
    }


@dataclass(frozen=True)
class DailySettings:
    """The `daily` section: which service dates the nightly job processes, and its checks (docs/methodology.md §8)."""

    first_service_date: date = date(2026, 11, 18)
    max_dates_per_run: int = 7
    jump_points: float = 0.15
    jump_min_judged: int = 20


def load_daily_settings(path: Path | None = None) -> DailySettings:
    path = path or DEFAULT_PATH
    raw = (yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}) or {}
    daily, d = raw.get("daily", {}) or {}, DailySettings()
    first = daily.get("first_service_date", d.first_service_date)
    return DailySettings(
        first_service_date=first if isinstance(first, date) else date.fromisoformat(str(first)),
        max_dates_per_run=int(daily.get("max_dates_per_run", d.max_dates_per_run)),
        jump_points=float(daily.get("unobserved_rate_jump_points", d.jump_points)),
        jump_min_judged=int(daily.get("jump_min_judged_trips", d.jump_min_judged)),
    )
