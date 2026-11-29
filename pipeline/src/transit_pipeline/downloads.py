"""Builds the site's downloadable files from the published outputs. Never the raw feed.

Files, under {out}/{agency}/downloads/:
  {agency}-daily-figures.csv           one row per route and day (daily_metrics), every date
  {agency}-bunching-and-gaps.csv       one row per frequent route, direction and day (headways), every date
  trips/{agency}-trips-{date}.parquet            every scheduled trip and its status, every date
  stop-times/{agency}-stop-times-{date}.parquet  estimated stop times (arrivals), the last 30 dates only: they are
                                                 ~3.4 MB a day, and every file ships with every site deploy
and {out}/{agency}/downloads.json, the list the Downloads page shows.

The Parquet files are the published ones, byte for byte, checked against the run record's SHA-256 (a mismatch
stops the build). The only R2 reads beyond the site data's own are one per date older than 30 days (its trips).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import polars as pl

from .site_data import Processed

CSV_DIGITS = 6
TABLES = {"trips": "trips", "arrivals": "stop-times"}  # processed table -> folder and file name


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
        name = TABLES[table]
        file = f"downloads/{name}/{self.agency}-{name}-{day}.parquet"
        self._write(file, data)
        self.days.setdefault(day, {})[table] = {"file": file, "bytes": len(data), "sha256": digest}

    def finish(self, p: Processed) -> dict:
        """Writes the CSVs and returns the list of everything offered (downloads.json)."""
        figures = p.metrics.drop("key").sort("service_date", maintain_order=True)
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
                "daily_figures": self._csv("daily-figures", figures),
                "bunching_and_gaps": self._csv("bunching-and-gaps", waits),
            },
            "days": [
                {"date": d, "trips": f.get("trips"), "stop_times": f.get("arrivals")}
                for d, f in sorted(self.days.items())
            ],
        }

    def _csv(self, name: str, df: pl.DataFrame) -> dict:
        file = f"downloads/{self.agency}-{name}.csv"
        data = df.write_csv(float_precision=CSV_DIGITS).encode()
        self._write(file, data)
        return {"file": file, "bytes": len(data), "rows": df.height}

    def _write(self, file: str, data: bytes) -> None:
        path = self.root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
