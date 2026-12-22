"""The Excel versions of the downloadable tables: readable headers and route names, real dates and percentages, only
measured routes, and a notes sheet that travels with the file. The CSVs keep the published columns instead."""

from __future__ import annotations

import io
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime

import polars as pl
import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

from .metrics import SYSTEM
from .site_data import MODE_OF_ROUTE_TYPE, Processed

MODE_NAME = {"bus": "Bus", "rail": "Metrorail", "mover": "Metromover", "other": "Other"}
TOTALS = {  # aggregate row -> (name, mode), in the order shown each day
    SYSTEM: ("All measured service", "All"),
    "ALL_BUS": ("All Metrobus", "Bus"),
    "ALL_RAIL": ("All Metrorail", "Metrorail"),
    "ALL_MOVER": ("All Metromover", "Metromover"),
}
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
SITE = "miamitransitrecord.com"


@dataclass(frozen=True)
class Column:
    header: str
    value: Callable[[dict], object]
    kind: str  # text, date, count, percent or minutes
    about: str
    width: int = 12


def _minutes(field: str) -> Callable[[dict], float | None]:
    return lambda r: None if r[field] is None else r[field] / 60


def _field(name: str) -> Callable[[dict], object]:
    return lambda r: r[name]


def _natural(key: str) -> tuple:
    """Route keys as riders would sort them: 3, 11, 100, CGABLE, MMI."""
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.findall(r"\d+|\D+", key))


DAILY = [
    Column("Date", _field("service_date"), "date", "Service day. A trip after midnight counts for the day before.", 12),
    Column(
        "Row", _field("row"), "text", "Total or Route. Filter on it before adding rows up, so nothing counts twice.", 8
    ),
    Column("Route", _field("route"), "text", "The number or letters riders see.", 10),
    Column("Route name", _field("name"), "text", "From the county's schedule, or what the total covers.", 40),
    Column("Mode", _field("mode"), "text", "Bus, Metrorail or Metromover.", 12),
    Column("Trips scheduled", _field("scheduled"), "count", "Trips in the county's schedule."),
    Column(
        "Trips judged",
        _field("judged"),
        "count",
        "Scheduled trips, except those with no data. The trip rates use these.",
    ),
    Column(
        "Trips observed", _field("observed"), "count", "Seen running in the live feed, for all or part of the trip."
    ),
    Column("Trips canceled", _field("canceled"), "count", "Marked canceled in the live feed, and not seen running."),
    Column(
        "Trips unobserved",
        _field("unobserved"),
        "count",
        "Didn't show up in the live feed, or only briefly, and weren't canceled. Not proof that a trip didn't run.",
    ),
    Column("Trips with no data", _field("no_data"), "count", "We recorded too little of the trip's time to judge it."),
    Column("% observed", _field("observed_rate"), "percent", "Trips observed out of trips judged."),
    Column("% canceled", _field("canceled_rate"), "percent", "Trips canceled out of trips judged."),
    Column("% unobserved", _field("unobserved_rate"), "percent", "Trips unobserved out of trips judged."),
    Column("% of trips judged", _field("judged_share"), "percent", "Low values mean our recording had gaps that day."),
    Column(
        "Stop checks",
        _field("timepoints_judged"),
        "count",
        "Times a bus was checked at a stop where the schedule sets a time. Buses only.",
    ),
    Column("On time", _field("on_time"), "count", "Stop checks that were on time (see the window below)."),
    Column("Early", _field("early"), "count", "Stop checks that were early."),
    Column("Late", _field("late"), "count", "Stop checks that were late."),
    Column(
        "% on time",
        _field("on_time_rate"),
        "percent",
        "On time out of stop checks. Blank when there are too few checks.",
    ),
    Column("% early", _field("early_rate"), "percent", "Early out of stop checks."),
    Column("% late", _field("late_rate"), "percent", "Late out of stop checks."),
    Column(
        "Median delay (min)",
        _minutes("median_delay_s"),
        "minutes",
        "Half the stop checks were later than this. Minus is early.",
    ),
]
WAITS = [
    Column("Date", _field("service_date"), "date", "Service day. A trip after midnight counts for the day before.", 12),
    Column("Route", _field("route"), "text", "The number or letters riders see.", 10),
    Column("Route name", _field("name"), "text", "From the county's schedule.", 40),
    Column("Direction", _field("direction"), "text", "Where it's headed.", 30),
    Column("Mode", _field("mode"), "text", "Bus, Metrorail or Metromover.", 12),
    Column(
        "Scheduled wait (min)",
        _minutes("scheduled_headway_median_s"),
        "minutes",
        "Typical scheduled time between one vehicle and the next, in the hours below.",
    ),
    Column(
        "Observed wait (min)",
        _minutes("observed_headway_median_s"),
        "minutes",
        "Typical time between vehicles, all day.",
    ),
    Column(
        "Waits measured", _field("headways"), "count", "Times between one vehicle and the next at the same timed stop."
    ),
    Column("Waits left out", _field("headways_excluded"), "count", "Not measured reliably, so not counted."),
    Column("Bunched", _field("bunched"), "count", "Vehicles that came almost together (see below)."),
    Column("Long gaps", _field("gaps"), "count", "Waits much longer than scheduled (see below)."),
    Column("% bunched", _field("bunching_rate"), "percent", "Bunched out of waits measured."),
    Column("% long gaps", _field("gap_rate"), "percent", "Long gaps out of waits measured."),
    Column(
        "Extra wait (min)",
        _minutes("excess_wait_s"),
        "minutes",
        "How much longer the average rider waited than the schedule promises.",
    ),
    Column(
        "% of trips observed", _field("observed_share"), "percent", "Trips seen in the live feed, out of those judged."
    ),
    Column(
        "Low coverage",
        lambda r: "Yes" if r["low_coverage"] else "No",
        "text",
        "Yes: too few vehicles were in the feed, so gaps look longer than they were. The site leaves these days out.",
        10,
    ),
]


def daily_figures(p: Processed) -> list[dict]:
    """Newest date first; each day's totals, then its routes."""
    rows = []
    for r in measured(p.metrics).iter_rows(named=True):
        key = r["route_id"]
        if key in TOTALS:
            name, mode = TOTALS[key]
            r |= {"row": "Total", "route": "All", "name": name, "mode": mode}
            order = (0, list(TOTALS).index(key))
            if mode in ("Metrorail", "Metromover"):  # not judged on time: blank, like their routes
                r |= dict.fromkeys(("timepoints_judged", "on_time", "early", "late"))
        else:
            r |= {"row": "Route", "route": r["key"], "name": p.route_names.get(r["key"], ""), "mode": _mode(r)}
            order = (1, _natural(r["key"]))
        rows.append((-r["service_date"].toordinal(), order, r))
    return [r for *_, r in sorted(rows, key=lambda x: x[:2])]


def bunching_and_gaps(p: Processed) -> list[dict]:
    rows = []
    for r in p.headways.iter_rows(named=True):
        d = r["direction_id"]
        named = p.direction_names.get(r["key"], {}).get(d)
        r |= {
            "route": r["key"],
            "name": p.route_names.get(r["key"], ""),
            "mode": _mode(r),
            "direction": named or (f"Direction {int(d) + 1}" if d is not None else "Unknown direction"),
        }
        rows.append((-r["service_date"].toordinal(), _natural(r["key"]), d or "", r))
    return [r for *_, r in sorted(rows, key=lambda x: x[:3])]


def measured(metrics: pl.DataFrame) -> pl.DataFrame:
    """Without the routes the live feed doesn't carry: every trip of theirs is not_tracked."""
    totals = pl.col("route_id").is_in(list(TOTALS))
    return metrics.filter(totals | (pl.col("scheduled") > pl.col("not_tracked")))


def _mode(r: dict) -> str:
    return MODE_NAME[MODE_OF_ROUTE_TYPE.get(r["route_type"] or "", "other")]


def workbook(
    sheet: str, title: str, rows: list[dict], columns: list[Column], notes: Iterable[str], newest: date
) -> bytes:
    """One table and its notes. The same rows give the same bytes: no clock values are written."""
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    wb.set_properties({"title": title, "author": SITE, "created": datetime(newest.year, newest.month, newest.day)})
    formats = {
        (kind, bold): wb.add_format({"num_format": num, "bold": bold, "align": align})
        for kind, num, align in (
            ("text", "General", "left"),
            ("date", "ddd, mmm d, yyyy", "left"),
            ("count", "#,##0", "right"),
            ("percent", "0.0%", "right"),
            ("minutes", "0.0", "right"),
        )
        for bold in (False, True)
    }
    head = wb.add_format(
        {"bold": True, "text_wrap": True, "valign": "vcenter", "bg_color": "#1C5CAB", "font_color": "#FFFFFF"}
    )
    ws = wb.add_worksheet(sheet)
    ws.set_row(0, 32)
    for c, col in enumerate(columns):
        ws.set_column(c, c, 18 if col.kind == "date" else col.width)
        ws.write_string(0, c, col.header, head)
    for i, r in enumerate(rows, start=1):
        bold = r.get("row") == "Total"
        for c, col in enumerate(columns):
            v = col.value(r)
            fmt = formats[col.kind, bold]
            if v is None:
                ws.write_blank(i, c, None, fmt)
            elif col.kind == "date":
                ws.write_datetime(i, c, datetime(v.year, v.month, v.day), fmt)
            elif col.kind == "text":
                ws.write_string(i, c, v, fmt)
            else:
                ws.write_number(i, c, v, fmt)
    last = max(len(rows), 1)
    ws.freeze_panes(1, [c.header for c in columns].index("Route name") + 1)
    ws.autofilter(0, 0, last, len(columns) - 1)
    ws.ignore_errors({"number_stored_as_text": f"A1:{xl_rowcol_to_cell(last, len(columns) - 1)}"})

    ns = wb.add_worksheet("Notes")
    ns.set_column(0, 0, 24)
    ns.set_column(1, 1, 100)
    strong = wb.add_format({"bold": True, "valign": "top"})
    big = wb.add_format({"bold": True, "font_size": 14})
    wrap = wb.add_format({"text_wrap": True, "valign": "top"})
    ns.write_string(0, 0, title, big)
    at = 2
    for text in notes:
        ns.write_string(at, 1, text, wrap)
        at += 1
    ns.write_string(at + 1, 0, "Column", strong)
    ns.write_string(at + 1, 1, "What it means", strong)
    for i, col in enumerate(columns, start=at + 2):
        ns.write_string(i, 0, col.header, wrap)
        ns.write_string(i, 1, col.about, wrap)
    wb.close()
    return buf.getvalue()


def _clock(s: float) -> str:
    h = int(s // 3600)
    return f"{h % 12 or 12} {'AM' if h < 12 else 'PM'}"


def _common_notes(p: Processed) -> list[str]:
    return [
        f"Covers {p.dates[0]} to {p.dates[-1]}. Blank cells mean there's no figure, not zero.",
        "Estimates from Miami-Dade's public live feed and schedule, offered as is. Stop times were checked against the "
        "vehicles' own GPS, not by independent observers.",
        "For a rate over several days, add up the counts first. Averaging daily percentages gives a wrong answer.",
        "Independent project, not affiliated with Miami-Dade County, DTPW or Swiftly.",
        f"License: Creative Commons Attribution 4.0 ({LICENSE_URL}). Credit: Miami Transit Record ({SITE}).",
    ]


def daily_figures_workbook(p: Processed) -> bytes:
    th = p.runs[p.dates[-1]]["thresholds"]
    notes = [
        "One row per measured route and day, after each day's totals (bold). Routes the live feed doesn't carry, "
        "mostly city trolleys, are left out.",
        f"On time means from {th['on_time_early_s'] // 60} minute early to {th['on_time_late_s'] // 60} minutes late: "
        "a common US window. The county's own definition hasn't been confirmed, so don't compare the two.",
        "Trains aren't judged on time, so those cells are blank.",
        *_common_notes(p),
    ]
    end = date.fromisoformat(p.dates[-1])
    return workbook("Daily figures", "Daily figures by route", daily_figures(p), DAILY, notes, end)


def bunching_and_gaps_workbook(p: Processed) -> bytes:
    th = p.runs[p.dates[-1]]["thresholds"]
    notes = [
        f"One row per frequent route, direction and day: scheduled every {th['frequent_max_headway_s'] // 60} minutes "
        f"or less from {_clock(th['frequent_window_start_s'])} to {_clock(th['frequent_window_end_s'])}, with a timed "
        "stop between the two ends.",
        f"Bunched: under {th['bunch_ratio']:.0%} of the scheduled wait. Long gap: over {th['gap_ratio']:g} times it.",
        *_common_notes(p),
    ]
    end = date.fromisoformat(p.dates[-1])
    return workbook("Bunching and gaps", "Bunching and gaps", bunching_and_gaps(p), WAITS, notes, end)
