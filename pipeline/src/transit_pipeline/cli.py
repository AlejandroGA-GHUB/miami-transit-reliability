"""Command-line entry point: `transit-pipeline <command>`."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime

from .archive import DEFAULT_LEVEL
from .compact import FEEDS, compact_day, pending_days
from .static_gtfs import DEFAULT_STATIC_URL

DEFAULT_AGENCY = "miami"


def _load_env_file(path: str | None) -> None:
    if path:
        from dotenv import load_dotenv

        if not load_dotenv(path, override=False):
            raise SystemExit(f"env file not found or empty: {path}")


def cmd_compact(args: argparse.Namespace) -> int:
    from .storage import r2_store_from_env

    store = r2_store_from_env()
    now = datetime.now(UTC)
    feeds = [args.feed] if args.feed else list(FEEDS)
    failures = 0
    for feed in feeds:
        days = args.date or pending_days(store, args.agency, feed, now)
        if not days:
            print(json.dumps({"feed": feed, "status": "nothing-pending", "checked_at": now.isoformat()}), flush=True)
        for day in days:
            try:
                r = compact_day(store, args.agency, feed, day, now, dry_run=args.dry_run, level=args.level)
                print(json.dumps(r.to_dict()), flush=True)
            except Exception as e:  # report and continue with other days
                failures += 1
                print(json.dumps({"feed": feed, "day": day, "status": "error", "error": str(e)}), flush=True)
    return 1 if failures else 0


def cmd_archive_static(args: argparse.Namespace) -> int:
    from .static_gtfs import archive_static, utcnow
    from .storage import r2_store_from_env

    result = archive_static(r2_store_from_env(), args.agency, args.url, utcnow())
    print(json.dumps(result), flush=True)
    return 1 if result["outcome"] == "error" else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="transit-pipeline")
    parser.add_argument("--env-file", help="load credentials from this .env file (values are never printed)")
    parser.add_argument("--agency", default=DEFAULT_AGENCY)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("compact", help="archive finished UTC days of raw snapshots and delete the raw files")
    p.add_argument("--date", action="append", help="UTC day YYYY-MM-DD (repeatable); default: all pending days")
    p.add_argument("--feed", choices=FEEDS)
    p.add_argument("--dry-run", action="store_true", help="build archives and report sizes without writing")
    p.add_argument("--level", type=int, default=DEFAULT_LEVEL, help="zstd level")
    p.set_defaults(func=cmd_compact)

    p = sub.add_parser("archive-static", help="store the static GTFS zip in R2 if it changed")
    p.add_argument("--url", default=DEFAULT_STATIC_URL)
    p.set_defaults(func=cmd_archive_static)

    args = parser.parse_args(argv)
    _load_env_file(args.env_file)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
