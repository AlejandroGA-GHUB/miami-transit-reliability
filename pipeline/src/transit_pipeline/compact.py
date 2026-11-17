"""Packs each finished UTC day of raw snapshots into one verified archive per feed, then deletes the raw files.

Safe to re-run at any point: an existing archive is merged with any raw objects still present, and raw
objects are deleted only after the uploaded archive has been downloaded again and verified.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta

from .archive import DEFAULT_LEVEL, Member, build_archive, read_archive
from .storage import Store, StoredObject

FEEDS = ("vehicle-positions", "trip-updates")
# The 23:59 UTC run finishes within seconds; wait this long after midnight before treating a day as final.
COMPLETE_AFTER = timedelta(minutes=15)


def raw_day_prefix(agency: str, feed: str, day: str) -> str:
    return f"raw/{agency}/{feed}/{day}/"


def archive_key(agency: str, feed: str, day: str) -> str:
    return f"archive/{agency}/{feed}/{day}.tar.zst"


def day_is_complete(day: str, now: datetime) -> bool:
    start = datetime.combine(date.fromisoformat(day), datetime.min.time(), tzinfo=UTC)
    return now >= start + timedelta(days=1) + COMPLETE_AFTER


@dataclass
class CompactResult:
    agency: str
    feed: str
    day: str
    status: str  # compacted | already-compacted | empty | incomplete-day | dry-run
    raw_objects: int = 0
    raw_bytes: int = 0
    archive_members: int = 0
    archive_bytes: int = 0
    deleted: int = 0

    @property
    def ratio(self) -> float | None:
        return round(self.raw_bytes / self.archive_bytes, 2) if self.archive_bytes and self.raw_bytes else None

    def to_dict(self) -> dict:
        return {**asdict(self), "ratio": self.ratio}


class CompactionError(RuntimeError):
    pass


def compact_day(
    store: Store,
    agency: str,
    feed: str,
    day: str,
    now: datetime,
    *,
    dry_run: bool = False,
    level: int = DEFAULT_LEVEL,
) -> CompactResult:
    result = CompactResult(agency, feed, day, status="empty")
    if not day_is_complete(day, now):
        result.status = "incomplete-day"
        return result

    prefix = raw_day_prefix(agency, feed, day)
    raw_infos = store.list(prefix)
    akey = archive_key(agency, feed, day)
    if not raw_infos:
        result.status = "already-compacted" if store.exists(akey) else "empty"
        return result

    raw_members: dict[str, Member] = {}
    for info in raw_infos:
        name = info.key[len(prefix) :]
        if "/" in name:
            raise CompactionError(f"unexpected nested key {info.key}")
        obj = store.get(info.key)
        raw_members[name] = Member(name, info.key, obj.body, obj.content_type, obj.metadata)
    result.raw_objects = len(raw_members)
    result.raw_bytes = sum(len(m.body) for m in raw_members.values())

    # Merge with an existing archive (a previous run that crashed before deleting, or late objects).
    existing_data: bytes | None = None
    merged = dict(raw_members)
    if store.exists(akey):
        existing_data = store.get(akey).body
        _, existing_members = read_archive(existing_data)
        for m in existing_members:
            if m.name in merged and merged[m.name].sha256 != m.sha256:
                raise CompactionError(f"{akey}: {m.name} differs from the raw object; refusing to overwrite")
            merged.setdefault(m.name, m)

    data = build_archive(agency, feed, day, list(merged.values()), level=level)
    result.archive_members = len(merged)
    result.archive_bytes = len(data)

    if dry_run:
        result.status = "dry-run"
        return result

    if data != existing_data:
        store.put(akey, StoredObject(data, "application/zstd", {"members": str(len(merged))}))

    # Verify what is actually stored before deleting anything.
    _, stored_members = read_archive(store.get(akey).body)
    stored = {m.name: m.sha256 for m in stored_members}
    for name, m in raw_members.items():
        if stored.get(name) != m.sha256:
            raise CompactionError(f"{akey}: verification failed for {name}; raw objects kept")

    store.delete(m.key for m in raw_members.values())
    result.deleted = len(raw_members)
    result.status = "compacted"
    return result


def pending_days(store: Store, agency: str, feed: str, now: datetime) -> list[str]:
    """Days that still have raw objects and are complete."""
    prefixes = store.list_prefixes(f"raw/{agency}/{feed}/")
    days = [p.rstrip("/").rsplit("/", 1)[-1] for p in prefixes]
    return sorted(d for d in days if day_is_complete(d, now))
