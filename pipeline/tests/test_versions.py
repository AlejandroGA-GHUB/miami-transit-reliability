from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from gtfs_fixture import FILES, gtfs_zip

from transit_pipeline.schedule import load_feed
from transit_pipeline.storage import MemoryStore, StoredObject
from transit_pipeline.versions import FeedCache, ScheduleVersion, list_versions, select_version

NY = ZoneInfo("America/New_York")


def calendar(start: str, end: str) -> str:
    return (
        "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        f"WK,1,1,1,1,1,0,0,{start},{end}\nWE,0,0,0,0,0,1,1,{start},{end}\n"
    )


OLD = gtfs_zip({**FILES, "calendar.txt": calendar("20260801", "20261231"), "calendar_dates.txt": ""})
NEW = gtfs_zip({**FILES, "calendar.txt": calendar("20261123", "20270425"), "calendar_dates.txt": ""})


def store_with(*items: tuple[str, bytes]) -> MemoryStore:
    s = MemoryStore()
    for key, data in items:
        s.objects[key] = StoredObject(data)
    s.objects["gtfs/miami/latest.json"] = StoredObject(b"{}")  # not a version
    return s


def pick(store: MemoryStore, d: date):
    return select_version(list_versions(store, "miami"), FeedCache(store).get, d, NY)


def test_list_versions_parses_keys_and_sorts_by_publish_time() -> None:
    s = store_with(
        ("gtfs/miami/fetched/2026-11-18T010859Z.zip", NEW), ("gtfs/miami/fetched/2026-08-01T000300Z.zip", OLD)
    )
    assert list_versions(s, "miami") == [
        ScheduleVersion("gtfs/miami/fetched/2026-08-01T000300Z.zip", datetime(2026, 8, 1, 0, 3, tzinfo=UTC)),
        ScheduleVersion("gtfs/miami/fetched/2026-11-18T010859Z.zip", datetime(2026, 11, 18, 1, 8, 59, tzinfo=UTC)),
    ]


def test_old_version_until_the_new_one_starts_then_new_takes_over() -> None:
    s = store_with(
        ("gtfs/miami/fetched/2026-08-01T000300Z.zip", OLD), ("gtfs/miami/fetched/2026-11-18T010859Z.zip", NEW)
    )
    assert pick(s, date(2026, 11, 17)).version.key.endswith("2026-08-01T000300Z.zip")
    assert pick(s, date(2026, 11, 22)).version.key.endswith("2026-08-01T000300Z.zip")
    # Both have service on Nov 23; the newer publication wins even though the old one still overlaps.
    sel = pick(s, date(2026, 11, 23))
    assert sel.version.key.endswith("2026-11-18T010859Z.zip") and sel.reason == "published-by-date"


def test_falls_back_to_a_later_publication_when_nothing_earlier_covers_the_date() -> None:
    s = store_with(("gtfs/miami/fetched/2026-11-18T010859Z.zip", NEW))
    sel = pick(s, date(2026, 11, 23))
    assert sel.reason == "published-by-date"
    only_late = store_with(("gtfs/miami/fetched/2026-12-01T000000Z.zip", NEW))
    assert pick(only_late, date(2026, 11, 24)).reason == "fallback-published-later"


def test_raises_when_no_version_has_service() -> None:
    s = store_with(("gtfs/miami/fetched/2026-08-01T000300Z.zip", OLD))
    with pytest.raises(LookupError):
        pick(s, date(2027, 6, 1))


def test_feed_cache_downloads_each_version_once() -> None:
    s = store_with(("gtfs/miami/fetched/2026-08-01T000300Z.zip", OLD))
    cache = FeedCache(s)
    sha1, feed1 = cache.get("gtfs/miami/fetched/2026-08-01T000300Z.zip")
    sha2, feed2 = cache.get("gtfs/miami/fetched/2026-08-01T000300Z.zip")
    assert sha1 == sha2 and feed1 is feed2 and s.ops["class_b"] == 1
    assert load_feed(OLD).trips.height == feed1.trips.height
