"""Which routes count toward the rates, and the alerts that need the owner (docs/methodology.md §3 and §8).

A route is **not tracked** (its trips are left out of every rate) when Swiftly's route list doesn't include it,
or when it is a config exception (`scope.not_in_realtime_feed`: listed by Swiftly, but its vehicles don't report).
A not-tracked route **joins automatically** once at least `auto_track_min_observed_share` of its trips are
observed on `auto_track_days` consecutive service days on which it runs. It stays tracked from then on.

Every input is fixed per service date (the newest route list fetched before the date became final, and earlier
dates' run records), so re-running a date gives the same answer. Dates before the route list was collected
use the config exceptions alone.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import polars as pl

from .config import Thresholds
from .storage import Store

# Older route lists still apply, but the run raises an alert: the collector may have stopped fetching it.
ROUTE_LIST_STALE_AFTER = timedelta(hours=48)
# Alerts fire the first time something happens: "first" means not in this many earlier run records.
ALERT_LOOKBACK_RECORDS = 7


@dataclass(frozen=True)
class RouteList:
    key: str
    sha256: str
    fetched_utc: datetime
    route_ids: frozenset[str]
    short_names: frozenset[str]


def route_list_prefix(agency: str) -> str:
    return f"swiftly/{agency}/routes/"


def select_route_list(store: Store, agency: str, final_at: datetime) -> RouteList | None:
    """The newest route list fetched at or before `final_at` (later fetches never change a date's answer)."""
    candidates = []
    for o in store.list(route_list_prefix(agency)):
        name = o.key.rsplit("/", 1)[-1].removesuffix(".json")
        try:
            fetched = datetime.strptime(name, "%Y-%m-%dT%H%M%SZ").replace(tzinfo=final_at.tzinfo)
        except ValueError:
            continue
        if fetched <= final_at:
            candidates.append((fetched, o.key))
    if not candidates:
        return None
    fetched, key = max(candidates)
    body = store.get(key).body
    routes = json.loads(body)["data"]["routes"]
    return RouteList(
        key=key,
        sha256=hashlib.sha256(body).hexdigest(),
        fetched_utc=fetched,
        route_ids=frozenset(str(r["id"]) for r in routes),
        short_names=frozenset(str(r.get("shortName") or "") for r in routes) - {""},
    )


def observed_shares(trips: pl.DataFrame) -> dict[str, float | None]:
    """Per route short name: observed ÷ judged trips, from statuses assigned without any route left out."""
    s = pl.col("status")
    g = trips.group_by("route_short_name").agg(
        observed=(s == "observed").sum(), judged=s.is_in(["observed", "canceled", "unobserved"]).sum()
    )
    return {
        r["route_short_name"]: (round(r["observed"] / r["judged"], 4) if r["judged"] else None)
        for r in g.iter_rows(named=True)
    }


def route_scope(
    trips: pl.DataFrame,
    route_list: RouteList | None,
    thresholds: Thresholds,
    history: list[dict],
    service_date: date,
) -> tuple[frozenset[str], dict]:
    """Returns the route short names to leave out, and the run record's `route_scope` section.

    `trips` holds statuses assigned with no route left out. `history` is earlier run records, newest first.
    """
    routes = trips.select("route_id", "route_short_name").unique()
    scheduled = set(routes["route_short_name"].to_list())
    not_listed: set[str] = set()
    if route_list is not None:
        not_listed = {
            r["route_short_name"]
            for r in routes.iter_rows(named=True)
            if r["route_id"] not in route_list.route_ids and r["route_short_name"] not in route_list.short_names
        }
    config = scheduled & set(thresholds.not_in_realtime_feed)
    candidates = not_listed | config

    previous = next((h["route_scope"] for h in history if h.get("route_scope")), None)
    auto_tracked: dict[str, str] = dict((previous or {}).get("auto_tracked", {}))
    shares = observed_shares(trips)
    candidate_shares = {r: shares.get(r) for r in sorted(candidates)}

    need = thresholds.auto_track_days - 1
    for r in sorted(candidates - set(auto_tracked)):
        today = candidate_shares[r]
        if today is None or today < thresholds.auto_track_min_observed_share:
            continue
        earlier = [
            (h["route_scope"]["candidate_shares"] or {})[r]
            for h in history
            if h.get("route_scope") and r in (h["route_scope"].get("candidate_shares") or {})
        ][:need]
        if len(earlier) == need and all(
            s is not None and s >= thresholds.auto_track_min_observed_share for s in earlier
        ):
            auto_tracked[r] = service_date.isoformat()

    excluded = frozenset(candidates - set(auto_tracked))
    record = {
        "route_list": None
        if route_list is None
        else {
            "key": route_list.key,
            "sha256": route_list.sha256,
            "fetched_utc": route_list.fetched_utc.isoformat(),
            "short_names": sorted(route_list.short_names),
        },
        "not_in_route_list": sorted(not_listed),
        "config_not_tracked": sorted(config),
        "candidate_shares": candidate_shares,
        "auto_tracked": dict(sorted(auto_tracked.items())),
        "not_tracked": sorted(excluded),
    }
    return excluded, record


def route_alerts(meta: dict, history: list[dict], final_at: datetime) -> list[dict]:
    """Events that need the owner, each raised only the first time it happens (the run then fails visibly,
    so GitHub emails the owner). The data is published either way."""
    recent = history[:ALERT_LOOKBACK_RECORDS]
    scope = meta.get("route_scope") or {}
    d = meta["service_date"]
    alerts: list[dict] = []

    seen_review = {r for h in recent for r in h.get("routes_needing_review", [])}
    for r in meta.get("routes_needing_review", []):
        if r not in seen_review:
            alerts.append(
                {"alert": "route_not_reporting", "route": r, "detail": "tracked route with no observed trips"}
            )

    seen_reporting = {
        r for h in recent for r, s in ((h.get("route_scope") or {}).get("candidate_shares") or {}).items() if s
    }
    for r, s in (scope.get("candidate_shares") or {}).items():
        if s and r in scope.get("not_tracked", []) and r not in seen_reporting:
            alerts.append({"alert": "not_tracked_route_reporting", "route": r, "observed_share": s})

    for r, joined in (scope.get("auto_tracked") or {}).items():
        if joined == d:
            alerts.append({"alert": "route_auto_tracked", "route": r, "detail": "counted from this date on"})

    listed = scope.get("route_list")
    prev_list = next(
        (
            (h.get("route_scope") or {}).get("route_list")
            for h in history
            if (h.get("route_scope") or {}).get("route_list")
        ),
        None,
    )
    if listed and prev_list:
        now_names, before = set(listed["short_names"]), set(prev_list["short_names"])
        alerts += [{"alert": "route_list_added", "route": r} for r in sorted(now_names - before)]
        alerts += [{"alert": "route_list_removed", "route": r} for r in sorted(before - now_names)]
    if listed is None and prev_list is not None:
        alerts.append({"alert": "route_list_missing", "detail": "no route list fetched before this date"})
    elif listed and final_at - datetime.fromisoformat(listed["fetched_utc"]) > ROUTE_LIST_STALE_AFTER:
        alerts.append({"alert": "route_list_stale", "detail": f"newest route list fetched {listed['fetched_utc']}"})
    return alerts
