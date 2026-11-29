"""Builds the site's downloadable files from the published outputs. Never the raw feed.

Files, under {out}/{agency}/downloads/:
  {agency}-daily-figures.xlsx, .csv      one row per measured route and day (daily_metrics), every date
  {agency}-bunching-and-gaps.xlsx, .csv  one row per frequent route, direction and day (headways), every date
                                         The .xlsx is for reading (spreadsheets.py); the .csv has the table's columns.
  trips/{agency}-trips-{date}.parquet            every scheduled trip and its status, every date
  stop-times/{agency}-stop-times-{date}.parquet  estimated stop times (arrivals), the last 30 dates only: they are
                                                 ~3.4 MB a day, and every file ships with every site deploy
and {out}/{agency}/downloads.json, the list the Downloads page shows.

Each published Parquet file is checked against the run record's SHA-256 (a mismatch stops the build). Trips are
offered byte for byte; stop times without `vehicle_id`, the feed's own identifier, which lets a reader follow one
vehicle (and so possibly its driver) all day. The only R2 reads beyond the site data's own are one per date older
than 30 days (its trips).
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import polars as pl

from .site_data import Processed
from .spreadsheets import bunching_and_gaps_workbook, daily_figures_workbook, measured

CSV_DIGITS = 6
TABLES = {"trips": "trips", "arrivals": "stop-times"}  # processed table -> folder and file name
PRIVATE_COLUMNS = {"arrivals": ["vehicle_id"]}  # left out of the download


class DownloadError(RuntimeError):
    pass


class DownloadFiles:
    """Receives each published table as load_processed reads it, and writes the ones offered for download."""

    def __init__(self, out_dir: Path, agency: str) -> None:
        self.root = out_dir / agency
        self.agency = agency
        self.days: dict[str, dict[str, dict]] = {}

    def keep(self, table: str, day: str, data: bytes, run: dict) -> None:
        digest = hashlib.sha256(data).hexdigest()
        rel = f"{table}/service_date={day}/part.parquet"
        if run.get("outputs", {}).get(rel) != digest:
            raise DownloadError(f"{rel} doesn't match the SHA-256 in its run record")
        if table in PRIVATE_COLUMNS:
            buf = io.BytesIO()
            pl.read_parquet(io.BytesIO(data)).drop(PRIVATE_COLUMNS[table]).write_parquet(buf, compression="zstd")
            data = buf.getvalue()
        name = TABLES[table]
        file = f"downloads/{name}/{self.agency}-{name}-{day}.parquet"
        self._write(file, data)
        self.days.setdefault(day, {})[table] = {
            "file": file,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    def finish(self, p: Processed) -> dict:
        """Writes the CSVs and returns the list of everything offered (downloads.json)."""
        figures = measured(p.metrics).drop("key").sort("service_date", maintain_order=True)
        waits = p.headways.select(
            "service_date",
            "route_id",
            pl.col("key").alias("route_short_name"),
            pl.exclude("service_date", "route_id", "key", "route_type"),
        ).sort("service_date", "route_short_name", "direction_id")
        return {
            "first_date": p.dates[0],
            "latest_date": p.dates[-1],
            "tables": {
                "daily_figures": self._table("daily-figures", figures, daily_figures_workbook(p)),
                "bunching_and_gaps": self._table("bunching-and-gaps", waits, bunching_and_gaps_workbook(p)),
            },
            "days": [
                {"date": d, "trips": f.get("trips"), "stop_times": f.get("arrivals")}
                for d, f in sorted(self.days.items())
            ],
        }

    def _table(self, name: str, df: pl.DataFrame, xlsx: bytes) -> dict:
        out: dict = {"rows": df.height}
        csv = df.write_csv(float_precision=CSV_DIGITS).encode()
        for kind, data in (("excel", xlsx), ("csv", csv)):
            file = f"downloads/{self.agency}-{name}.{'xlsx' if kind == 'excel' else 'csv'}"
            self._write(file, data)
            out[kind] = {"file": file, "bytes": len(data)}
        return out

    def _write(self, file: str, data: bytes) -> None:
        path = self.root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
