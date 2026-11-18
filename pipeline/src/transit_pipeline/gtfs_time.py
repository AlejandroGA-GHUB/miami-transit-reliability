"""GTFS time arithmetic.

GTFS stop times are seconds past "noon minus 12 hours" on the service date, in the agency's timezone.
That origin is local midnight on normal days, but 11 PM the previous evening or 1 AM on DST-change
days. Values can exceed 24:00:00 for trips that run past midnight (e.g. 25:10:00 = 1:10 AM the next
morning, still belonging to the earlier service date).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def parse_gtfs_time(value: str) -> int:
    """'25:10:05' -> 90605 seconds. Accepts single-digit hours ('7:05:00')."""
    parts = value.strip().split(":")
    if len(parts) != 3:
        raise ValueError(f"invalid GTFS time {value!r}")
    h, m, s = (int(p) for p in parts)
    if h < 0 or not (0 <= m < 60 and 0 <= s < 60):
        raise ValueError(f"invalid GTFS time {value!r}")
    return h * 3600 + m * 60 + s


def format_gtfs_time(seconds: int) -> str:
    if seconds < 0:
        raise ValueError("negative GTFS time")
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def service_day_origin(service_date: date, tz: ZoneInfo) -> datetime:
    """'Noon minus 12h' of the service date, as an aware UTC datetime."""
    noon_local = datetime.combine(service_date, time(12), tzinfo=tz)
    return noon_local.astimezone(UTC) - timedelta(hours=12)


def to_utc(service_date: date, seconds: int, tz: ZoneInfo) -> datetime:
    """Absolute UTC instant of a GTFS time on a service date."""
    return service_day_origin(service_date, tz) + timedelta(seconds=seconds)


def parse_gtfs_date(value: str) -> date:
    """'20261117' -> date(2026, 11, 17)."""
    return datetime.strptime(value.strip(), "%Y%m%d").date()


def format_gtfs_date(d: date) -> str:
    return d.strftime("%Y%m%d")
