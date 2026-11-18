"""Per-agency settings: the feed adapter configuration (spec §8)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class FeedSchedule:
    name: str
    every_minutes: int


@dataclass(frozen=True)
class Agency:
    key: str
    timezone: ZoneInfo
    collection_start: datetime  # first scheduled collector run, UTC
    feeds: tuple[FeedSchedule, ...]


AGENCIES = {
    "miami": Agency(
        key="miami",
        timezone=ZoneInfo("America/New_York"),
        collection_start=datetime(2026, 11, 17, 20, 39, tzinfo=UTC),
        feeds=(FeedSchedule("vehicle-positions", 1), FeedSchedule("trip-updates", 5)),
    ),
}


def get_agency(key: str) -> Agency:
    try:
        return AGENCIES[key]
    except KeyError:
        raise SystemExit(f"unknown agency {key!r}; known: {', '.join(AGENCIES)}") from None
