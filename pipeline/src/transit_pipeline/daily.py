"""The nightly job (spec §15 phase 4): process every unpublished service date, check it, publish it.

Idempotent: a date is pending until its run record is in R2, so a missed or failed night is caught up on
the next run, oldest date first. Dates whose real-time data isn't final yet are left for a later run.
"""

from __future__ import annotations

import io
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl

from .agencies import Agency
from .checks import route_day_types, run_checks, weekday_class
from .config import DailySettings, Thresholds
from .publish import pending_service_dates, processed_key, publish_files, published_dates
from .run import DataNotFinal, process_service_date, render_outputs
from .storage import Store


def latest_candidate(agency: Agency, now: datetime) -> date:
    """The newest service date that can be final: yesterday, local time (its trips run past midnight)."""
    return now.astimezone(agency.timezone).date() - timedelta(days=1)


def comparison_metrics(store: Store, agency: Agency, today: dict[str, str], history: list[dict]) -> pl.DataFrame | None:
    """For each route (and aggregate row), its metrics from the latest earlier date it ran the same day type, so
    a Sunday is compared with a Sunday and a holiday's Sunday-service routes with a Sunday. Records written before
    day types were recorded count as their date's weekday class."""
    loaded: dict[str, pl.DataFrame | None] = {}
    rows = []
    for route, kind in today.items():
        for h in history:  # newest first
            types = h.get("route_day_types")
            if (types.get(route) if types else weekday_class(date.fromisoformat(h["service_date"]))) != kind:
                continue
            d = h["service_date"]
            if d not in loaded:
                key = processed_key(agency.key, f"daily_metrics/service_date={d}/part.parquet")
                loaded[d] = pl.read_parquet(io.BytesIO(store.get(key).body)) if store.exists(key) else None
            if loaded[d] is not None:
                rows.append(loaded[d].filter(pl.col("route_id") == route))
            break
    return pl.concat(rows, how="vertical_relaxed") if rows else None


def run_daily(
    store: Store,
    agency: Agency,
    thresholds: Thresholds,
    settings: DailySettings,
    now: datetime,
    *,
    dates: list[date] | None = None,
    publish: bool = True,
    out_dir: Path | None = None,
) -> list[dict]:
    """Returns one result per date. Status: published, processed (publish=False), check-failed, not-final,
    nothing-pending, or error."""
    explicit = dates is not None
    if dates is None:
        dates = pending_service_dates(
            published_dates(store, agency.key),
            settings.first_service_date,
            latest_candidate(agency, now),
            settings.max_dates_per_run,
        )
        if not dates:
            return [{"status": "nothing-pending", "checked_at": now.isoformat()}]

    results: list[dict] = []
    for d in dates:
        r: dict = {"service_date": d.isoformat()}
        try:
            out = process_service_date(store, agency, d, thresholds, now)
        except DataNotFinal as e:
            results.append({**r, "status": "not-final", "reason": str(e)})
            if not explicit:
                break  # later dates aren't final either
            continue
        except Exception as e:  # report and move on to the next date
            results.append({**r, "status": "error", "error": f"{type(e).__name__}: {e}"})
            continue

        zip_bytes = store.get(out.meta["schedule"]["key"]).body
        out.meta["route_day_types"] = route_day_types(zip_bytes, d)
        checks = run_checks(
            out.trips,
            out.metrics,
            zip_bytes,
            d,
            comparison_metrics(store, agency, out.meta["route_day_types"], out.history),
            jump_points=settings.jump_points,
            jump_min_judged=settings.jump_min_judged,
            did_not_run_trips=sum(e["trips"] for e in out.meta.get("did_not_run", [])),
        )
        out.meta["checks"] = checks
        files = render_outputs(out)
        if out_dir is not None:
            for rel, data in files.items():
                path = out_dir / agency.key / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)

        system = out.metrics.filter(pl.col("route_id") == "ALL").row(0, named=True)
        r |= {
            "scheduled": system["scheduled"],
            "judged": system["judged"],
            "unobserved_rate": system["unobserved_rate"],
            "on_time_rate": system.get("on_time_rate"),
            "flags": checks["flags"],
            "alerts": out.meta.get("alerts", []),
            "bytes": sum(len(v) for v in files.values()),
        }
        if checks["errors"]:
            results.append({**r, "status": "check-failed", "errors": checks["errors"]})
            continue
        if publish:
            try:
                publish_files(store, agency.key, files)
            except Exception as e:
                results.append({**r, "status": "error", "error": f"publish: {type(e).__name__}: {e}"})
                continue
        results.append({**r, "status": "published" if publish else "processed"})
    return results
