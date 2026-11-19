import hashlib
from datetime import date

import pytest

from transit_pipeline.publish import (
    PublishError,
    pending_service_dates,
    processed_key,
    publish_files,
    published_dates,
)
from transit_pipeline.retention import processed_run_key
from transit_pipeline.storage import MemoryStore, StoredObject

FILES = {
    "runs/service_date=2026-11-18.json": b"{}",
    "trips/service_date=2026-11-18/part.parquet": b"trips",
    "arrivals/service_date=2026-11-18/part.parquet": b"arrivals",
}


class LoggingStore(MemoryStore):
    def __init__(self) -> None:
        super().__init__()
        self.puts: list[str] = []

    def put(self, key: str, obj: StoredObject) -> None:
        self.puts.append(key)
        super().put(key, obj)


def test_publish_writes_the_run_record_last_and_verifies() -> None:
    s = LoggingStore()
    results = publish_files(s, "miami", FILES)
    assert s.puts[-1] == processed_run_key("miami", "2026-11-18")  # retention keys off this exact object
    assert len(s.puts) == 3 and s.ops["class_a"] == 3 and s.ops["class_b"] == 3  # one read-back each
    obj = s.objects[processed_key("miami", "trips/service_date=2026-11-18/part.parquet")]
    assert obj.metadata["sha256"] == hashlib.sha256(b"trips").hexdigest()
    assert obj.content_type == "application/vnd.apache.parquet"
    assert [r["bytes"] for r in results] == [8, 5, 2]
    publish_files(s, "miami", FILES)  # publishing again is harmless
    assert published_dates(s, "miami") == {"2026-11-18"}


def test_a_failed_verification_stops_before_the_run_record() -> None:
    class Corrupting(LoggingStore):
        def get(self, key: str) -> StoredObject:
            obj = super().get(key)
            return StoredObject(obj.body + b"x") if "arrivals" in key else obj

    s = Corrupting()
    with pytest.raises(PublishError):
        publish_files(s, "miami", FILES)
    assert published_dates(s, "miami") == set()


def test_pending_dates_fill_holes_oldest_first_up_to_the_limit() -> None:
    published = {"2026-11-18", "2026-11-20"}
    got = pending_service_dates(published, date(2026, 11, 18), date(2026, 11, 25), 3)
    assert got == [date(2026, 11, 19), date(2026, 11, 21), date(2026, 11, 22)]
    assert pending_service_dates(published, date(2026, 11, 18), date(2026, 11, 17), 7) == []
