"""Command-line entry point: `transit-pipeline <command>`."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime, timedelta

from .archive import DEFAULT_LEVEL
from .compact import FEEDS, compact_day, pending_days
from .static_gtfs import DEFAULT_STATIC_URL

DEFAULT_AGENCY = "miami"
NOTHING_PUBLISHED = 3  # site-data exit code when processed/ is empty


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


def cmd_dedupe_static(args: argparse.Namespace) -> int:
    from .storage import r2_store_from_env
    from .versions import dedupe_static

    results = dedupe_static(r2_store_from_env(), args.agency, dry_run=args.dry_run)
    if not results:
        print(json.dumps({"status": "nothing-pending"}), flush=True)
    for r in results:
        print(json.dumps(r), flush=True)
    return 0


def cmd_prune(args: argparse.Namespace) -> int:
    from .config import load_retention_days
    from .retention import prune_archives
    from .storage import r2_store_from_env

    keep = args.keep_days if args.keep_days is not None else load_retention_days()
    results = prune_archives(r2_store_from_env(), args.agency, keep, datetime.now(UTC).date(), dry_run=args.dry_run)
    if not results:
        print(json.dumps({"status": "nothing-past-retention", "keep_days": keep}), flush=True)
    for r in results:
        print(json.dumps(r), flush=True)
    return 0


def _et(agency, day: str, hhmmss: str) -> str:
    utc = datetime.strptime(f"{day}{hhmmss}", "%Y-%m-%d%H%M%S").replace(tzinfo=UTC)
    return utc.astimezone(agency.timezone).strftime("%I:%M %p").lstrip("0")


def cmd_coverage(args: argparse.Namespace) -> int:
    from .agencies import get_agency
    from .coverage import day_coverage
    from .storage import r2_store_from_env

    agency = get_agency(args.agency)
    store = r2_store_from_env()
    now = datetime.now(UTC)
    days = args.date or [(now - timedelta(days=1)).strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d")]
    worst = 1.0
    for day in days:
        for feed in agency.feeds:
            c = day_coverage(store, agency, feed, day, now)
            if args.json:
                print(json.dumps(c.to_dict()), flush=True)
                continue
            pct = f"{100 * c.coverage:6.2f}%" if c.coverage is not None else "   n/a "
            avg = f"{c.bytes_avg / 1e3:.0f} KB" if c.bytes_avg else "-"
            print(
                f"{day} UTC  {feed.name:18} {c.captured:4}/{c.expected:<4} {pct}  failed {c.failed:<3}"
                f" missing {len(c.missing_slots):<3} avg {avg:>7}  [{c.source}]"
            )
            for label, slots in (("missing", c.missing_slots), ("failed", c.failed_slots)):
                if slots:
                    shown = ", ".join(_et(agency, day, s) for s in slots[:20])
                    more = f" (+{len(slots) - 20} more)" if len(slots) > 20 else ""
                    print(f"    {label} ({agency.timezone.key}): {shown}{more}")
            if c.coverage is not None:
                worst = min(worst, c.coverage)
    if args.min_coverage is not None and worst < args.min_coverage:
        return 2
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from datetime import date as date_cls
    from pathlib import Path

    from .agencies import get_agency
    from .config import load_thresholds
    from .run import DataNotFinal, process_service_date, utcnow, write_outputs
    from .storage import r2_store_from_env

    agency = get_agency(args.agency)
    store = r2_store_from_env()
    thresholds = load_thresholds(Path(args.config) if args.config else None)
    failures = 0
    for d in args.date:
        try:
            out = process_service_date(
                store, agency, date_cls.fromisoformat(d), thresholds, utcnow(), allow_partial=args.allow_partial
            )
        except (DataNotFinal, LookupError) as e:
            failures += 1
            print(json.dumps({"service_date": d, "status": "skipped", "reason": str(e)}), flush=True)
            continue
        hashes = write_outputs(out, Path(args.out))
        system = out.metrics.filter(out.metrics["route_id"] == "ALL").row(0, named=True)
        print(
            json.dumps(
                {
                    "service_date": d,
                    "final": out.meta["final"],
                    "schedule": out.meta["schedule"]["key"],
                    "status_counts": out.meta["status_counts"],
                    "system": {k: system[k] for k in ("scheduled", "judged", "unobserved_rate", "judged_share")},
                    "modes": {
                        r["route_id"]: {"judged": r["judged"], "unobserved_rate": r["unobserved_rate"]}
                        for r in out.metrics.filter(out.metrics["route_id"].str.starts_with("ALL_")).iter_rows(
                            named=True
                        )
                    },
                    "unmatched_trip_ids": out.meta["unmatched_trip_ids"],
                    "routes_needing_review": out.meta["routes_needing_review"],
                    "outputs": hashes,
                },
                default=str,
            ),
            flush=True,
        )
    return 1 if failures else 0


def cmd_daily(args: argparse.Namespace) -> int:
    from datetime import date as date_cls
    from pathlib import Path

    from .agencies import get_agency
    from .config import load_daily_settings, load_thresholds
    from .daily import run_daily
    from .run import utcnow
    from .storage import r2_store_from_env

    if not args.no_publish and not os.environ.get("GITHUB_ACTIONS") and not args.allow_local_publish:
        # Floating-point results differ slightly by platform, so published days come only from the workflow's
        # pinned Linux environment (constraints.txt). Re-publish by dispatching the Daily pipeline workflow.
        print(
            "refusing to publish outside GitHub Actions: use --no-publish, or dispatch the Daily pipeline workflow "
            "(--allow-local-publish overrides, e.g. during a GitHub outage)",
            file=sys.stderr,
        )
        return 2
    config = Path(args.config) if args.config else None
    results = run_daily(
        r2_store_from_env(),
        get_agency(args.agency),
        load_thresholds(config),
        load_daily_settings(config),
        utcnow(),
        dates=[date_cls.fromisoformat(d) for d in args.date] if args.date else None,
        publish=not args.no_publish,
        out_dir=Path(args.out) if args.out else None,
    )
    for r in results:
        print(json.dumps(r, default=str), flush=True)
    return 1 if any(r["status"] in ("error", "check-failed") for r in results) else 0


def cmd_remove_route(args: argparse.Namespace) -> int:
    from pathlib import Path

    from .agencies import get_agency
    from .config import load_daily_settings, load_thresholds
    from .remove_route import remove_route
    from .storage import r2_store_from_env

    if not args.no_publish and not os.environ.get("GITHUB_ACTIONS"):
        print(
            "refusing to publish outside GitHub Actions: use --no-publish, or the Remove route workflow",
            file=sys.stderr,
        )
        return 2
    config = Path(args.config) if args.config else None
    results = remove_route(
        r2_store_from_env(),
        get_agency(args.agency),
        load_thresholds(config),
        load_daily_settings(config),
        args.route,
        args.reason,
        publish=not args.no_publish,
        out_dir=Path(args.out) if args.out else None,
    )
    for r in results:
        print(json.dumps(r, default=str), flush=True)
    return 1 if any(r["status"] == "error" for r in results) else 0


def cmd_site_data(args: argparse.Namespace) -> int:
    from pathlib import Path

    from .agencies import get_agency
    from .downloads import DownloadFiles
    from .site_data import build_site_data, load_processed, write_site_data
    from .storage import DirStore, r2_store_from_env

    agency = get_agency(args.agency)
    store = DirStore(args.from_dir, strip="processed/") if args.from_dir else r2_store_from_env()
    downloads = DownloadFiles(Path(args.out), agency.key)
    try:
        processed = load_processed(store, agency.key, keep=downloads.keep)
    except LookupError as e:  # nothing published yet: a distinct exit code lets the deploy skip, not fail
        print(json.dumps({"status": "nothing-published", "reason": str(e)}), flush=True)
        return NOTHING_PUBLISHED
    files = {**build_site_data(processed, agency.timezone), "downloads.json": downloads.finish(processed)}
    sizes = write_site_data(files, Path(args.out), agency.key)
    print(
        json.dumps(
            {
                "dates": len(processed.dates),
                "latest_date": processed.dates[-1],
                "files": len(sizes),
                "bytes": sum(sizes.values()),
                "download_bytes": sum(f["bytes"] for d in downloads.days.values() for f in d.values()),
                "largest": dict(sorted(sizes.items(), key=lambda kv: -kv[1])[:5]),
            }
        ),
        flush=True,
    )
    return 0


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

    p = sub.add_parser("run", help="process service dates: schedule, matching, trip statuses, metrics")
    p.add_argument("--date", action="append", required=True, help="service date YYYY-MM-DD (repeatable)")
    p.add_argument("--out", default="out", help="output directory (default: ./out)")
    p.add_argument("--config", help="thresholds YAML (default: pipeline/config.yaml)")
    p.add_argument("--allow-partial", action="store_true", help="run even if the day's real-time data isn't final")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("daily", help="process, check and publish every unpublished service date to R2")
    p.add_argument("--date", action="append", help="service date YYYY-MM-DD (repeatable; re-publishes it)")
    p.add_argument("--no-publish", action="store_true", help="process and check only; write nothing to R2")
    p.add_argument("--out", help="also write the outputs to this local directory")
    p.add_argument("--config", help="config YAML (default: pipeline/config.yaml)")
    p.add_argument(
        "--allow-local-publish", action="store_true", help="publish from outside GitHub Actions (emergencies only)"
    )
    p.set_defaults(func=cmd_daily)

    p = sub.add_parser("remove-route", help="leave a route out of every published date (no raw data needed)")
    p.add_argument("--route", required=True, help="route short name, already in scope.not_in_realtime_feed")
    p.add_argument("--reason", required=True, help="recorded in each changed date's run record")
    p.add_argument("--no-publish", action="store_true", help="recalculate only; write nothing to R2")
    p.add_argument("--out", help="also write the changed files to this local directory")
    p.add_argument("--config", help="config YAML (default: pipeline/config.yaml)")
    p.set_defaults(func=cmd_remove_route)

    p = sub.add_parser("site-data", help="build the dashboard JSON and downloads from the published outputs")
    p.add_argument("--out", required=True, help="output directory (files go under OUT/{agency}/)")
    p.add_argument("--from-dir", help="read a local `daily --out` / `run --out` folder instead of R2")
    p.set_defaults(func=cmd_site_data)

    p = sub.add_parser("coverage", help="report captured/failed/missing collector slots per UTC day")
    p.add_argument("--date", action="append", help="UTC day YYYY-MM-DD (repeatable); default: yesterday and today")
    p.add_argument("--json", action="store_true", help="one JSON object per feed and day")
    p.add_argument("--min-coverage", type=float, help="exit with status 2 if any feed/day is below this fraction")
    p.set_defaults(func=cmd_coverage)

    p = sub.add_parser("archive-static", help="store the static GTFS zip in R2 if it changed")
    p.add_argument("--url", default=DEFAULT_STATIC_URL)
    p.set_defaults(func=cmd_archive_static)

    p = sub.add_parser("prune", help="delete raw archives past retention once their service dates are processed")
    p.add_argument("--keep-days", type=int, help="default: retention.raw_archive_days in config.yaml")
    p.add_argument("--dry-run", action="store_true", help="report what would be deleted")
    p.set_defaults(func=cmd_prune)

    p = sub.add_parser("dedupe-static", help="move downloaded GTFS zips to one copy per SHA-256 and index them")
    p.add_argument("--dry-run", action="store_true", help="report what would happen without writing")
    p.set_defaults(func=cmd_dedupe_static)

    args = parser.parse_args(argv)
    _load_env_file(args.env_file)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
