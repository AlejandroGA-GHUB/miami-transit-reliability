"""The downloads are the published files, verified, without vehicle numbers."""

import csv
import hashlib
import io
import json

import polars as pl
import pytest
from polars.testing import assert_frame_equal
from test_daily import D1, D, daily
from test_golden_day import golden_store

from transit_pipeline.downloads import DownloadError, DownloadFiles
from transit_pipeline.site_data import load_processed


@pytest.fixture(scope="module")
def store():
    s = golden_store()
    assert {r["status"] for r in daily(s)} == {"published"}
    return s


def build(store, out, trip_days=30):
    files = DownloadFiles(out, "miami")
    p = load_processed(store, "miami", trip_days, keep=files.keep)
    return files.finish(p), p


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
        columns = pl.read_parquet(f).columns if f.suffix == ".parquet" else pl.read_csv(f).columns
        assert "vehicle_id" not in columns, f.name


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
        text = (tmp_path / "miami" / f["file"]).read_text(encoding="utf-8")
        r = list(csv.DictReader(io.StringIO(text)))
        assert len(r) == f["rows"]
        return r

    figures = rows("daily_figures")
    assert len(figures) == p.metrics.height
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
