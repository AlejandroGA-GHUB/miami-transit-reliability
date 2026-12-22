import math

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from transit_pipeline.arrivals import Track, arrival_targets, choose_along, clean_track, continuation, crossing_times
from transit_pipeline.config import Thresholds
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
    tr = clean_track(t, a, back_jitter_m=50, max_speed_mps=40, max_gap_s=180)
    np.testing.assert_array_equal(tr.t, [0, 60, 120, 300])
    np.testing.assert_array_equal(tr.a, [0, 300, 300, 900])  # 280 flattened to 300
    assert tr.drops == {"same_time": 1, "backward": 1, "jump": 1}


def clean(t, a) -> Track:
    th = Thresholds()
    return clean_track(np.array(t, float), np.array(a, float), th.back_jitter_m, th.max_speed_mps, th.max_interp_gap_s)


def test_a_bus_crossing_its_route_on_the_way_to_the_first_stop_does_not_start_the_trip_there() -> None:
    # Labeled with its trip half an hour early, the bus touches the route 6 km along, then runs it from the start.
    drive_t, drive_a = [0, 20, 40], [6000, 6100, 6200]
    run_t = np.arange(1800, 1800 + 20 * 51, 20)
    run_a = np.linspace(0, 10_000, 51)
    tr = clean([*drive_t, *run_t], [*drive_a, *run_a])
    np.testing.assert_array_equal(tr.t, run_t)
    np.testing.assert_allclose(tr.a, run_a)
    assert tr.drops["other_run"] == 3 and tr.drops["backward"] == 0


def test_driving_back_along_the_route_after_the_trip_does_not_erase_it() -> None:
    run_t, run_a = np.arange(0, 1020, 20), np.linspace(0, 10_000, 51)
    back_t, back_a = np.arange(1020, 2040, 20), np.linspace(9800, 0, 51)
    tr = clean([*run_t, *back_t], [*run_a, *back_a])
    np.testing.assert_array_equal(tr.t[:51], run_t)
    assert tr.a[-1] == 10_000


def test_one_position_far_ahead_does_not_discard_the_reports_after_it() -> None:
    a = np.linspace(0, 10_000, 51)
    a[10] += 700  # a GPS error 700 m ahead, within the speed limit for 20 s
    tr = clean(np.arange(0, 1020, 20), a)
    assert len(tr.t) == 50 and 200 not in tr.t


@given(st.lists(st.tuples(st.integers(1, 400), st.floats(0, 20_000)), min_size=1, max_size=40))
def test_a_cleaned_track_only_moves_forward_in_time_and_space_at_a_plausible_speed(steps) -> None:
    th = Thresholds()
    tr = clean(np.cumsum([dt for dt, _ in steps]), [x for _, x in steps])
    assert (np.diff(tr.t) > 0).all() and (np.diff(tr.a) >= 0).all()
    assert (np.diff(tr.a) <= th.max_speed_mps * np.diff(tr.t) + 1e-6).all()
    assert len(tr.t) + sum(tr.drops.values()) == len(steps)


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


def test_a_relabeled_vehicle_still_reaches_the_last_stop() -> None:
    """The trip's own reports stop 400 m short of the end (the feed moved the vehicle to its next trip); its
    next reports carry it to the end, stop at the first one off the shape, and ignore the 15-minute limit's far side."""
    line, th = east_line(2000), Thresholds()
    own_t, own_a = np.array([0.0, 60.0, 120.0]), np.array([1000.0, 1300.0, 1600.0])
    # Next reports: 1800 m, 2000 m (the end), then 400 m north of the route (deadheading), then back on it.
    north = LAT + 400 / 111_195
    t = np.array([100.0, 180.0, 240.0, 300.0, 360.0, 2000.0])
    lat = np.array([LAT, LAT, LAT, north, LAT, LAT])
    lon = np.array([lon_at(x) for x in (1500.0, 1800.0, 2000.0, 2000.0, 1990.0, 1999.0)])
    ct, ca = continuation(line, after_s=120.0, from_along=1600.0, end_along=2000.0, reports=(t, lat, lon), th=th)
    assert ct.tolist() == [180.0, 240.0]  # after the trip's last report, before the off-shape one
    np.testing.assert_allclose(ca, [1800.0, 2000.0], atol=1.0)
    track = clean(np.concatenate([own_t, ct]), np.concatenate([own_a, ca]))
    est, gap = crossing_times(track, np.array([2000.0 - th.stop_radius_m]))
    assert 230 < est[0] < 240 and gap[0] == 60.0


def test_the_last_stop_counts_as_reached_at_the_terminal_not_at_the_pole() -> None:
    th = Thresholds()  # 25 m around stops, 150 m at the last one
    np.testing.assert_allclose(arrival_targets(np.array([0.0, 1000.0, 2000.0]), th), [-25.0, 975.0, 1850.0])
    # Never before leaving the stop ahead of it, and never after the ordinary radius.
    np.testing.assert_allclose(arrival_targets(np.array([0.0, 1900.0, 2000.0]), th)[-1], 1925.0)
    np.testing.assert_allclose(arrival_targets(np.array([0.0, 1990.0, 2000.0]), th)[-1], 1975.0)
    # A bus 60 m short of the stop waits 10 minutes for its next trip: it arrived before the wait, not after.
    track = Track(np.array([0.0, 60.0, 80.0, 680.0, 700.0]), np.array([1500.0, 1800.0, 1940.0, 1940.0, 1990.0]))
    est, _ = crossing_times(track, arrival_targets(np.array([0.0, 1000.0, 2000.0]), th)[-1:])
    assert 60 < est[0] < 80
