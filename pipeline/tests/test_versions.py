import json
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from gtfs_fixture import FILES, gtfs_zip

from transit_pipeline.schedule import load_feed
from transit_pipeline.storage import MemoryStore, StoredObject
from transit_pipeline.versions import (
    FeedCache,
    ScheduleVersion,
    dedupe_static,
    index_key,
    list_versions,
    select_version,
    version_key,
)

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


OLD_KEY, NEW_KEY = "gtfs/miami/fetched/2026-08-01T000300Z.zip", "gtfs/miami/fetched/2026-11-18T010859Z.zip"


def sha(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def test_dedupe_moves_each_zip_to_its_hash_and_selection_is_unchanged() -> None:
    s = store_with((OLD_KEY, OLD), (NEW_KEY, NEW))
    before = {d: pick(s, d).sha256 for d in (date(2026, 11, 17), date(2026, 11, 23))}

    results = dedupe_static(s, "miami")
    assert [r["outcome"] for r in results] == ["new-version", "new-version"]
    assert not any(k.startswith("gtfs/miami/fetched/") for k in s.objects)
    assert s.objects[version_key("miami", sha(OLD))].body == OLD

    index = json.loads(s.objects[index_key("miami")].body)
    assert [(v["service_start"], v["service_end"]) for v in index["versions"]] == [
        ("20260801", "20261231"),
        ("20261123", "20270425"),
    ]
    assert index["versions"][0]["sightings"][0]["published_utc"] == "2026-08-01T00:03:00Z"
    assert {d: pick(s, d).sha256 for d in before} == before
    assert dedupe_static(s, "miami") == []  # nothing left to do


def test_an_identical_download_becomes_a_sighting_not_a_copy() -> None:
    s = store_with((OLD_KEY, OLD))
    dedupe_static(s, "miami")
    s.objects["gtfs/miami/fetched/2026-12-01T091500Z.zip"] = StoredObject(OLD, metadata={"etag": '"v2"'})
    results = dedupe_static(s, "miami")
    assert results[0]["outcome"] == "duplicate"
    assert [k for k in s.objects if k.endswith(".zip")] == [version_key("miami", sha(OLD))]
    sightings = json.loads(s.objects[index_key("miami")].body)["versions"][0]["sightings"]
    assert [x["published_utc"] for x in sightings] == ["2026-08-01T00:03:00Z", "2026-12-01T09:15:00Z"]
    assert sightings[1]["etag"] == '"v2"'


def test_a_republished_older_zip_takes_over_again() -> None:
    # OLD, then NEW, then OLD again (an agency rolling back): from the re-sighting on, OLD applies.
    s = store_with((OLD_KEY, OLD), (NEW_KEY, NEW), ("gtfs/miami/fetched/2026-11-25T170000Z.zip", OLD))
    dedupe_static(s, "miami")
    assert pick(s, date(2026, 11, 24)).sha256 == sha(NEW)
    assert pick(s, date(2026, 11, 25)).sha256 == sha(OLD)  # re-sighted at noon ET on the 25th


def test_dry_run_writes_nothing() -> None:
    s = store_with((OLD_KEY, OLD))
    before = dict(s.objects)
    assert dedupe_static(s, "miami", dry_run=True)[0]["outcome"] == "new-version"
    assert s.objects == before


def test_undeduped_downloads_are_still_listed() -> None:
    s = store_with((OLD_KEY, OLD))
    dedupe_static(s, "miami")
    s.objects[NEW_KEY] = StoredObject(NEW)  # the Worker stored a new zip; dedupe hasn't run yet
    assert [v.key for v in list_versions(s, "miami")] == [version_key("miami", sha(OLD)), NEW_KEY]


def test_resumes_after_stopping_between_index_write_and_delete() -> None:
    s = store_with((OLD_KEY, OLD))
    dedupe_static(s, "miami")
    s.objects[OLD_KEY] = StoredObject(OLD)  # as if the delete never happened
    assert dedupe_static(s, "miami")[0]["outcome"] == "duplicate"
    sightings = json.loads(s.objects[index_key("miami")].body)["versions"][0]["sightings"]
    assert len(sightings) == 1 and OLD_KEY not in s.objects
