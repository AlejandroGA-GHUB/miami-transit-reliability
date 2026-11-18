"""Archives the agency's static GTFS zip in R2 when it changes.

Writes the same keys and `latest.json` format as the collector Worker's daily job, so either can run;
this one also records the SHA-256 (cheap here, too CPU-heavy in the Worker).
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime

from .storage import Store, StoredObject

USER_AGENT = "transit-reliability-collector/0.1"  # same honest, generic UA as the Worker
MAX_BYTES = 100_000_000
DEFAULT_STATIC_URL = "https://www.miamidade.gov/transit/googletransit/current/google_transit.zip"


def fetched_key(agency: str, when: datetime) -> str:
    return f"gtfs/{agency}/fetched/{when.strftime('%Y-%m-%dT%H%M%SZ')}.zip"


def latest_key(agency: str) -> str:
    return f"gtfs/{agency}/latest.json"


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes


def http_get(url: str, headers: dict[str, str], timeout: float = 120) -> HttpResponse:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(MAX_BYTES + 1)
            return HttpResponse(r.status, {k.lower(): v for k, v in r.headers.items()}, body)
    except urllib.error.HTTPError as e:
        return HttpResponse(e.code, {k.lower(): v for k, v in e.headers.items()}, b"")


def archive_static(store: Store, agency: str, url: str, now: datetime, get=http_get) -> dict:
    prev = None
    if store.exists(latest_key(agency)):
        try:
            prev = json.loads(store.get(latest_key(agency)).body)
        except ValueError:
            prev = None

    headers = {"User-Agent": USER_AGENT}
    if prev and prev.get("etag"):
        headers["If-None-Match"] = prev["etag"]
    if prev and prev.get("lastModified"):
        headers["If-Modified-Since"] = prev["lastModified"]

    r = get(url, headers)
    if r.status == 304:
        return {"outcome": "unchanged", "reason": "304 Not Modified"}
    if r.status != 200:
        return {"outcome": "error", "error": f"HTTP {r.status}"}
    if len(r.body) > MAX_BYTES:
        return {"outcome": "error", "error": "response exceeds size cap"}
    if not r.body.startswith(b"PK"):
        return {"outcome": "error", "error": "response is not a zip file"}

    sha = hashlib.sha256(r.body).hexdigest()
    if prev and prev.get("sha256") == sha:
        return {"outcome": "unchanged", "reason": "same SHA-256", "sha256": sha}

    key = fetched_key(agency, now)
    etag, last_modified = r.headers.get("etag"), r.headers.get("last-modified")
    meta = {"etag": etag or "", "lastModified": last_modified or "", "sourceUrl": url, "sha256": sha}
    store.put(key, StoredObject(r.body, "application/zip", meta))
    latest = {
        "key": key,
        "etag": etag,
        "lastModified": last_modified,
        "bytes": len(r.body),
        "fetchedAt": now.isoformat().replace("+00:00", "Z"),
        "sha256": sha,
    }
    store.put(latest_key(agency), StoredObject(json.dumps(latest).encode(), "application/json"))
    return {"outcome": "stored", "key": key, "bytes": len(r.body), "sha256": sha}


def utcnow() -> datetime:
    return datetime.now(UTC)
