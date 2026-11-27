from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
from hypothesis import given
from hypothesis import strategies as st

from transit_pipeline.config import Thresholds
from transit_pipeline.performance import average_wait, classify_arrivals, merge_coupled


@given(st.floats(1, 7200), st.integers(1, 50))
def test_even_headways_mean_a_wait_of_half_the_headway(h, n) -> None:
    assert abs(average_wait(np.full(n, h)) - h / 2) < 1e-6 * h


@given(st.lists(st.floats(1, 7200), min_size=1, max_size=50))
def test_uneven_headways_never_wait_less_than_even_ones(hs) -> None:
    h = np.array(hs)
    even = h.sum() / len(h) / 2
    assert average_wait(h) >= even - 1e-6 * even  # bunching can only make the average wait longer


def test_known_wait() -> None:
    assert abs(average_wait(np.array([120, 600, 1260, 540])) - 2_253_600 / 5_040) < 1e-9


def test_coupled_cars_count_once_but_real_trains_do_not_merge() -> None:
    np.testing.assert_array_equal(merge_coupled(np.array([381, 0, 13, 360, 720]), 30), [0, 360, 720])
    assert merge_coupled(np.array([]), 30).size == 0


def test_early_counts_as_on_time_only_at_the_last_stop() -> None:
    """Two minutes early: early when leaving a middle timepoint, on time when arriving at the end."""
    origin = datetime(2026, 11, 25, 5, tzinfo=UTC)  # service-day origin (local noon minus 12 h)
    sched = 10 * 3600
    at = origin + timedelta(seconds=sched - 120)
    arrivals = pl.DataFrame(
        {
            "trip_id": ["T", "T"],
            "timepoint": [True, True],
            "is_first": [False, False],
            "is_last": [False, True],
            "scheduled_arrival_s": [sched, sched],
            "scheduled_departure_s": [sched, sched],
            "arrival_utc": [at, at],
            "arrival_gap_s": [60.0, 60.0],
            "departure_utc": [at, at],
            "departure_gap_s": [60.0, 60.0],
        }
    )
    trips = pl.DataFrame(
        {"trip_id": ["T"], "route_id": ["R"], "route_short_name": ["1"], "route_type": ["3"], "direction_id": ["0"]}
    )
    got = classify_arrivals(arrivals, trips, origin, Thresholds())["otp_class"].to_list()
    assert got == ["early", "on_time"]
    strict = classify_arrivals(arrivals, trips, origin, Thresholds(on_time_early_ok_at_last_stop=False))
    assert strict["otp_class"].to_list() == ["early", "early"]
