"""Publishes a run's outputs to R2 under processed/{agency}/ (docs/methodology.md §8), kept forever.

The data files go first and the run record last: a run record in R2 means every file it lists is there and
verified, which is what retention (retention.py) and the pending-date search rely on. Each upload is read
back and its SHA-256 compared before moving on. Publishing the same files again is harmless.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, timedelta

from .storage import Store, StoredObject

RUN_RECORD_RE = re.compile(r"runs/service_date=(\d{4}-\d{2}-\d{2})\.json$")


class PublishError(RuntimeError):
    pass


def processed_key(agency: str, rel: str) -> str:
    return f"processed/{agency}/{rel}"


def _content_type(rel: str) -> str:
    return "application/json" if rel.endswith(".json") else "application/vnd.apache.parquet"


def publish_files(store: Store, agency: str, files: dict[str, bytes]) -> list[dict]:
    """Uploads and verifies each file; the run record (runs/...) is written only after all the others."""
    order = sorted(files, key=lambda rel: (rel.startswith("runs/"), rel))
    results = []
    for rel in order:
        data = files[rel]
        digest = hashlib.sha256(data).hexdigest()
        key = processed_key(agency, rel)
        store.put(key, StoredObject(data, _content_type(rel), {"sha256": digest}))
        if hashlib.sha256(store.get(key).body).hexdigest() != digest:
            raise PublishError(f"verification failed for {key}")
        results.append({"key": key, "bytes": len(data), "sha256": digest})
    return results


def published_dates(store: Store, agency: str) -> set[str]:
    """Service dates with a run record in R2 (one LIST)."""
    out = set()
    for o in store.list(processed_key(agency, "runs/")):
        m = RUN_RECORD_RE.search(o.key)
        if m:
            out.add(m[1])
    return out


def pending_service_dates(published: set[str], first: date, last: date, limit: int) -> list[date]:
    """Unpublished service dates from `first` to `last`, oldest first, at most `limit` of them."""
    out: list[date] = []
    d = first
    while d <= last and len(out) < limit:
        if d.isoformat() not in published:
            out.append(d)
        d += timedelta(days=1)
    return out
