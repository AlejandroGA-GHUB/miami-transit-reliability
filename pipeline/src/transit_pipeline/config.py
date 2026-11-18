"""Loads metric thresholds from pipeline/config.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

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


def load_thresholds(path: Path | None = None) -> Thresholds:
    path = path or DEFAULT_PATH
    if not path.exists():
        return Thresholds()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    obs, cov, scope = raw.get("observed_trip", {}), raw.get("coverage", {}), raw.get("scope", {})
    return Thresholds(
        min_reports=int(obs.get("min_reports", 3)),
        min_stop_sequence_advance=int(obs.get("min_stop_sequence_advance", 1)),
        min_straight_line_m=float(obs.get("min_straight_line_m", 200)),
        min_trip_collector_coverage=float(cov.get("min_trip_collector_coverage", 0.5)),
        min_day_coverage=float(cov.get("min_day_coverage", 0.9)),
        not_in_realtime_feed=frozenset(str(r) for r in scope.get("not_in_realtime_feed", []) or []),
        review_zero_observation_min_judged=int(scope.get("review_zero_observation_min_judged", 5)),
    )
