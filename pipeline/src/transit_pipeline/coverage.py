"""Collector coverage: which scheduled snapshot slots were captured, failed or missing on a UTC day.

Reads raw objects for days not yet compacted and the archive manifest for compacted days, so the
answer doesn't change when a day is compacted.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta

from .agencies import Agency
from .archive import read_archive
from .compact import archive_key, raw_day_prefix
from .storage import Store

ERR_SUFFIX = ".err.json"


@dataclass
class FeedCoverage:
    agency: str
    feed: str
    day: str
    source: str  # raw | archive | raw+archive | none
    expected: int
    captured: int
    failed: int
    missing_slots: list[str] = field(default_factory=list)  # HHMMSS UTC
    failed_slots: list[str] = field(default_factory=list)
    window_start: str | None = None  # ISO UTC; None when nothing was due
    window_end: str | None = None
    bytes_total: int = 0
    bytes_min: int | None = None
    bytes_max: int | None = None
    unexpected_slots: list[str] = field(default_factory=list)  # objects outside the schedule

    @property
    def coverage(self) -> float | None:
        return self.captured / self.expected if self.expected else None

    @property
    def bytes_avg(self) -> float | None:
        return self.bytes_total / self.captured if self.captured else None

    def to_dict(self) -> dict:
        return {**asdict(self), "coverage": self.coverage, "bytes_avg": self.bytes_avg}


def expected_slots(day: str, every_minutes: int, start: datetime, end: datetime) -> list[datetime]:
    """Slots of a UTC day within [start, end], aligned to whole minutes divisible by every_minutes."""
    d0 = datetime.combine(date.fromisoformat(day), datetime.min.time(), tzinfo=UTC)
    lo = max(d0, start)
    hi = min(d0 + timedelta(days=1) - timedelta(minutes=1), end)
    slots: list[datetime] = []
    t = lo.replace(second=0, microsecond=0)
    if t < lo:
        t += timedelta(minutes=1)
    while t <= hi:
        minute_index = int(t.timestamp()) // 60
        if minute_index % every_minutes == 0:
            slots.append(t)
        t += timedelta(minutes=1)
    return slots


def _slot_of(name: str) -> str:
    return name[:6]


def observed(store: Store, agency: str, feed: str, day: str) -> tuple[str, dict[str, tuple[str, int]]]:
    """Maps HHMMSS -> (status, size) from raw objects and the day archive (if any)."""
    found: dict[str, tuple[str, int]] = {}
    sources: list[str] = []

    akey = archive_key(agency, feed, day)
    if store.exists(akey):
        manifest, _ = read_archive(store.get(akey).body)
        for m in manifest["members"]:
            found[_slot_of(m["name"])] = ("err" if m["name"].endswith(ERR_SUFFIX) else "ok", m["size"])
        sources.append("archive")

    prefix = raw_day_prefix(agency, feed, day)
    raw = store.list(prefix)
    for o in raw:
        name = o.key[len(prefix) :]
        status = "err" if name.endswith(ERR_SUFFIX) else "ok"
        prev = found.get(_slot_of(name))
        if prev is None or prev[0] == "err":  # a successful snapshot outranks an error marker
            found[_slot_of(name)] = (status, o.size)
    if raw:
        sources.insert(0, "raw")

    return ("+".join(sources) or "none"), found


def day_coverage(store: Store, agency: Agency, feed: str, every_minutes: int, day: str, now: datetime) -> FeedCoverage:
    # The current minute's run may still be in flight; only judge slots at least 2 minutes old.
    end = now.replace(second=0, microsecond=0) - timedelta(minutes=2)
    slots = expected_slots(day, every_minutes, agency.collection_start, end)
    source, found = observed(store, agency.key, feed, day)

    cov = FeedCoverage(agency.key, feed, day, source, expected=len(slots), captured=0, failed=0)
    if slots:
        cov.window_start = slots[0].isoformat().replace("+00:00", "Z")
        cov.window_end = slots[-1].isoformat().replace("+00:00", "Z")
    sizes: list[int] = []
    expected_names = set()
    for t in slots:
        name = t.strftime("%H%M%S")
        expected_names.add(name)
        status, size = found.get(name, ("missing", 0))
        if status == "ok":
            cov.captured += 1
            sizes.append(size)
        elif status == "err":
            cov.failed += 1
            cov.failed_slots.append(name)
        else:
            cov.missing_slots.append(name)
    cov.unexpected_slots = sorted(n for n in found if n not in expected_names and n <= end.strftime("%H%M%S"))
    if sizes:
        cov.bytes_total, cov.bytes_min, cov.bytes_max = sum(sizes), min(sizes), max(sizes)
    return cov
