from datetime import date

import polars as pl
import pytest

from transit_pipeline.metrics import daily_route_metrics, routes_needing_review


def trips(rows: list[tuple[str, str, str, str]]) -> pl.DataFrame:
    """rows of (route_id, short_name, route_type, status)."""
    return pl.DataFrame(
        {
            "service_date": [date(2026, 11, 17)] * len(rows),
            "route_id": [r[0] for r in rows],
            "route_short_name": [r[1] for r in rows],
            "route_type": [r[2] for r in rows],
            "status": [r[3] for r in rows],
            "seen_briefly": [False] * len(rows),
            "collector_coverage": [1.0] * len(rows),
        }
    )


DATA = trips(
    [("B1", "1", "3", s) for s in ["observed"] * 8 + ["unobserved", "canceled"]]
    + [("B2", "2", "3", s) for s in ["observed", "unobserved", "no_data", "no_data"]]
    + [("T", "TROLLEY", "3", "not_tracked")] * 5
    + [("R", "RAIL", "2", "observed")] * 3
    + [("M", "MOVER", "0", s) for s in ["observed", "unobserved"]]
)


def by_route(df: pl.DataFrame) -> dict[str, dict]:
    return {r["route_id"]: r for r in df.iter_rows(named=True)}


def test_route_rows_and_rates() -> None:
    m = by_route(daily_route_metrics(DATA))
    b1, b2 = m["B1"], m["B2"]
    assert (b1["judged"], b1["unobserved_rate"], b1["canceled_rate"]) == (10, 0.1, 0.1)
    assert (b2["judged"], b2["unobserved_rate"], b2["judged_share"]) == (2, 0.5, 0.5)
    assert m["T"]["judged"] == 0 and m["T"]["unobserved_rate"] is None and m["T"]["not_tracked"] == 5


def test_aggregates_exclude_not_tracked_and_split_modes() -> None:
    m = by_route(daily_route_metrics(DATA))
    assert m["ALL"]["scheduled"] == 19 and m["ALL"]["not_tracked"] == 0
    assert m["ALL_BUS"]["judged"] == 12 and m["ALL_BUS"]["unobserved"] == 2
    assert m["ALL_BUS"]["unobserved_rate"] == pytest.approx(2 / 12)
    assert m["ALL_RAIL"]["unobserved_rate"] == 0.0
    assert m["ALL_MOVER"]["unobserved_rate"] == 0.5
    order = daily_route_metrics(DATA)["route_id"].to_list()
    assert order[:4] == ["ALL", "ALL_BUS", "ALL_MOVER", "ALL_RAIL"]


def test_counts_add_up_for_every_row() -> None:
    df = daily_route_metrics(DATA)
    parts = df["observed"] + df["canceled"] + df["unobserved"] + df["no_data"] + df["not_tracked"]
    assert (parts == df["scheduled"]).all()


def test_review_flags_tracked_routes_with_no_observations() -> None:
    quiet = trips([("Q", "QUIET", "3", "unobserved")] * 6 + [("T", "TROLLEY", "3", "not_tracked")] * 6)
    assert routes_needing_review(daily_route_metrics(quiet), min_judged=5) == ["QUIET"]
    assert routes_needing_review(daily_route_metrics(quiet), min_judged=7) == []
