"""Rider-facing direction names from the schedule."""

import io
import zipfile

from gtfs_fixture import gtfs_zip

from transit_pipeline.config import load_direction_names
from transit_pipeline.directions import destination, direction_names, title

STOPS = (
    "stop_id,stop_name,stop_lat,stop_lon\n"
    "S,SOUTH END,25.70,-80.20\n"
    "N,NORTH END,25.80,-80.20\n"
    "N2,NORTH TWO,25.81,-80.21\n"
    "N3,NORTH THREE,25.82,-80.19\n"
    "S2,SOUTH TWO,25.69,-80.21\n"
    "S3,SOUTH THREE,25.68,-80.19\n"
    "G,GOVERNMENT CENTER METROMOVER STATION,25.774,-80.195\n"
    "B,BAYFRONT PARK METROMOVER STATION,25.774,-80.188\n"
    "X,ALMOST GOVERNMENT CENTER,25.7745,-80.1955\n"
)


def _zip(trips: list[tuple[str, str, str, str, str]]) -> zipfile.ZipFile:
    """trips: (route, trip_id, direction_id, headsign, 'from>to' stop ids)."""
    trip_rows = "".join(f"{r},WK,{t},{d},{h}\n" for r, t, d, h, _ in trips)
    stop_rows = ""
    for _, t, _, _, path in trips:
        a, b = path.split(">")
        stop_rows += f"{t},06:00:00,06:00:00,{a},1,1\n{t},06:30:00,06:30:00,{b},2,1\n"
    files = {
        "routes.txt": "route_id,route_short_name,route_long_name,route_type\nR1,1,One,3\nR2,2,Two,3\nM,MMI,Loop,0\n",
        "trips.txt": "route_id,service_id,trip_id,direction_id,trip_headsign\n" + trip_rows,
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence,timepoint\n" + stop_rows,
        "stops.txt": STOPS,
    }
    return zipfile.ZipFile(io.BytesIO(gtfs_zip(files)))


def test_names_come_from_headsigns_then_last_stops_then_compass() -> None:
    trips = [
        # Route 1: one destination per direction, with route prefixes and branch letters.
        *((("R1", f"a{i}", "0", "1 - DOWNTOWN MIAMI", "N>S")) for i in range(5)),
        *((("R1", f"b{i}", "1", "1A - M. GARDENS NW 207 ST VIA 37 AVE", "S>N")) for i in range(5)),
        # Route 2: the same headsign both ways and no main last stop, so the compass decides.
        *((("R2", f"c{i}", "0", "TROLLEY", f"S>{e}")) for i, e in enumerate(["N", "N", "N2", "N2", "N3", "N3"])),
        *((("R2", f"d{i}", "1", "TROLLEY", f"N>{e}")) for i, e in enumerate(["S", "S", "S2", "S2", "S3", "S3"])),
        # MMI: a loop named after itself; its last stops tell the halves apart.
        *((("M", f"e{i}", "0", "INNER LOOP", "B>G")) for i in range(5)),
        *((("M", f"f{i}", "1", "INNER LOOP", "G>B")) for i in range(5)),
    ]
    names = direction_names(_zip(trips))
    assert names["1"] == {"0": "To Downtown Miami", "1": "To M. Gardens NW 207 St"}
    assert names["2"] == {"0": "Northbound", "1": "Southbound"}
    assert names["MMI"] == {"0": "To Government Center", "1": "To Bayfront Park"}


def test_two_destinations_and_unnameable_routes() -> None:
    trips = [
        *((("R1", f"a{i}", "0", "1 - SCHOOL BOARD", "S>N")) for i in range(5)),
        *((("R1", f"b{i}", "0", "1 - FINANCIAL DISTRICT", "S>N")) for i in range(5)),
        *((("R1", f"c{i}", "1", "1 - DOWNTOWN", "N>S")) for i in range(5)),
        # Route 2: short loops both ways with one headsign and the same last stop: nothing tells them apart.
        *((("R2", f"d{i}", "0", "LOOP", "G>X")) for i in range(5)),
        *((("R2", f"e{i}", "1", "LOOP", "G>X")) for i in range(5)),
    ]
    names = direction_names(_zip(trips))
    assert names["1"] == {"0": "To Financial District or School Board", "1": "To Downtown"}
    assert "2" not in names  # the site shows "Direction 1" and "Direction 2"


def test_text_cleanup() -> None:
    assert title("NE 84ST/2 AV") == "NE 84 St/2 Av"
    assert title("NW 2ND TERR @ NW 37TH AVE") == "NW 2nd Terr @ NW 37th Ave"
    assert title("FL CITY SW 344 ST P&R") == "FL City SW 344 St P&R"
    assert title("MIAMI INTL MALL (TD BANK)") == "Miami Intl Mall (TD Bank)"
    assert destination("287 MAX - RICHMOND DR STATION", "287") == "Richmond Dr Station"
    assert destination("104 WESTBOUND WEST KENDALL PARK & RIDE", "104") == "West Kendall Park & Ride"
    assert destination("150 MIAMI BEACH", "150") == "Miami Beach"


def test_reviewed_names_in_config() -> None:
    reviewed = load_direction_names()
    assert set(reviewed["2600"]) == {"0", "1"}  # Metrorail: the schedule's headsigns mix branches
