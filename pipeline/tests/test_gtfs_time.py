from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from transit_pipeline.gtfs_time import (
    format_gtfs_time,
    parse_gtfs_date,
    parse_gtfs_time,
    service_day_origin,
    to_utc,
)

NY = ZoneInfo("America/New_York")
# 2026 DST transitions in America/New_York.
SPRING_FORWARD = date(2026, 3, 8)
FALL_BACK = date(2026, 11, 1)

dates = st.dates(min_value=date(2020, 1, 1), max_value=date(2035, 12, 31))
gtfs_seconds = st.integers(min_value=0, max_value=48 * 3600 - 1)


def test_parse_examples() -> None:
    assert parse_gtfs_time("00:00:00") == 0
    assert parse_gtfs_time("7:05:00") == 7 * 3600 + 300
    assert parse_gtfs_time("25:10:05") == 25 * 3600 + 10 * 60 + 5
    for bad in ("", "12:00", "12:60:00", "12:00:60", "-1:00:00", "ab:cd:ef"):
        with pytest.raises(ValueError):
            parse_gtfs_time(bad)
    assert parse_gtfs_date("20261117") == date(2026, 11, 17)


@given(gtfs_seconds)
def test_format_parse_round_trip(seconds: int) -> None:
    assert parse_gtfs_time(format_gtfs_time(seconds)) == seconds


def test_normal_day_origin_is_local_midnight() -> None:
    assert service_day_origin(date(2026, 11, 17), NY) == datetime(2026, 11, 17, 5, tzinfo=UTC)  # 00:00 EST


def test_dst_days_follow_noon_minus_12h() -> None:
    # Spring forward (2 AM EST -> 3 AM EDT): noon EDT is 16:00 UTC, so the origin is 04:00 UTC = 11 PM EST
    # the evening before.
    assert service_day_origin(SPRING_FORWARD, NY) == datetime(2026, 3, 8, 4, tzinfo=UTC)
    # Fall back (2 AM EDT -> 1 AM EST): noon EST is 17:00 UTC, so the origin is 05:00 UTC = 1 AM EDT.
    assert service_day_origin(FALL_BACK, NY) == datetime(2026, 11, 1, 5, tzinfo=UTC)


def test_dst_days_keep_daytime_trips_on_wall_clock_time() -> None:
    # After the transition, GTFS times match the local wall clock on both DST days.
    for d in (SPRING_FORWARD, FALL_BACK):
        local = to_utc(d, parse_gtfs_time("08:00:00"), NY).astimezone(NY)
        assert (local.date(), local.hour, local.minute) == (d, 8, 0)


def test_dst_days_shift_times_before_the_transition() -> None:
    # The documented GTFS quirk: before the change, times are offset from the wall clock by an hour.
    early_spring = to_utc(SPRING_FORWARD, parse_gtfs_time("00:30:00"), NY).astimezone(NY)
    assert early_spring == datetime(2026, 3, 7, 23, 30, tzinfo=NY)  # 11:30 PM EST the night before
    early_fall = to_utc(FALL_BACK, parse_gtfs_time("00:30:00"), NY)
    assert early_fall == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)  # 1:30 AM EDT (the first 1:30)


def test_after_midnight_times_land_on_the_next_calendar_day() -> None:
    t = to_utc(date(2026, 11, 17), parse_gtfs_time("25:10:00"), NY)
    assert t.astimezone(NY) == datetime(2026, 11, 18, 1, 10, tzinfo=NY)


@given(dates, gtfs_seconds, gtfs_seconds)
def test_to_utc_is_strictly_monotonic(d: date, a: int, b: int) -> None:
    if a < b:
        assert to_utc(d, a, NY) < to_utc(d, b, NY)
    assert to_utc(d, b, NY) - to_utc(d, a, NY) == timedelta(seconds=b - a)


@given(dates)
def test_origin_is_within_an_hour_of_local_midnight(d: date) -> None:
    origin_local = service_day_origin(d, NY).astimezone(NY)
    midnight = datetime(d.year, d.month, d.day, tzinfo=NY)
    assert abs((origin_local - midnight).total_seconds()) <= 3600


@given(dates)
def test_noon_is_always_exactly_12h_after_origin(d: date) -> None:
    noon = to_utc(d, 12 * 3600, NY).astimezone(NY)
    assert (noon.date(), noon.hour, noon.minute) == (d, 12, 0)
