"""Which static GTFS version applies to a service date (spec §10.3).

Rule: among versions published by the end of the service date that have any active service on it,
use the most recently published. A new version therefore takes over from its first service date,
even while an older version still lists overlapping services. If no version published by then covers
the date, fall back to the newest covering version and flag it.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .schedule import GtfsFeed, active_service_ids, load_feed
from .storage import Store

KEY_RE = re.compile(r"^gtfs/(?P<agency>[^/]+)/fetched/(?P<ts>\d{4}-\d{2}-\d{2}T\d{6}Z)\.zip$")


@dataclass(frozen=True)
class ScheduleVersion:
    key: str
    published_utc: datetime  # when we (or the archive we backfilled from) first captured it


@dataclass(frozen=True)
class Selection:
    version: ScheduleVersion
    sha256: str
    feed: GtfsFeed
    reason: str  # "published-by-date" | "fallback-published-later"


def list_versions(store: Store, agency: str) -> list[ScheduleVersion]:
    out = []
    for o in store.list(f"gtfs/{agency}/fetched/"):
        m = KEY_RE.match(o.key)
        if m:
            ts = datetime.strptime(m["ts"], "%Y-%m-%dT%H%M%SZ").replace(tzinfo=UTC)
            out.append(ScheduleVersion(o.key, ts))
    return sorted(out, key=lambda v: (v.published_utc, v.key))


class FeedCache:
    """Downloads and parses each version at most once per process."""

    def __init__(self, store: Store) -> None:
        self._store = store
        self._feeds: dict[str, tuple[str, GtfsFeed]] = {}

    def get(self, key: str) -> tuple[str, GtfsFeed]:
        if key not in self._feeds:
            data = self._store.get(key).body
            self._feeds[key] = (hashlib.sha256(data).hexdigest(), load_feed(data))
        return self._feeds[key]


def select_version(
    versions: list[ScheduleVersion],
    load: Callable[[str], tuple[str, GtfsFeed]],
    service_date: date,
    tz: ZoneInfo,
) -> Selection:
    end_of_day = datetime.combine(service_date + timedelta(days=1), time(0), tzinfo=tz).astimezone(UTC)
    covering: list[tuple[ScheduleVersion, str, GtfsFeed]] = []
    for v in sorted(versions, key=lambda v: (v.published_utc, v.key), reverse=True):
        sha, feed = load(v.key)
        if active_service_ids(feed, service_date):
            covering.append((v, sha, feed))
    if not covering:
        raise LookupError(f"no archived schedule version has service on {service_date}")
    for v, sha, feed in covering:
        if v.published_utc < end_of_day:
            return Selection(v, sha, feed, "published-by-date")
    v, sha, feed = covering[-1]  # oldest of the later-published ones: closest to what was live
    return Selection(v, sha, feed, "fallback-published-later")
