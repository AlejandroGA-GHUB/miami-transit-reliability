from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from gtfs_fixture import FILES, gtfs_zip
from hypothesis import given
from hypothesis import strategies as st

from transit_pipeline.schedule import active_service_ids, load_feed, scheduled_trips

NY = ZoneInfo("America/New_York")
FEED = load_feed(gtfs_zip())


def test_weekday_weekend_and_exceptions() -> None:
    assert active_service_ids(FEED, date(2026, 11, 17)) == {"WK"}  # Tuesday
    assert active_service_ids(FEED, date(2026, 11, 21)) == {"WE"}  # Saturday
    assert active_service_ids(FEED, date(2026, 11, 26)) == {"WE"}  # Thanksgiving swap
    assert active_service_ids(FEED, date(2026, 12, 1)) == set()  # outside the range


def test_trip_times_handle_blanks_padding_and_after_midnight() -> None:
    times = {r["trip_id"]: r for r in FEED.trip_times.iter_rows(named=True)}
    assert (times["T1"]["first_departure_s"], times["T1"]["last_arrival_s"], times["T1"]["stop_count"]) == (
        6 * 3600,
        6 * 3600 + 30 * 60,
        3,
    )
    assert times["T2"]["last_arrival_s"] == 25 * 3600 + 10 * 60
    assert times["T3"]["first_departure_s"] == 7 * 3600  # " 7:00:00" parsed


def test_scheduled_trips_for_a_weekday() -> None:
    df = scheduled_trips(FEED, date(2026, 11, 17), NY)
    assert df["trip_id"].to_list() == ["T1", "T2", "T3"]
    t2 = df.filter(df["trip_id"] == "T2").row(0, named=True)
    # 24:50 on Tue Nov 17 is 12:50 AM EST Wednesday = 05:50 UTC Nov 18.
    assert t2["start_utc"] == datetime(2026, 11, 18, 5, 50, tzinfo=UTC)
    assert t2["end_utc"] == datetime(2026, 11, 18, 6, 10, tzinfo=UTC)


def test_empty_optional_tables_are_tolerated() -> None:
    feed = load_feed(gtfs_zip({**FILES, "calendar_dates.txt": ""}))
    assert active_service_ids(feed, date(2026, 11, 26)) == {"WK"}


def test_missing_optional_tables_are_tolerated() -> None:
    files = {k: v for k, v in FILES.items() if k != "calendar_dates.txt"}
    feed = load_feed(gtfs_zip(files))
    assert active_service_ids(feed, date(2026, 11, 26)) == {"WK"}


@given(st.dates(min_value=date(2026, 10, 25), max_value=date(2026, 12, 6)))
def test_each_trip_is_scheduled_at_most_once_and_matches_an_independent_count(d: date) -> None:
    df = scheduled_trips(FEED, d, NY)
    assert df["trip_id"].n_unique() == df.height
    # Independent count straight from the fixture text.
    in_month = date(2026, 11, 1) <= d <= date(2026, 11, 30)
    weekend = d.weekday() >= 5 or d == date(2026, 11, 26)
    expected = 0 if not in_month else (1 if weekend else 3)
    assert df.height == expected
    assert (df["end_utc"] >= df["start_utc"]).all()
