import numpy as np

from transit_pipeline.accuracy import accuracy_summary, stop_event_errors
from transit_pipeline.arrivals import Track, TripTrack
from transit_pipeline.config import Thresholds

TH = Thresholds()  # stop radius 25 m, so arrival at the stop at 1,000 m = reaching 975 m
STOPS = np.array([0.0, 1000.0, 3000.0])


def trip(t: list[int], a: list[float], stopped_at: list[tuple[int, int]]) -> TripTrack:
    return TripTrack("T", "V", Track(np.array(t, float), np.array(a, float)), STOPS, np.array([1, 2, 3]), stopped_at)


def test_a_dwell_counts_once_from_its_first_stopped_at_report() -> None:
    # Arrives between the 60 s and 120 s reports, then sits at the stop for two more reports.
    tt = trip([0, 60, 120, 180, 240, 300], [0, 600, 1000, 1000, 1000, 1600], [(0, 0), (120, 1), (180, 1), (240, 1)])
    errors, brackets = stop_event_errors([tt], TH)
    # Hiding the 120 s report: 975 m falls between 600 m at 60 s and 1,000 m at 180 s -> 172.5 s.
    # The later reports would add the dwell (up to 2 minutes) as "error"; the first stop has no arrival.
    assert errors.tolist() == [172.5 - 120] and brackets.tolist() == [120.0]


def test_a_vehicle_already_at_the_stop_is_not_a_fresh_arrival() -> None:
    # Parks 10 m short of the stop (inside its radius) and only later reports STOPPED_AT.
    tt = trip([0, 60, 120, 180, 240, 300], [0, 600, 990, 990, 1000, 1600], [(240, 1)])
    errors, _ = stop_event_errors([tt], TH)
    assert errors.size == 0
    assert accuracy_summary([tt], TH)["stopped_at_events"] == {"n": 0}


def test_a_stop_label_that_contradicts_the_gps_is_not_an_arrival() -> None:
    # Reports STOPPED_AT the stop at 3,000 m while its GPS has it 1,000 m along the route (the nearest stop is
    # the one at 1,000 m): the label runs ahead of the vehicle, so it says nothing about arriving at 3,000 m.
    tt = trip([0, 60, 120, 180, 240, 300], [0, 600, 1000, 1500, 2400, 3000], [(120, 2)])
    errors, _ = stop_event_errors([tt], TH)
    assert errors.size == 0
