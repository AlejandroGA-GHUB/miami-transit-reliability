"""Route-shape geometry: positions to distance along the shape (docs/methodology.md §4).

Coordinates are projected onto a local plane (equirectangular around the shape's first point). Across a
county-sized area the distortion is far below GPS error.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

EARTH_RADIUS_M = 6_371_000.0


@dataclass(frozen=True)
class ShapeLine:
    lat0: float
    lon0: float
    x: np.ndarray  # vertex coordinates, meters
    y: np.ndarray
    cum: np.ndarray  # meters along the shape at each vertex
    agency: np.ndarray | None  # the feed's shape_dist_traveled at each vertex, when complete and non-decreasing

    @classmethod
    def from_points(cls, lat: np.ndarray, lon: np.ndarray, agency_dist: np.ndarray | None = None) -> ShapeLine:
        lat, lon = np.asarray(lat, dtype=float), np.asarray(lon, dtype=float)
        if len(lat) < 2:
            raise ValueError("a shape needs at least two points")
        lat0, lon0 = float(lat[0]), float(lon[0])
        x, y = _xy(lat, lon, lat0, lon0)
        cum = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
        agency = None
        if agency_dist is not None:
            a = np.asarray(agency_dist, dtype=float)
            if not np.isnan(a).any() and (np.diff(a) >= 0).all() and a[-1] > a[0]:
                agency = a
        return cls(lat0, lon0, x, y, cum, agency)

    @property
    def length_m(self) -> float:
        return float(self.cum[-1])

    def project(self, lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Distance along the shape and distance off it, for every point against every segment: (n, segments)."""
        px, py = _xy(np.asarray(lat, dtype=float), np.asarray(lon, dtype=float), self.lat0, self.lon0)
        ax, ay = self.x[:-1], self.y[:-1]
        dx, dy = np.diff(self.x), np.diff(self.y)
        seg2 = dx * dx + dy * dy
        rx, ry = px[:, None] - ax[None, :], py[:, None] - ay[None, :]
        with np.errstate(invalid="ignore", divide="ignore"):
            t = np.where(seg2 > 0, (rx * dx + ry * dy) / seg2, 0.0)
        t = np.clip(t, 0.0, 1.0)
        off = np.hypot(rx - t * dx, ry - t * dy)
        along = self.cum[:-1][None, :] + t * np.sqrt(seg2)[None, :]
        return along, off

    def agency_to_m(self, d: np.ndarray) -> np.ndarray:
        assert self.agency is not None
        return np.interp(d, self.agency, self.cum)


def _xy(lat: np.ndarray, lon: np.ndarray, lat0: float, lon0: float) -> tuple[np.ndarray, np.ndarray]:
    k = math.pi / 180 * EARTH_RADIUS_M
    return (lon - lon0) * k * math.cos(math.radians(lat0)), (lat - lat0) * k


def stop_distances(line: ShapeLine, lat: np.ndarray, lon: np.ndarray, agency_dist: np.ndarray) -> np.ndarray:
    """Meters along the shape for each stop of a trip, in stop order.

    Uses the feed's shape_dist_traveled when the shape and every stop have it (a blank first stop means the
    start of the shape). Otherwise projects each stop onto the shape, never behind the previous stop, which
    keeps loops and out-and-back shapes in order.
    """
    d = np.asarray(agency_dist, dtype=float).copy()
    if len(d) and np.isnan(d[0]) and line.agency is not None:
        d[0] = line.agency[0]
    if line.agency is not None and len(d) and not np.isnan(d).any() and (np.diff(d) >= 0).all():
        return np.clip(line.agency_to_m(d), 0.0, line.length_m)
    along, off = line.project(lat, lon)
    out = np.empty(len(lat))
    prev = 0.0
    for i in range(len(lat)):
        ahead = along[i] >= prev - 1.0
        cand = np.where(ahead, off[i], np.inf)
        j = int(np.argmin(cand)) if np.isfinite(cand).any() else int(np.argmin(off[i]))
        prev = out[i] = max(float(along[i, j]), prev)
    return out
