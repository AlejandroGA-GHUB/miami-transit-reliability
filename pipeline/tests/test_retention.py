from datetime import date

from transit_pipeline.retention import processed_run_key, prune_archives
from transit_pipeline.storage import MemoryStore, StoredObject

TODAY = date(2027, 3, 1)


def store_with_days(*days: str) -> MemoryStore:
    s = MemoryStore()
    for d in days:
        for feed in ("vehicle-positions", "trip-updates"):
            s.objects[f"archive/miami/{feed}/{d}.tar.zst"] = StoredObject(b"x" * 10)
    return s


def mark_processed(s: MemoryStore, *dates: str) -> None:
    for d in dates:
        s.objects[processed_run_key("miami", d)] = StoredObject(b"{}")


def test_deletes_only_archives_past_retention_whose_service_dates_are_processed() -> None:
    s = store_with_days("2026-11-30", "2026-12-01", "2026-12-02")  # cutoff for 90 days: 2026-12-01
    mark_processed(s, "2026-11-29", "2026-11-30")
    out = {
        r["key"].split("/")[-1] + "/" + r["key"].split("/")[2]: r["status"]
        for r in prune_archives(s, "miami", 90, TODAY)
    }
    assert out == {"2026-11-30.tar.zst/vehicle-positions": "deleted", "2026-11-30.tar.zst/trip-updates": "deleted"}
    assert not any("2026-11-30" in k for k in s.objects if k.startswith("archive/"))
    assert sum(k.startswith("archive/") for k in s.objects) == 4  # Dec 1 and 2 are within 90 days


def test_keeps_an_old_archive_until_both_service_dates_it_feeds_are_processed() -> None:
    s = store_with_days("2026-11-01")
    mark_processed(s, "2026-11-01")  # but not 2026-10-31, whose after-midnight trips are in this day
    out = prune_archives(s, "miami", 90, TODAY)
    assert {r["status"] for r in out} == {"kept-unprocessed"}
    assert sum(k.startswith("archive/") for k in s.objects) == 2


def test_dry_run_deletes_nothing() -> None:
    s = store_with_days("2026-11-01")
    mark_processed(s, "2026-10-31", "2026-11-01")
    assert {r["status"] for r in prune_archives(s, "miami", 90, TODAY, dry_run=True)} == {"would-delete"}
    assert sum(k.startswith("archive/") for k in s.objects) == 2
