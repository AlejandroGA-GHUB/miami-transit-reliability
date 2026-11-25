from dataclasses import replace
from datetime import UTC, datetime, timedelta

from transit_pipeline.agencies import AGENCIES
from transit_pipeline.compact import compact_day
from transit_pipeline.coverage import day_coverage, expected_slots
from transit_pipeline.storage import MemoryStore, StoredObject

MIAMI = AGENCIES["miami"]
VP, TU = MIAMI.feeds
START = datetime(2026, 11, 17, 20, 39, tzinfo=UTC)
DAY = "2026-11-17"
AFTER_DAY = datetime(2026, 11, 18, 3, 0, tzinfo=UTC)


def put(store: MemoryStore, feed: str, slot: datetime, ok: bool = True, size: int = 100) -> None:
    name = slot.strftime("%H%M%S") + (".pb" if ok else ".err.json")
    store.objects[f"raw/miami/{feed}/{slot:%Y-%m-%d}/{name}"] = StoredObject(b"x" * size)


def test_expected_slots_respect_start_day_end_and_interval() -> None:
    vp = expected_slots(DAY, VP, START, AFTER_DAY)
    assert (vp[0], vp[-1], len(vp)) == (START, datetime(2026, 11, 17, 23, 59, tzinfo=UTC), 201)
    tu = expected_slots(DAY, TU, START, AFTER_DAY)
    assert (tu[0].minute, len(tu)) == (40, 40)
    assert len(expected_slots("2026-11-18", VP, START, AFTER_DAY + timedelta(days=2))) == 1440
    assert len(expected_slots("2026-11-18", TU, START, AFTER_DAY + timedelta(days=2))) == 288
    assert expected_slots("2026-11-16", VP, START, AFTER_DAY) == []


def test_positions_are_expected_every_20_seconds_from_the_switch() -> None:
    later = datetime(2026, 12, 1, tzinfo=UTC)
    before, switch_day, after = (
        expected_slots(d, VP, START, later) for d in ("2026-11-26", "2026-11-27", "2026-11-28")
    )
    assert len(before) == 1440 and len(after) == 4320
    # Nov 27 UTC: once a minute until 05:00, then three a minute
    assert len(switch_day) == 300 + 3 * 1140
    assert [t.strftime("%H%M%S") for t in switch_day[299:303]] == ["045900", "050000", "050020", "050040"]
    assert len(expected_slots("2026-11-28", TU, START, later)) == 288


def test_counts_captured_failed_and_missing() -> None:
    store = MemoryStore()
    for t in expected_slots(DAY, VP, START, AFTER_DAY):
        if t.strftime("%H%M") == "2058":
            continue  # the real 3:58 PM ET gap
        put(store, "vehicle-positions", t, ok=t.strftime("%H%M") != "2100", size=50)
    c = day_coverage(store, MIAMI, VP, DAY, AFTER_DAY)
    assert (c.expected, c.captured, c.failed) == (201, 199, 1)
    assert c.missing_slots == ["205800"] and c.failed_slots == ["210000"]
    assert c.source == "raw" and c.bytes_avg == 50
    assert round(c.coverage, 4) == round(199 / 201, 4)


def test_coverage_is_identical_before_and_after_compaction() -> None:
    store = MemoryStore()
    for i, t in enumerate(expected_slots(DAY, TU, START, AFTER_DAY)):
        if i != 3:
            put(store, "trip-updates", t, size=1000 + i)
    before = day_coverage(store, MIAMI, TU, DAY, AFTER_DAY)
    compact_day(store, "miami", "trip-updates", DAY, AFTER_DAY, level=3)
    after = day_coverage(store, MIAMI, TU, DAY, AFTER_DAY)
    assert after.source == "archive"
    assert replace(after, source="raw") == before


def test_ignores_slots_not_yet_due() -> None:
    store = MemoryStore()
    now = datetime(2026, 11, 18, 0, 10, 30, tzinfo=UTC)
    for t in expected_slots("2026-11-18", VP, START, now):
        put(store, "vehicle-positions", t)
    c = day_coverage(store, MIAMI, VP, "2026-11-18", now)
    assert c.expected == 9  # 00:00..00:08; 00:09 and 00:10 may still be in flight
    assert c.coverage == 1.0
