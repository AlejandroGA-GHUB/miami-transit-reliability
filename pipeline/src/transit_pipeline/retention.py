"""Deletes compacted raw archives past the retention period (spec §10.4; 90 days from 2026-11-18,
60 days from 2026-11-25 when positions went to every 20 s).

An archive for UTC day D feeds service dates D-1 (trips after midnight) and D. It is deleted only when it
is older than the retention period AND a processed run for both of those service dates is stored in R2,
so a day is never lost before it has been processed. Processed outputs are kept forever.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .compact import FEEDS
from .publish import processed_key
from .run import run_record_path
from .storage import Store

ARCHIVE_RE = re.compile(r"^archive/(?P<agency>[^/]+)/(?P<feed>[^/]+)/(?P<day>\d{4}-\d{2}-\d{2})\.tar\.zst$")


def processed_run_key(agency: str, service_date: str) -> str:
    """The run record the daily pipeline publishes last, once a service date's outputs are verified in R2."""
    return processed_key(agency, run_record_path(service_date))


def prune_archives(store: Store, agency: str, keep_days: int, today: date, *, dry_run: bool = False) -> list[dict]:
    cutoff = today - timedelta(days=keep_days)
    results: list[dict] = []
    doomed: list[str] = []
    processed: dict[str, bool] = {}

    def is_processed(d: date) -> bool:
        key = d.isoformat()
        if key not in processed:
            processed[key] = store.exists(processed_run_key(agency, key))
        return processed[key]

    for feed in FEEDS:
        for o in store.list(f"archive/{agency}/{feed}/"):
            m = ARCHIVE_RE.match(o.key)
            if not m:
                continue
            day = datetime.strptime(m["day"], "%Y-%m-%d").date()
            if day >= cutoff:
                continue
            if not (is_processed(day - timedelta(days=1)) and is_processed(day)):
                results.append({"key": o.key, "status": "kept-unprocessed", "bytes": o.size})
                continue
            results.append({"key": o.key, "status": "would-delete" if dry_run else "deleted", "bytes": o.size})
            doomed.append(o.key)
    if doomed and not dry_run:
        store.delete(doomed)
    return results
