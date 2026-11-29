"""The downloads are the published files, verified, without vehicle numbers."""

import csv
import hashlib
import io
import json
import zipfile
from xml.etree import ElementTree as ET

import polars as pl
import pytest
from polars.testing import assert_frame_equal
from test_daily import D1, D, daily
from test_golden_day import golden_store

from transit_pipeline.downloads import DownloadError, DownloadFiles
from transit_pipeline.site_data import load_processed
from transit_pipeline.spreadsheets import _natural, bunching_and_gaps_workbook, daily_figures_workbook

UNMEASURED = 2  # the golden schedule has one route the feed doesn't carry, on both dates


@pytest.fixture(scope="module")
def store():
    s = golden_store()
    assert {r["status"] for r in daily(s)} == {"published"}
    return s


def build(store, out, trip_days=30):
    files = DownloadFiles(out, "miami")
    p = load_processed(store, "miami", trip_days, keep=files.keep)
    return files.finish(p), p


def sheet(data: bytes) -> list[list[str | None]]:
    """The first worksheet's cells as Excel stores them (numbers as text), read without an Excel library."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        strings = ["".join(t.itertext()) for t in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns)]
        rows = []
        for r in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).findall(".//m:row", ns):
            row = []
            for c in r.findall("m:c", ns):
                v = c.find("m:v", ns)
                row.append(None if v is None else strings[int(v.text)] if c.get("t") == "s" else v.text)
            rows.append(row)
    return rows


def test_parquet_files_are_the_published_ones_without_vehicle_numbers(store, tmp_path) -> None:
    listing, _ = build(store, tmp_path)
    assert [d["date"] for d in listing["days"]] == [str(D), str(D1)]
    for d in listing["days"]:
        for field, table in (("trips", "trips"), ("stop_times", "arrivals")):
            data = (tmp_path / "miami" / d[field]["file"]).read_bytes()
            published = store.objects[f"processed/miami/{table}/service_date={d['date']}/part.parquet"].body
            assert len(data) == d[field]["bytes"] and hashlib.sha256(data).hexdigest() == d[field]["sha256"]
            if table == "trips":
                assert data == published
            else:
                full = pl.read_parquet(io.BytesIO(published))
                assert "vehicle_id" in full.columns
                assert_frame_equal(pl.read_parquet(io.BytesIO(data)), full.drop("vehicle_id"))


def test_no_download_has_a_vehicle_number(store, tmp_path) -> None:
    build(store, tmp_path)
    for f in (tmp_path / "miami" / "downloads").rglob("*.*"):
        if f.suffix == ".xlsx":
            assert not any("vehicle" in h.lower() for h in sheet(f.read_bytes())[0]), f.name
        else:
            columns = pl.read_parquet(f).columns if f.suffix == ".parquet" else pl.read_csv(f).columns
            assert "vehicle_id" not in columns, f.name


def test_excel_has_the_same_figures_with_readable_names(store, tmp_path) -> None:
    listing, p = build(store, tmp_path)
    t = listing["tables"]["daily_figures"]
    rows = sheet((tmp_path / "miami" / t["excel"]["file"]).read_bytes())
    head, body = rows[0], [dict(zip(rows[0], r, strict=True)) for r in rows[1:]]
    assert head[:5] == ["Date", "Row", "Route", "Route name", "Mode"] and len(body) == t["rows"]
    # Newest date first, each day's totals before its routes, real Excel dates.
    days = [float(r["Date"]) for r in body]
    assert days == sorted(days, reverse=True) and days[0] - days[-1] == (D1 - D).days
    assert [r["Route name"] for r in body[:4]] == [
        "All measured service",
        "All Metrobus",
        "All Metrorail",
        "All Metromover",
    ]
    old = [r for r in body if float(r["Date"]) == days[-1]]
    total = old[0]
    want = p.metrics.filter((pl.col("route_id") == "ALL") & (pl.col("service_date") == D)).row(0, named=True)
    assert total["Row"] == "Total" and float(total["Trips judged"]) == want["judged"]
    assert float(total["% unobserved"]) == pytest.approx(want["unobserved_rate"])
    assert old[1]["Stop checks"] is not None and old[2]["Stop checks"] is None  # trains aren't judged on time
    routes = [r for r in old if r["Row"] == "Route"]
    assert [r["Route"] for r in routes] == ["1", "2", "3"]
    for field in ("Trips scheduled", "Trips observed", "Trips canceled", "Trips unobserved", "Trips with no data"):
        assert sum(float(r[field]) for r in routes) == float(total[field])


def test_excel_waits_match_the_table(store, tmp_path) -> None:
    listing, p = build(store, tmp_path)
    rows = sheet((tmp_path / "miami" / listing["tables"]["bunching_and_gaps"]["excel"]["file"]).read_bytes())
    body = [dict(zip(rows[0], r, strict=True)) for r in rows[1:]]
    want = p.headways.filter(pl.col("service_date") == D).row(0, named=True)
    got = body[-1]  # the oldest date
    assert got["Route"] == "3" and got["Direction"] == "Direction 1"
    assert float(got["Bunched"]) == want["bunched"]
    assert float(got["Extra wait (min)"]) == pytest.approx(want["excess_wait_s"] / 60)
    assert body[0]["Low coverage"] == "Yes"


def test_excel_files_are_byte_identical(store, tmp_path) -> None:
    _, p = build(store, tmp_path)
    assert daily_figures_workbook(p) == daily_figures_workbook(p)
    assert bunching_and_gaps_workbook(p) == bunching_and_gaps_workbook(p)


def test_routes_sort_as_riders_would() -> None:
    assert sorted(["MMI", "100", "3", "CGABLE", "11"], key=_natural) == ["3", "11", "100", "CGABLE", "MMI"]


def test_stop_times_cover_only_the_last_dates(store, tmp_path) -> None:
    listing, _ = build(store, tmp_path, trip_days=1)
    old, new = listing["days"]
    assert old["trips"] and old["stop_times"] is None
    assert new["trips"] and new["stop_times"]


def test_reads_one_extra_object_per_older_date_only(store, tmp_path) -> None:
    def reads(trip_days, keep):
        before = store.ops["class_b"]
        load_processed(store, "miami", trip_days, keep=keep)
        return store.ops["class_b"] - before

    keep = DownloadFiles(tmp_path, "miami").keep
    assert reads(30, keep) == reads(30, None)
    assert reads(1, keep) == reads(1, None) + 1


def test_csvs_hold_every_row_and_agree_with_the_tables(store, tmp_path) -> None:
    listing, p = build(store, tmp_path)

    def rows(table):
        f = listing["tables"][table]
        text = (tmp_path / "miami" / f["csv"]["file"]).read_text(encoding="utf-8")
        r = list(csv.DictReader(io.StringIO(text)))
        assert len(r) == f["rows"]
        return r

    figures = rows("daily_figures")
    assert len(figures) == p.metrics.height - UNMEASURED
    assert not any(r["route_short_name"] == "TROLLEY" for r in figures)
    total = next(r for r in figures if r["route_id"] == "ALL" and r["service_date"] == str(D))
    want = p.metrics.filter((pl.col("route_id") == "ALL") & (pl.col("service_date") == D)).row(0, named=True)
    assert int(total["judged"]) == want["judged"]
    assert float(total["unobserved_rate"]) == pytest.approx(want["unobserved_rate"], abs=1e-6)
    assert "key" not in total
    waits = rows("bunching_and_gaps")
    assert len(waits) == p.headways.height and waits[0]["route_short_name"] == "3"


def test_a_file_that_differs_from_its_run_record_stops_the_build(store, tmp_path) -> None:
    files = DownloadFiles(tmp_path, "miami")
    run = json.loads(store.objects[f"processed/miami/runs/service_date={D}.json"].body)
    with pytest.raises(DownloadError, match="SHA-256"):
        files.keep("trips", str(D), b"tampered", run)
