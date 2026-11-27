"""Rider-facing names for each route direction, from the schedule (GTFS `direction_id` 0/1 means nothing to riders).

Per route and direction, the first rule that gives a name wins:
1. The destination on the bus, from `trip_headsign`, when one covers at least 80% of the direction's trips
   ("To Downtown Miami"), or two cover 90% ("To School Board or Financial District").
2. The last stop, when one covers 80% ("To Government Center"): loops whose headsign names the loop.
3. The compass direction from first to last stop, when 80% of trips agree and the trips aren't loops
   ("Northbound").
A rule only counts when it tells the route's directions apart. Otherwise the site falls back to "Direction 1"
and "Direction 2". Reviewed names in config.yaml (`direction_names`) take precedence.
"""

from __future__ import annotations

import csv
import io
import math
import re
import zipfile
from collections import Counter, defaultdict

DOMINANT = 0.8
TWO_DESTINATIONS = 0.9
LOOP_M = 400  # first and last stop closer than this: a loop, with no compass direction
KEEP_UPPER = {
    *("N", "S", "E", "W", "NE", "NW", "SE", "SW"),
    *("FIU", "MIA", "MDC", "MLK", "UM", "US", "FL", "FPL", "TD", "II", "III"),
}
MAX_LABEL = 48  # longer two-destination names don't fit a table cell or a chart label
BOUND_WORD = re.compile(r"^(NORTH|SOUTH|EAST|WEST)BOUND\s+", re.IGNORECASE)
STOP_SUFFIX = re.compile(r"\s+(METROMOVER\b.*|STATION RAIL\b.*|STAT\.RAIL\b.*|METRORAIL\b.*)$")


def _rows(z: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    if name not in z.namelist():
        return []
    return list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig")))


def _word(w: str) -> str:
    lead = len(w) - len(w.lstrip("(\"'#@"))
    head, w = w[:lead], w[lead:]
    if w.upper().rstrip(").,") in KEEP_UPPER or ("&" in w and len(w) <= 4):  # NW, FIU, P&R
        return head + w.upper()
    if w[:1].isdigit():
        return head + _number(w.lower())
    return head + w[:1].upper() + w[1:].lower()


def _number(w: str) -> str:
    """'37th' and '2nd' stay ordinals; '84st' (a street squeezed onto its number) becomes '84 St'."""
    m = re.fullmatch(r"(\d+)(st|nd|rd|th|av|ave)", w)
    if not m:
        return w
    n, suffix = int(m[1]), m[2]
    ordinal = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return w if suffix == ordinal else f"{m[1]} {suffix.capitalize()}"


def title(s: str) -> str:
    """'M. GARDENS NW 207 ST' -> 'M. Gardens NW 207 St'; parts split by '/' and '-' are cased separately."""
    return " ".join("/".join("-".join(_word(p) for p in seg.split("-")) for seg in w.split("/")) for w in s.split())


def destination(headsign: str, short_name: str) -> str:
    """The headsign without the route prefix ('27A - ') or a 'VIA ...' tail."""
    h = re.sub(rf"^\s*{re.escape(short_name)}\w*\s*-?\s*", "", headsign.strip(), flags=re.IGNORECASE)
    if " - " in h and len(h.split(" - ")[0].split()) <= 3:
        h = h.split(" - ", 1)[1]  # a service brand before the destination: "MAX - RICHMOND DR STATION"
    h = re.split(r"\s+VIA\s+", h, flags=re.IGNORECASE)[0]
    return title(BOUND_WORD.sub("", h.strip()))


def stop_label(name: str) -> str:
    return title(STOP_SUFFIX.sub("", name.strip()))


def _bound(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[str, float]:
    dy = lat2 - lat1
    dx = (lon2 - lon1) * math.cos(math.radians(lat1))
    deg = math.degrees(math.atan2(dx, dy)) % 360
    return ("Northbound", "Eastbound", "Southbound", "Westbound")[int(((deg + 45) % 360) // 90)], math.hypot(
        dx, dy
    ) * 111_000


def _top(c: Counter) -> list[tuple[str, int]]:
    return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))  # ties broken by name: same input, same output


def _by_destination(c: Counter) -> str | None:
    total, top = sum(c.values()), _top(c)
    if top and top[0][0] and top[0][1] >= DOMINANT * total:
        return f"To {top[0][0]}"
    if len(top) >= 2 and top[0][0] and top[1][0] and top[0][1] + top[1][1] >= TWO_DESTINATIONS * total:
        label = f"To {top[0][0]} or {top[1][0]}"
        return label if len(label) <= MAX_LABEL else None
    return None


def _by_bound(c: Counter) -> str | None:
    total = sum(c.values())
    return next((w for w, n in _top(c) if w != "loop" and n >= DOMINANT * total), None)


def _distinct(labels: dict[str, str | None]) -> bool:
    values = list(labels.values())
    return all(values) and len(set(values)) == len(values)


def direction_names(z: zipfile.ZipFile) -> dict[str, dict[str, str]]:
    """route_short_name -> {direction_id: name}, for routes where some rule tells the directions apart."""
    routes = {r["route_id"]: r["route_short_name"].strip() for r in _rows(z, "routes.txt")}
    stops = {r["stop_id"]: r for r in _rows(z, "stops.txt")}
    first: dict[str, tuple[int, str]] = {}
    last: dict[str, tuple[int, str]] = {}
    for r in _rows(z, "stop_times.txt"):
        seq, stop = int(r["stop_sequence"]), r["stop_id"]
        t = r["trip_id"]
        if t not in first or seq < first[t][0]:
            first[t] = (seq, stop)
        if t not in last or seq > last[t][0]:
            last[t] = (seq, stop)

    dest: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    end: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    bound: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for t in _rows(z, "trips.txt"):
        short, d, trip = routes.get(t["route_id"]), (t.get("direction_id") or "").strip(), t["trip_id"]
        if not short or d not in ("0", "1"):
            continue
        dest[short][d][destination(t.get("trip_headsign") or "", short)] += 1
        a, b = stops.get(first.get(trip, (0, ""))[1]), stops.get(last.get(trip, (0, ""))[1])
        if b:
            end[short][d][stop_label(b.get("stop_name", ""))] += 1
        if a and b:
            way, meters = _bound(*(float(x) for x in (a["stop_lat"], a["stop_lon"], b["stop_lat"], b["stop_lon"])))
            bound[short][d]["loop" if meters < LOOP_M else way] += 1

    out: dict[str, dict[str, str]] = {}
    for short, by_dir in sorted(dest.items()):
        dirs = sorted(by_dir)
        if len(dirs) < 2:
            continue  # one direction: nothing to tell apart
        by_rule = [
            {d: _by_destination(dest[short][d]) for d in dirs},
            {d: _by_destination(Counter({k: v for k, v in end[short][d].items() if k})) for d in dirs},
            {d: _by_bound(bound[short][d]) for d in dirs},
        ]
        # Each direction takes its best name; if those don't tell the directions apart, one rule for all.
        best = {d: next((r[d] for r in by_rule if r[d]), None) for d in dirs}
        labels = next((c for c in (best, *by_rule) if _distinct(c)), None)
        if labels:
            out[short] = dict(labels)
    return out
