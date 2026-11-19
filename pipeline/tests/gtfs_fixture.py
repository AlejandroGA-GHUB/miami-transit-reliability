"""A tiny hand-built GTFS feed with known answers."""

import io
import zipfile

FILES = {
    "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\nT,Test Transit,https://x.test,America/New_York\n",
    "routes.txt": "route_id,route_short_name,route_long_name,route_type\nR1,1,One,3\nR2,2,Two,3\n",
    # WK runs Mon-Fri in November 2026; WE runs Sat-Sun.
    "calendar.txt": (
        "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        "WK,1,1,1,1,1,0,0,20261101,20261130\n"
        "WE,0,0,0,0,0,1,1,20261101,20261130\n"
    ),
    # Thanksgiving (Thu 2026-11-26): weekday service removed, weekend service added.
    "calendar_dates.txt": "service_id,date,exception_type\nWK,20261126,2\nWE,20261126,1\n",
    "trips.txt": (
        "route_id,service_id,trip_id,direction_id,shape_id\n"
        "R1,WK,T1,0,S1\n"
        "R1,WK,T2,1,S1\n"
        "R2,WK,T3,0,S2\n"
        "R2,WE,T4,0,S2\n"
    ),
    # T2 runs past midnight; T1 has an untimed middle stop; columns include extras we ignore.
    "stop_times.txt": (
        "trip_id,arrival_time,departure_time,stop_id,stop_sequence,timepoint\n"
        "T1,06:00:00,06:00:00,A,1,1\n"
        "T1,,,B,2,0\n"
        "T1,06:30:00,06:31:00,C,3,1\n"
        "T2,24:50:00,24:50:00,C,1,1\n"
        "T2,25:10:00,25:10:00,A,2,1\n"
        "T3, 7:00:00, 7:00:00,A,1,1\n"
        "T3,07:20:00,07:20:00,D,2,1\n"
        "T4,09:00:00,09:00:00,A,1,1\n"
        "T4,09:15:00,09:15:00,D,2,1\n"
    ),
}


def gtfs_zip(files: dict[str, str] | None = None) -> bytes:
    """A zip with fixed entry metadata, so the same files give the same bytes (and SHA-256) at any time and on
    any OS: ZipInfo otherwise records the current time and the creating system (0 on Windows, 3 on Unix)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in (files or FILES).items():
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o644 << 16
            z.writestr(info, text)
    return buf.getvalue()
