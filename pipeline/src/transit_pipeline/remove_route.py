"""Leaves a route out of every published date by recalculating the stored results; raw data isn't needed.

Removing a route only relabels its trips and changes the totals, so it covers dates whose raw archives retention
has deleted, in seconds per date. Every other route's figures are kept as published. Adding a route back isn't
possible this way: a left-out route's stop times aren't stored. What can't be recalculated is the run record's
`accuracy` and report counts, which keep the removed route's share; the record says so in `adjustments`.
"""

from __future__ import annotations

import hashlib
import io
import json
from datetime import date
from pathlib import Path

import polars as pl

from .agencies import Agency
from .checks import metric_jumps
from .config import DailySettings, Thresholds
from .daily import comparison_metrics
from .match import leave_out_routes, status_expr
from .metrics import MODES, SYSTEM, daily_route_metrics, routes_needing_review
from .performance import on_time_metrics
from .publish import processed_key, publish_files, published_dates
from .run import HISTORY_DAYS, parquet_bytes, pipeline_version, run_record_path
from .scope import observed_shares
from .storage import Store

ON_TIME_COLUMNS = (
    "timepoints_judged", "on_time", "early", "late", "median_delay_s", "p90_delay_s",
    "on_time_rate", "early_rate", "late_rate",
)  # fmt: skip


class _Updated:
    """The store with the files recalculated so far on top, so later dates compare with the new figures."""

    def __init__(self, store: Store) -> None:
        self.store, self.files = store, {}

    def exists(self, key: str) -> bool:
        return key in self.files or self.store.exists(key)

    def get(self, key: str):  # noqa: ANN201
        return self.files[key] if key in self.files else self.store.get(key)


def _table(store: Store, agency: str, name: str, d: str) -> pl.DataFrame:
    return pl.read_parquet(io.BytesIO(store.get(processed_key(agency, f"{name}/service_date={d}/part.parquet")).body))


def _record_thresholds(record: dict) -> Thresholds:
    """The thresholds the date was published with (current defaults for any its record doesn't have)."""
    known = {k: v for k, v in record["thresholds"].items() if k in Thresholds.__dataclass_fields__}
    return Thresholds(**{**known, "not_in_realtime_feed": frozenset(known.get("not_in_realtime_feed", ()))})


def remove_from_metrics(
    published: pl.DataFrame, trips: pl.DataFrame, arrivals: pl.DataFrame, route: str, min_timepoints: int
) -> pl.DataFrame:
    """The published metrics with `route` left out. `trips` and `arrivals` already leave it out. Only the route's
    own row and the aggregate rows that counted it change."""
    rows = trips.filter(pl.col("route_short_name") == route)
    own = rows["route_id"].unique().to_list()
    modes = [m for m, types in MODES.items() if rows["route_type"].is_in(types).any()]
    changed = [*own, SYSTEM, *modes]
    counts = daily_route_metrics(trips)
    kept = published.filter(~pl.col("route_id").is_in(changed))
    int_cols = [c for c, t in counts.schema.items() if t.is_integer()]
    check = kept.select("route_id", *int_cols).join(counts.select("route_id", *int_cols), on="route_id", how="left")
    off = [c for c in int_cols if (check[c].ne_missing(check[f"{c}_right"])).any()]
    if off or counts.height != published.height:
        raise ValueError(f"stored trips don't reproduce the published metrics ({off or 'rows differ'})")

    had_on_time = published.filter(pl.col("route_id").is_in(own))["timepoints_judged"].fill_null(0).sum() > 0
    if had_on_time:
        event = pl.when(pl.col("is_last")).then(pl.col("arrival_utc")).otherwise(pl.col("departure_utc"))
        classified = arrivals.with_columns(
            delay_s=(event - pl.col("scheduled_event_utc")).dt.total_milliseconds() / 1000
        ).join(trips.select("trip_id", "route_type"), on="trip_id", how="left")
        on_time = on_time_metrics(classified, min_timepoints)
    else:  # none of its stops were judged: the totals' on-time figures don't change
        on_time = published.select("route_id", *ON_TIME_COLUMNS).filter(~pl.col("route_id").is_in(own))
    new = counts.filter(pl.col("route_id").is_in(changed)).join(on_time, on="route_id", how="left")
    merged = pl.concat([kept.select(published.columns), new.select(published.columns).cast(dict(published.schema))])
    return (
        counts.select("route_id")
        .join(merged, on="route_id", how="left", maintain_order="left")
        .select(published.columns)
    )


def remove_route_from_date(store: Store, agency: Agency, record: dict, route: str, reason: str) -> dict[str, bytes]:
    """The date's changed files and new run record, by path relative to the agency folder."""
    d = record["service_date"]
    th = _record_thresholds(record)
    trips = _table(store, agency.key, "trips", d)
    is_route = pl.col("route_short_name") == route
    judged = trips.with_columns(status=status_expr(th))
    stored = trips["status"]
    if ((stored != "not_tracked") & (stored != judged["status"])).any():
        raise ValueError("stored statuses don't follow from the stored trips: reprocess from raw instead")
    share = observed_shares(judged.filter(is_route)).get(route)

    trips = leave_out_routes(trips, {route})
    gone = trips.filter(is_route)["trip_id"].implode()
    gone_routes = trips.filter(is_route)["route_id"].unique().implode()
    arrivals = _table(store, agency.key, "arrivals", d).filter(~pl.col("trip_id").is_in(gone))
    headways = _table(store, agency.key, "headways", d).filter(~pl.col("route_id").is_in(gone_routes))
    metrics = remove_from_metrics(
        _table(store, agency.key, "daily_metrics", d), trips, arrivals, route, th.on_time_min_timepoints_for_rate
    )
    files = {
        f"trips/service_date={d}/part.parquet": parquet_bytes(trips),
        f"daily_metrics/service_date={d}/part.parquet": parquet_bytes(metrics),
        f"arrivals/service_date={d}/part.parquet": parquet_bytes(arrivals),
        f"headways/service_date={d}/part.parquet": parquet_bytes(headways),
    }

    scope = record["route_scope"]
    event = pl.when(pl.col("is_last")).then(pl.col("arrival_utc")).otherwise(pl.col("departure_utc"))
    new = {
        **record,
        "thresholds": {**record["thresholds"], "not_in_realtime_feed": sorted({*th.not_in_realtime_feed, route})},
        "status_counts": dict(sorted(trips.group_by("status").len().iter_rows())),
        "routes_needing_review": routes_needing_review(metrics, th.review_zero_observation_min_judged),
        "route_scope": {
            **scope,
            "config_not_tracked": sorted({*scope["config_not_tracked"], route}),
            "candidate_shares": dict(sorted({**scope["candidate_shares"], route: share}.items())),
            "not_tracked": sorted({*scope["not_tracked"], route}),
        },
        "arrivals": {
            **record["arrivals"],
            "stop_estimates": arrivals.height,
            "departures_estimated": int(arrivals["departure_utc"].is_not_null().sum()),
            "events_uncertain": int(arrivals.select((event.is_not_null() & pl.col("uncertain")).sum()).item()),
            "timepoints_judged": int(arrivals["otp_class"].is_not_null().sum()),
        },
        "frequent_route_directions": headways.height,
        "alerts": [a for a in record.get("alerts", []) if a.get("route") != route],
        "outputs": {**record["outputs"], **{k: hashlib.sha256(v).hexdigest() for k, v in files.items()}},
        "adjustments": [
            *record.get("adjustments", []),
            {"action": "remove_route", "route": route, "reason": reason, "pipeline_version": pipeline_version()},
        ],
    }
    files[run_record_path(d)] = (json.dumps(new, indent=2, sort_keys=True) + "\n").encode()
    return files


def remove_route(
    store: Store,
    agency: Agency,
    thresholds: Thresholds,
    settings: DailySettings,
    route: str,
    reason: str,
    *,
    publish: bool = True,
    out_dir: Path | None = None,
) -> list[dict]:
    """Returns one result per published date, oldest first. Status: published, processed (publish=False),
    unchanged (not scheduled that date, or already left out), or error. Safe to repeat after an interruption."""
    if route not in thresholds.not_in_realtime_feed:
        raise ValueError(f"{route} isn't in scope.not_in_realtime_feed: add it first, or new dates will count it")
    view = _Updated(store)
    results: list[dict] = []
    history: list[dict] = []  # newest first
    for d in sorted(published_dates(store, agency.key)):
        r: dict = {"service_date": d}
        record = json.loads(store.get(processed_key(agency.key, run_record_path(d))).body)
        try:
            before = _table(store, agency.key, "daily_metrics", d)
            if route in (record["route_scope"].get("auto_tracked") or {}):
                raise ValueError("the route joined automatically by this date")
            if route in record["route_scope"]["not_tracked"] or route not in before["route_short_name"].to_list():
                results.append({**r, "status": "unchanged"})
            else:
                files = remove_route_from_date(store, agency, record, route, reason)
                rel = run_record_path(d)
                record = json.loads(files[rel])
                metrics = pl.read_parquet(io.BytesIO(files[f"daily_metrics/service_date={d}/part.parquet"]))
                if record.get("route_day_types"):
                    recent = [h for h in history if (date.fromisoformat(d) - _day(h)).days <= HISTORY_DAYS]
                    previous = comparison_metrics(view, agency, record["route_day_types"], recent)
                    record["checks"] = {
                        **record["checks"],
                        "flags": metric_jumps(metrics, previous, settings.jump_points, settings.jump_min_judged),
                    }
                    files[rel] = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode()
                if out_dir is not None:
                    for name, data in files.items():
                        path = out_dir / agency.key / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(data)
                if publish:
                    publish_files(store, agency.key, files)
                for name, data in files.items():
                    if name.startswith("daily_metrics/"):
                        view.files[processed_key(agency.key, name)] = _Body(data)
                after = metrics.filter(pl.col("route_id") == SYSTEM).row(0, named=True)
                old = before.filter(pl.col("route_id") == SYSTEM).row(0, named=True)
                results.append(
                    {
                        **r,
                        "status": "published" if publish else "processed",
                        "judged": [old["judged"], after["judged"]],
                        "unobserved_rate": [old["unobserved_rate"], after["unobserved_rate"]],
                        "on_time_rate": [old["on_time_rate"], after["on_time_rate"]],
                        "route_observed_share": record["route_scope"]["candidate_shares"][route],
                    }
                )
        except Exception as e:  # report and move on to the next date
            results.append({**r, "status": "error", "error": f"{type(e).__name__}: {e}"})
        history.insert(0, record)
    return results


class _Body:
    def __init__(self, body: bytes) -> None:
        self.body = body


def _day(record: dict) -> date:
    return date.fromisoformat(record["service_date"])
