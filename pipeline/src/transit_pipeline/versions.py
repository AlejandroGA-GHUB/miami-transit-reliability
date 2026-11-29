"""Which static GTFS version applies to a service date (docs/methodology.md §1).

Rule: among versions published by the end of the service date that have any active service on it,
use the most recently published. A new version therefore takes over from its first service date,
even while an older version still lists overlapping services. If no version published by then covers
the date, fall back to the newest covering version and flag it.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .schedule import GtfsFeed, active_service_ids, load_feed
from .storage import Store, StoredObject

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


def version_key(agency: str, sha256: str) -> str:
    """One canonical copy per distinct zip, however many times it was downloaded."""
    return f"gtfs/{agency}/versions/{sha256}.zip"


def index_key(agency: str) -> str:
    return f"gtfs/{agency}/versions.json"


def _fetched_time(m: re.Match[str]) -> datetime:
    return datetime.strptime(m["ts"], "%Y-%m-%dT%H%M%SZ").replace(tzinfo=UTC)


def _iso(t: datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


def read_index(store: Store, agency: str) -> dict:
    if not store.exists(index_key(agency)):
        return {"versions": []}
    return json.loads(store.get(index_key(agency)).body)


def list_versions(store: Store, agency: str) -> list[ScheduleVersion]:
    """One entry per sighting: a zip downloaded again after a different one counts as republished then.

    Reads the deduplicated index plus any downloads not yet deduplicated.
    """
    out: list[ScheduleVersion] = []
    indexed: set[str] = set()
    for v in read_index(store, agency)["versions"]:
        for s in v["sightings"]:
            indexed.add(s["source_key"])
            out.append(ScheduleVersion(v["key"], datetime.fromisoformat(s["published_utc"])))
    for o in store.list(f"gtfs/{agency}/fetched/"):
        m = KEY_RE.match(o.key)
        if m and o.key not in indexed:
            out.append(ScheduleVersion(o.key, _fetched_time(m)))
    return sorted(set(out), key=lambda v: (v.published_utc, v.key))


def dedupe_static(store: Store, agency: str, dry_run: bool = False) -> list[dict]:
    """Moves downloaded zips under `fetched/` to `versions/{sha256}.zip`, recording each download as a sighting.

    Order makes it safe to stop at any point and re-run: copy, re-read and hash the copy, write the
    index, and only then delete the download.
    """
    index = read_index(store, agency)
    by_sha = {v["sha256"]: v for v in index["versions"]}
    results: list[dict] = []
    done: list[str] = []
    for o in sorted(store.list(f"gtfs/{agency}/fetched/"), key=lambda o: o.key):
        m = KEY_RE.match(o.key)
        if not m:
            continue
        src = store.get(o.key)
        sha = hashlib.sha256(src.body).hexdigest()
        key = version_key(agency, sha)
        outcome = "duplicate" if sha in by_sha else "new-version"
        if outcome == "new-version":
            start, end = load_feed(src.body).service_range()
            by_sha[sha] = {
                "sha256": sha,
                "key": key,
                "bytes": len(src.body),
                "service_start": start,
                "service_end": end,
                "sightings": [],
            }
            index["versions"].append(by_sha[sha])
        if not dry_run and (outcome == "new-version" or not store.exists(key)):
            store.put(key, StoredObject(src.body, "application/zip", {"sha256": sha}))
            if hashlib.sha256(store.get(key).body).hexdigest() != sha:
                raise RuntimeError(f"copy of {o.key} at {key} does not match its SHA-256")
        sightings = by_sha[sha]["sightings"]
        if o.key not in {s["source_key"] for s in sightings}:  # absent unless an earlier run stopped early
            sightings.append(
                {
                    "published_utc": _iso(_fetched_time(m)),
                    "source_key": o.key,
                    "etag": src.metadata.get("etag", ""),
                    "last_modified": src.metadata.get("lastmodified", src.metadata.get("lastModified", "")),
                }
            )
            sightings.sort(key=lambda s: s["published_utc"])
        results.append({"source": o.key, "sha256": sha, "outcome": outcome, "bytes": len(src.body)})
        done.append(o.key)
    if not results or dry_run:
        return results
    index["versions"].sort(key=lambda v: v["sightings"][0]["published_utc"])
    body = json.dumps(index, indent=2, sort_keys=True).encode()
    store.put(index_key(agency), StoredObject(body, "application/json"))
    store.delete(done)
    for r in results:
        r["deleted"] = True
    return results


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
