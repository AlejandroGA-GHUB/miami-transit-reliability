# Miami Transit Reliability Tracker *(working name)*

An open-source project that records Miami-Dade Transit's real-time vehicle data around the clock and compares it with the published schedule. It measures, per route and per day:

- **Unobserved trips** ("ghost buses"): scheduled trips that never appear in the real-time feed
- **On-time performance** at timepoints and stops
- **Headway reliability** on frequent routes (gaps, bunching, excess wait)
- **Feed health:** how complete and consistent the real-time data is

> **Status:** early development. No published numbers yet. Every figure this project publishes will come from measured runs and will show its data coverage.

> **Independence:** not affiliated with Miami-Dade County, DTPW or Swiftly.

## Architecture

| Part | Tech | Role |
|---|---|---|
| `collector/` | TypeScript, Cloudflare Worker + R2 | Fetches GTFS-RT snapshots every minute and stores them unchanged |
| `pipeline/` | Python (DuckDB, Polars) | Daily, idempotent processing: schedule matching, metrics, Parquet output |
| `site/` | React + Vite, Cloudflare Pages | Static dashboard and open data downloads |
| `docs/` | Markdown | Spec, methodology, data dictionary, accuracy report |

See [`docs/spec.md`](docs/spec.md) for the full design.

## Development

Pipeline:

```sh
cd pipeline
python -m venv .venv && . .venv/Scripts/activate   # Windows Git Bash; use .venv/bin/activate elsewhere
pip install -e ".[dev]"
pytest
```

Compact finished days of raw snapshots in R2 (needs the `R2_*` variables in `.env`):

```sh
cd pipeline
transit-pipeline --env-file ../.env compact --dry-run   # report sizes only
transit-pipeline --env-file ../.env compact             # archive + verify + delete raw
transit-pipeline --env-file ../.env coverage            # captured/failed/missing snapshots per day
transit-pipeline --env-file ../.env archive-static      # store the static GTFS if it changed
```

Dashboard (React + Vite). It reads the JSON from `transit-pipeline site-data`; for local work, build that into `site/public/data/` (gitignored):

```sh
cd pipeline && transit-pipeline --env-file ../.env site-data --out ../site/public/data   # from R2
cd ../site && npm install
npm run dev        # local server
npm test           # page tests on the golden fixture (+ a smoke test on public/data when present)
npm run build      # static build in site/dist
```

Nightly in GitHub Actions: `compact.yml` (raw snapshots to daily archives), then `daily-pipeline.yml` (process, check and publish each finished service date to R2, apply retention), then `deploy-site.yml` (build the site data and deploy to Cloudflare Pages).

Check the live feeds (needs `SWIFTLY_API_KEY` in `.env`; makes 2 API requests):

```sh
node --env-file=.env scripts/probe-feeds.mjs
```

## Credits

The unobserved-trip method follows [Chi Hack Night's Ghost Buses](https://github.com/chihacknight/chn-ghost-buses) project.

## License

Code: [MIT](LICENSE). The license for derived data will be set before data is published.
