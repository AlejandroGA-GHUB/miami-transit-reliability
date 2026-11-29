"""Daily per-route metrics from trip statuses (docs/methodology.md)."""

from __future__ import annotations

import polars as pl

# Aggregate rows. Rail (route_type 1/2) and the Metromover (0) are reported apart from buses, so
# differences in how each mode is tracked can't blur the headline bus numbers.
SYSTEM = "ALL"
MODES = {"ALL_BUS": ["3"], "ALL_RAIL": ["1", "2"], "ALL_MOVER": ["0"]}


def _counts(df: pl.DataFrame, by: list[str]) -> pl.DataFrame:
    s = pl.col("status")
    exprs = [
        pl.len().alias("scheduled"),
        (s == "observed").sum().alias("observed"),
        (s == "canceled").sum().alias("canceled"),
        (s == "unobserved").sum().alias("unobserved"),
        (s == "no_data").sum().alias("no_data"),
        (s == "not_tracked").sum().alias("not_tracked"),
        ((s == "unobserved") & pl.col("seen_briefly")).sum().alias("unobserved_seen_briefly"),
        pl.col("collector_coverage").mean().alias("mean_trip_collector_coverage"),
    ]
    return df.group_by(by).agg(exprs) if by else df.select(exprs)


def daily_route_metrics(trips: pl.DataFrame) -> pl.DataFrame:
    """One row per route plus aggregate rows (ALL, ALL_BUS, ALL_RAIL, ALL_MOVER).

    Rates use only trips that could be judged: scheduled minus no_data minus not_tracked.
      unobserved_rate = unobserved / judged     ((scheduled - observed - canceled) / scheduled,
      canceled_rate   = canceled / judged        restricted to trips the collector and feed could see)
      judged_share    = judged / tracked         (how much of the tracked day the numbers speak for)
    Aggregate rows exclude not_tracked trips entirely.
    """
    service_date = trips["service_date"][0] if trips.height else None
    per_route = _counts(trips, ["route_id"]).join(
        trips.select("route_id", "route_short_name", "route_type").unique(), on="route_id", how="left"
    )
    tracked = trips.filter(pl.col("status") != "not_tracked")
    aggregates = [_counts(tracked, []).with_columns(route_id=pl.lit(SYSTEM))]
    for name, types in MODES.items():
        aggregates.append(
            _counts(tracked.filter(pl.col("route_type").is_in(types)), []).with_columns(route_id=pl.lit(name))
        )
    agg = pl.concat(aggregates, how="vertical_relaxed").with_columns(
        route_short_name=pl.lit(None, pl.String), route_type=pl.lit(None, pl.String)
    )
    out = pl.concat([agg.select(per_route.columns), per_route], how="vertical_relaxed")
    judged = pl.col("scheduled") - pl.col("no_data") - pl.col("not_tracked")
    out = out.with_columns(
        service_date=pl.lit(service_date),
        judged=judged,
        unobserved_rate=pl.when(judged > 0).then(pl.col("unobserved") / judged),
        canceled_rate=pl.when(judged > 0).then(pl.col("canceled") / judged),
        observed_rate=pl.when(judged > 0).then(pl.col("observed") / judged),
        judged_share=pl.when(pl.col("scheduled") - pl.col("not_tracked") > 0).then(
            judged / (pl.col("scheduled") - pl.col("not_tracked"))
        ),
    )
    order = (
        pl.when(pl.col("route_id") == SYSTEM).then(0).when(pl.col("route_id").is_in(list(MODES))).then(1).otherwise(2)
    )
    return out.sort(order, "route_id").select(
        "service_date", "route_id", "route_short_name", "route_type",
        "scheduled", "observed", "canceled", "unobserved", "no_data", "not_tracked", "judged",
        "unobserved_seen_briefly", "unobserved_rate", "canceled_rate", "observed_rate", "judged_share",
        "mean_trip_collector_coverage",
    )  # fmt: skip


def routes_needing_review(metrics: pl.DataFrame, min_judged: int) -> list[str]:
    """Tracked routes with enough judged trips but no observations: a new feed gap, or a real outage."""
    rows = metrics.filter(
        ~pl.col("route_id").is_in([SYSTEM, *MODES]) & (pl.col("judged") >= min_judged) & (pl.col("observed") == 0)
    )
    return sorted(rows["route_short_name"].fill_null(rows["route_id"]).to_list())
