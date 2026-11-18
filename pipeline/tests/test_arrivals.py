import math

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from transit_pipeline.arrivals import Track, choose_along, clean_track, crossing_times, stop_targets
from transit_pipeline.geometry import ShapeLine, stop_distances

LAT = 25.70
M_PER_DEG_LON = math.pi / 180 * 6_371_000 * math.cos(math.radians(LAT))


def lon_at(m: float) -> float:
    """Longitude `m` meters east of -80.30 along latitude 25.70."""
    return -80.30 + m / M_PER_DEG_LON


def east_line(length_m: float = 2000, agency_km: bool = False) -> ShapeLine:
    xs = np.linspace(0, length_m, 5)
    return ShapeLine.from_points(np.full(5, LAT), np.array([lon_at(x) for x in xs]), xs / 1000 if agency_km else None)


def out_and_back() -> ShapeLine:
    """1 km east, then back west 30 m further north: both legs pass every point."""
    north = LAT + 30 / 111_195
    lat = np.array([LAT, LAT, north, north])
    lon = np.array([lon_at(0), lon_at(1000), lon_at(1000), lon_at(0)])
    return ShapeLine.from_points(lat, lon)


def test_length_and_projection_of_a_point_off_the_line() -> None:
    line = east_line()
    assert abs(line.length_m - 2000) < 0.5
    along, off = line.project(np.array([LAT + 40 / 111_195]), np.array([lon_at(700)]))
    j = int(np.argmin(off[0]))
    assert abs(along[0, j] - 700) < 0.5 and abs(off[0, j] - 40) < 0.5


def test_stop_distances_use_the_feeds_shape_dist_when_complete() -> None:
    line = east_line(agency_km=True)
    d = stop_distances(
        line, np.full(3, LAT), np.array([lon_at(0), lon_at(900), lon_at(2000)]), np.array([np.nan, 0.9, 2.0])
    )
    np.testing.assert_allclose(d, [0, 900, 2000], atol=0.5)  # a blank first stop is the start of the shape


def test_stop_distances_project_in_order_on_an_out_and_back_shape() -> None:
    line = out_and_back()
    north = LAT + 30 / 111_195
    # Outbound stop at 200 m, then the inbound stop at the same longitude: must land on the return leg.
    lat, lon = np.array([LAT, north]), np.array([lon_at(200), lon_at(200)])
    d = stop_distances(line, lat, lon, np.array([np.nan, np.nan]))
    assert abs(d[0] - 200) < 1 and abs(d[1] - (1000 + 30 + 800)) < 1


def test_reported_stop_picks_the_right_pass_of_an_out_and_back_shape() -> None:
    line = out_and_back()
    lat, lon = np.array([LAT + 15 / 111_195]), np.array([lon_at(500)])  # between the legs
    out_hint = choose_along(line, lat, lon, np.array([400.0]), np.array([600.0]), 100)
    back_hint = choose_along(line, lat, lon, np.array([1400.0]), np.array([1600.0]), 100)
    assert abs(out_hint[0] - 500) < 1 and abs(back_hint[0] - 1530) < 1


def test_a_hint_cannot_pull_a_report_onto_a_neighbouring_segments_endpoint() -> None:
    # Vertices every 500 m; a report on the line at 530 m, hinted toward a stop at 500 m.
    line = east_line()
    a = choose_along(line, np.array([LAT]), np.array([lon_at(530)]), np.array([0.0]), np.array([500.0]), 100)
    assert abs(a[0] - 530) < 0.5


def test_reports_far_from_the_shape_are_off_shape() -> None:
    line = east_line()
    a = choose_along(
        line, np.array([LAT + 500 / 111_195]), np.array([lon_at(100)]), np.array([np.nan]), np.array([np.nan]), 100
    )
    assert np.isnan(a[0])


def test_clean_track_flattens_jitter_and_drops_backward_jumps_and_repeats() -> None:
    t = np.array([0, 60, 120, 120, 180, 240, 300], dtype=float)
    a = np.array([0, 300, 280, 290, 100, 50_000, 900], dtype=float)
    tr = clean_track(t, a, back_jitter_m=50, max_speed_mps=40)
    np.testing.assert_array_equal(tr.t, [0, 60, 120, 300])
    np.testing.assert_array_equal(tr.a, [0, 300, 300, 900])  # 280 flattened to 300
    assert tr.drops == {"same_time": 1, "backward": 1, "jump": 1}


def test_crossing_times_are_exact_for_constant_speed() -> None:
    tr = Track(np.array([0, 60, 120], dtype=float), np.array([0, 600, 1200], dtype=float))
    est, gap = crossing_times(tr, np.array([-10, 0, 150, 600, 1199, 1300], dtype=float))
    np.testing.assert_allclose(est[2:5], [15, 60, 119.9])
    assert np.isnan(est[0]) and np.isnan(est[1]) and np.isnan(est[5])  # not bracketed
    np.testing.assert_array_equal(gap[2:5], [60, 60, 60])


def test_crossing_uses_the_first_arrival_when_a_vehicle_dwells() -> None:
    tr = Track(np.array([0, 60, 120, 180], dtype=float), np.array([0, 500, 500, 900], dtype=float))
    est, _ = crossing_times(tr, np.array([500.0]))
    assert est[0] == 60


def test_first_stop_target_is_departure_and_later_stops_arrival() -> None:
    np.testing.assert_array_equal(stop_targets(np.array([0.0, 500, 900]), 25), [25, 475, 875])


@given(
    st.lists(st.integers(1, 300), min_size=2, max_size=30),
    st.lists(st.floats(0, 800), min_size=2, max_size=30),
    st.lists(st.floats(-100, 20_000), min_size=1, max_size=20),
)
def test_interpolation_never_leaves_its_bracketing_reports(dts, das, targets) -> None:
    n = min(len(dts), len(das))
    t = np.cumsum(np.array(dts[:n], dtype=float))
    a = np.cumsum(np.array(das[:n], dtype=float))
    est, gap = crossing_times(Track(t, a), np.array(targets))
    for e, g, x in zip(est, gap, targets, strict=True):
        if np.isnan(e):
            assert x <= a[0] or x > a[-1] or a[0] == a[-1]
            continue
        k = int(np.searchsorted(a, x, side="left"))
        assert t[k - 1] <= e <= t[k] and g == t[k] - t[k - 1]
