from datetime import UTC, datetime

import pytest

from transit_pipeline.archive import read_archive
from transit_pipeline.compact import (
    CompactionError,
    archive_key,
    compact_day,
    day_is_complete,
    pending_days,
)
from transit_pipeline.storage import MemoryStore, StoredObject

DAY = "2026-11-17"
NOW = datetime(2026, 11, 18, 10, 30, tzinfo=UTC)
PREFIX = f"raw/miami/trip-updates/{DAY}/"
AKEY = archive_key("miami", "trip-updates", DAY)


def seed(store: MemoryStore, names: list[str], day: str = DAY) -> None:
    for i, name in enumerate(names):
        body = (b"feed-header" + bytes([i]) * 40) * 20
        meta = {"status": "200", "bytes": str(len(body))}
        store.objects[f"raw/miami/trip-updates/{day}/{name}"] = StoredObject(body, "application/x-protobuf", meta)


def compact(store: MemoryStore, **kw):
    return compact_day(store, "miami", "trip-updates", DAY, NOW, level=3, **kw)


def test_day_is_complete_only_after_grace_period() -> None:
    assert not day_is_complete(DAY, datetime(2026, 11, 17, 23, 59, tzinfo=UTC))
    assert not day_is_complete(DAY, datetime(2026, 11, 18, 0, 14, 59, tzinfo=UTC))
    assert day_is_complete(DAY, datetime(2026, 11, 18, 0, 15, tzinfo=UTC))


def test_compacts_verifies_and_deletes_raw_objects() -> None:
    store = MemoryStore()
    seed(store, ["000000.pb", "000500.pb", "001000.err.json"])
    r = compact(store)

    assert r.status == "compacted"
    assert (r.raw_objects, r.archive_members, r.deleted) == (3, 3, 3)
    assert not any(k.startswith(PREFIX) for k in store.objects)
    manifest, members = read_archive(store.objects[AKEY].body)
    assert [m.name for m in members] == ["000000.pb", "000500.pb", "001000.err.json"]
    assert members[0].metadata["status"] == "200"
    assert members[0].key == PREFIX + "000000.pb"


def test_refuses_incomplete_day() -> None:
    store = MemoryStore()
    seed(store, ["000000.pb"])
    r = compact_day(store, "miami", "trip-updates", DAY, datetime(2026, 11, 17, 23, 0, tzinfo=UTC), level=3)
    assert r.status == "incomplete-day"
    assert PREFIX + "000000.pb" in store.objects
    assert store.ops["class_a"] == 0


def test_dry_run_writes_and_deletes_nothing() -> None:
    store = MemoryStore()
    seed(store, ["000000.pb", "000500.pb"])
    before = dict(store.objects)
    r = compact(store, dry_run=True)
    assert r.status == "dry-run"
    assert r.archive_bytes > 0
    assert store.objects == before


def test_rerun_after_success_is_a_no_op() -> None:
    store = MemoryStore()
    seed(store, ["000000.pb"])
    compact(store)
    archive = store.objects[AKEY].body
    r = compact(store)
    assert r.status == "already-compacted"
    assert store.objects[AKEY].body == archive


def test_resumes_after_crash_between_upload_and_delete() -> None:
    store = MemoryStore()
    seed(store, ["000000.pb", "000500.pb"])
    raw_before = {k: v for k, v in store.objects.items() if k.startswith(PREFIX)}
    compact(store)
    archive = store.objects[AKEY].body
    store.objects.update(raw_before)  # simulate: archive uploaded, delete never happened

    puts_before = store.ops["class_a"]
    r = compact(store)
    assert r.status == "compacted"
    assert store.objects[AKEY].body == archive  # identical bytes, so not re-uploaded
    assert store.ops["class_a"] - puts_before == 1  # just the LIST
    assert not any(k.startswith(PREFIX) for k in store.objects)


def test_merges_late_objects_into_existing_archive() -> None:
    store = MemoryStore()
    seed(store, ["000000.pb"])
    compact(store)
    seed(store, ["000000.pb", "235900.pb"])  # 000000 re-appears identical, 235900 is new
    store.objects.pop(PREFIX + "000000.pb")
    r = compact(store)
    assert r.status == "compacted"
    _, members = read_archive(store.objects[AKEY].body)
    assert [m.name for m in members] == ["000000.pb", "235900.pb"]


def test_refuses_conflicting_content() -> None:
    store = MemoryStore()
    seed(store, ["000000.pb"])
    compact(store)
    store.objects[PREFIX + "000000.pb"] = StoredObject(b"different bytes")
    with pytest.raises(CompactionError, match="differs"):
        compact(store)
    assert PREFIX + "000000.pb" in store.objects


class CorruptingStore(MemoryStore):
    """Stores a broken archive, as if the upload were silently corrupted."""

    def put(self, key, obj):
        super().put(key, StoredObject(obj.body[:-10] + b"\0" * 10, obj.content_type, obj.metadata))


def test_keeps_raw_objects_when_verification_fails() -> None:
    store = CorruptingStore()
    seed(store, ["000000.pb", "000500.pb"])
    with pytest.raises(Exception):  # noqa: B017 - zstd or checksum error, either must abort
        compact(store)
    assert sum(k.startswith(PREFIX) for k in store.objects) == 2
    assert store.ops["delete"] == 0


def test_r2_operation_cost_of_a_full_day() -> None:
    """One VP day: 1 LIST page per 1,000 keys (counted once here), 1 PUT, ~1,440 GETs plus verification."""
    store = MemoryStore()
    for m in range(1440):
        store.objects[f"raw/miami/vehicle-positions/{DAY}/{m // 60:02d}{m % 60:02d}00.pb"] = StoredObject(b"x" * 10)
    r = compact_day(store, "miami", "vehicle-positions", DAY, NOW, level=3)
    assert r.deleted == 1440
    assert store.ops["class_a"] == 2  # list + put (the fake counts a LIST as one op regardless of size)
    assert store.ops["class_b"] == 1440 + 2  # raw GETs + existence check + verification GET


def test_pending_days_lists_complete_days_only() -> None:
    store = MemoryStore()
    seed(store, ["000000.pb"], day="2026-11-16")
    seed(store, ["000000.pb"], day="2026-11-17")
    seed(store, ["000000.pb"], day="2026-11-18")
    assert pending_days(store, "miami", "trip-updates", NOW) == ["2026-11-16", "2026-11-17"]
