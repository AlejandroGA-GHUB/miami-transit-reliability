import json
from datetime import UTC, datetime

from transit_pipeline.static_gtfs import HttpResponse, archive_static, latest_key
from transit_pipeline.storage import MemoryStore

NOW = datetime(2026, 11, 18, 1, 2, 3, tzinfo=UTC)
ZIP = b"PK\x03\x04" + b"gtfs" * 100
HDRS = {"etag": '"v1"', "last-modified": "Tue, 17 Nov 2026 15:59:15 GMT"}


class FakeHttp:
    def __init__(self, *responses: HttpResponse) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, str]] = []

    def __call__(self, url: str, headers: dict[str, str]) -> HttpResponse:
        self.calls.append(headers)
        return self.responses.pop(0)


def test_stores_first_copy_with_sha_and_worker_compatible_latest() -> None:
    store = MemoryStore()
    http = FakeHttp(HttpResponse(200, HDRS, ZIP))
    r = archive_static(store, "miami", "https://x.test/g.zip", NOW, get=http)

    assert r["outcome"] == "stored"
    assert r["key"] == "gtfs/miami/fetched/2026-11-18T010203Z.zip"
    assert store.objects[r["key"]].body == ZIP
    latest = json.loads(store.objects[latest_key("miami")].body)
    assert latest == {
        "key": r["key"],
        "etag": '"v1"',
        "lastModified": "Tue, 17 Nov 2026 15:59:15 GMT",
        "bytes": len(ZIP),
        "fetchedAt": "2026-11-18T01:02:03Z",
        "sha256": r["sha256"],
    }
    assert http.calls[0] == {"User-Agent": "transit-reliability-collector/0.1"}


def test_sends_conditional_headers_and_stores_nothing_on_304() -> None:
    store = MemoryStore()
    archive_static(store, "miami", "u", NOW, get=FakeHttp(HttpResponse(200, HDRS, ZIP)))
    n = len(store.objects)
    http = FakeHttp(HttpResponse(304, {}, b""))
    assert archive_static(store, "miami", "u", NOW, get=http)["outcome"] == "unchanged"
    assert http.calls[0]["If-None-Match"] == '"v1"'
    assert len(store.objects) == n


def test_same_content_with_new_validators_is_not_stored_twice() -> None:
    store = MemoryStore()
    archive_static(store, "miami", "u", NOW, get=FakeHttp(HttpResponse(200, HDRS, ZIP)))
    n = len(store.objects)
    newer = {"etag": '"v2"', "last-modified": "Wed, 18 Nov 2026 15:59:15 GMT"}
    r = archive_static(store, "miami", "u", NOW, get=FakeHttp(HttpResponse(200, newer, ZIP)))
    assert r["outcome"] == "unchanged" and r["reason"] == "same SHA-256"
    assert len(store.objects) == n


def test_rejects_errors_and_non_zip_bodies() -> None:
    store = MemoryStore()
    assert archive_static(store, "miami", "u", NOW, get=FakeHttp(HttpResponse(403, {}, b"")))["error"] == "HTTP 403"
    r = archive_static(store, "miami", "u", NOW, get=FakeHttp(HttpResponse(200, {}, b"<html>blocked</html>")))
    assert r["error"] == "response is not a zip file"
    assert store.objects == {}
