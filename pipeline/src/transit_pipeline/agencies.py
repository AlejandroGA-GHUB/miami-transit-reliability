"""Per-agency settings: the feed adapter configuration (spec §8)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class FeedSchedule:
    """When the collector fetches a feed: minutes divisible by `every_minutes`, at the seconds past the minute
    given by `cadence`, the latest entry whose start (UTC) is at or before that minute. Mirrors FEEDS in
    collector/src/config.ts."""

    name: str
    every_minutes: int
    cadence: tuple[tuple[datetime, tuple[int, ...]], ...] = ((EPOCH, (0,)),)

    def seconds_at(self, minute: datetime) -> tuple[int, ...]:
        seconds = (0,)
        for since, s in self.cadence:
            if since <= minute:
                seconds = s
        return seconds

    def slots(self, start: datetime, end: datetime) -> list[datetime]:
        """Scheduled fetch times in [start, end]."""
        out: list[datetime] = []
        m = start.replace(second=0, microsecond=0)
        while m <= end:
            if int(m.timestamp()) // 60 % self.every_minutes == 0:
                out += [t for s in self.seconds_at(m) if start <= (t := m + timedelta(seconds=s)) <= end]
            m += timedelta(minutes=1)
        return out


# Vehicles report every 10-11 s (measured 2026-11-25); from midnight Eastern on Nov 27 the collector fetches
# positions at :00, :20 and :40 instead of once a minute (collector VP_20S_FROM).
VP_20S_FROM = datetime(2026, 11, 27, 5, 0, tzinfo=UTC)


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
        feeds=(
            FeedSchedule("vehicle-positions", 1, ((EPOCH, (0,)), (VP_20S_FROM, (0, 20, 40)))),
            FeedSchedule("trip-updates", 5),
        ),
    ),
}


def get_agency(key: str) -> Agency:
    try:
        return AGENCIES[key]
    except KeyError:
        raise SystemExit(f"unknown agency {key!r}; known: {', '.join(AGENCIES)}") from None
