import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from transit_pipeline.performance import average_wait, merge_coupled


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
