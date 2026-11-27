from datetime import date

import polars as pl
from gtfs_fixture import FILES, gtfs_zip

from transit_pipeline.checks import independent_trip_count, metric_jumps, run_checks


def test_independent_count_follows_calendar_and_exceptions() -> None:
    z = gtfs_zip(FILES)
    assert independent_trip_count(z, date(2026, 11, 17)) == 3  # Tuesday: WK (T1, T2, T3)
    assert independent_trip_count(z, date(2026, 11, 21)) == 1  # Saturday: WE (T4)
    assert independent_trip_count(z, date(2026, 11, 26)) == 1  # Thanksgiving: WK removed, WE added
    assert independent_trip_count(z, date(2026, 12, 1)) == 0  # after the calendar ends


def _metrics(rates: dict[str, tuple[int, float]]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "route_id": list(rates),
            "judged": [j for j, _ in rates.values()],
            "unobserved_rate": [r for _, r in rates.values()],
            "judged_share": [1.0] * len(rates),
        }
    )


def test_metric_jumps_flag_big_moves_on_well_judged_routes() -> None:
    prev = _metrics({"ALL": (500, 0.10), "R1": (40, 0.05), "R2": (40, 0.10), "R3": (5, 0.0)})
    today = _metrics({"ALL": (500, 0.12), "R1": (40, 0.30), "R2": (40, 0.20), "R3": (5, 1.0)})
    flags = metric_jumps(today, prev, 0.15, 20)
    assert [(f["route_id"], f["previous"], f["today"]) for f in flags] == [("R1", 0.05, 0.3)]  # R3: too few
    assert metric_jumps(today, None, 0.15, 20) == []


def test_checks_catch_count_mismatches_and_duplicates() -> None:
    z = gtfs_zip(FILES)
    trips = pl.DataFrame({"trip_id": ["T1", "T2", "T3"], "status": ["observed", "canceled", "unobserved"]})
    m = _metrics({"ALL": (3, 1 / 3)})
    ok = run_checks(trips, m, z, date(2026, 11, 17), None, jump_points=0.15, jump_min_judged=20)
    assert ok["errors"] == [] and ok["independent_scheduled_trips"] == 3

    bad = pl.DataFrame({"trip_id": ["T1", "T1", "T3"], "status": ["observed", "unobserved", "ghost"]})
    errors = run_checks(bad, m, z, date(2026, 11, 17), None, jump_points=0.15, jump_min_judged=20)["errors"]
    assert len(errors) == 2 and "appear more than once" in errors[0] and "ghost" in errors[1]
    short = run_checks(trips.head(2), m, z, date(2026, 11, 17), None, jump_points=0.15, jump_min_judged=20)
    assert short["errors"] == ["scheduled trips 2 != independent count 3"]
    kw = {"jump_points": 0.15, "jump_min_judged": 20}
    skipped = run_checks(trips.head(2), m, z, date(2026, 11, 17), None, did_not_run_trips=1, **kw)
    assert skipped["errors"] == []  # a reviewed did-not-run trip left the schedule
    wrong = run_checks(trips.head(1), m, z, date(2026, 11, 17), None, did_not_run_trips=1, **kw)
    assert wrong["errors"] == ["scheduled trips 1 + 1 did not run != independent count 3"]
