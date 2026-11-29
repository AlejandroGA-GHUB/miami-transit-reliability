# Miami Transit Record

*An independent daily record of Miami-Dade transit service.*

An open-source project that records Miami-Dade Transit's real-time vehicle data around the clock and compares it with the published schedule. It measures, per route and per day:

- **Unobserved trips** ("ghost buses"): scheduled trips that never appear in the real-time feed
- **On-time performance** at timepoints and stops
- **Headway reliability** on frequent routes (gaps, bunching, excess wait)
- **Feed health:** how complete and consistent the real-time data is

> **Status:** collecting since 2026-11-17 and processing every night; the dashboard is deployed at [miamitransitrecord.com](https://miamitransitrecord.com) but unlisted while the first weeks of data are checked. No figures are published yet. Every figure this project publishes comes from measured runs and shows its data coverage.

> **Independence:** not affiliated with Miami-Dade County, DTPW or Swiftly.

## Architecture

```mermaid
flowchart LR
  feed["Swiftly GTFS-RT<br/>vehicle positions, trip updates"] -->|every 20 s| worker
  gtfs["County GTFS schedule"] -->|daily| worker
  subgraph cf["Cloudflare free tier"]
    worker["collector/<br/>Worker (cron)"] -->|raw snapshots| r2[("R2 bucket")]
    pages["site/<br/>Pages"]
  end
  worker -->|8 AM ET: start| gha
  subgraph gha["GitHub Actions (nightly)"]
    compact["compact.yml<br/>raw → daily archives"] --> daily["daily-pipeline.yml<br/>process, check, publish"] --> deploy["deploy-site.yml<br/>site data + build"]
  end
  r2 <--> compact
  r2 <--> daily
  r2 --> deploy
  deploy --> pages
```

| Part | Tech | Role |
|---|---|---|
| `collector/` | TypeScript, Cloudflare Worker + R2 | Saves GTFS-RT snapshots unchanged (vehicle positions every 20 seconds, trip updates every 5 minutes), archives the static schedule daily, checks R2 usage hourly, and starts the nightly chain |
| `pipeline/` | Python (Polars, NumPy) | Per service day, reproducible: schedule version selection, trip matching, stop-time estimates, metrics, checks, Parquet output |
| `site/` | React + Vite, Cloudflare Pages | Static dashboard built from the published data each night |
| `docs/` | Markdown | [Methodology](docs/methodology.md), [decisions](docs/decisions.md), [data dictionary](docs/data-dictionary.md) |

Everything runs on free tiers (Cloudflare Workers, R2 and Pages; GitHub Actions). Raw snapshots are kept for 60 days as compressed daily archives; processed tables are kept indefinitely.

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

## How the numbers are made

[`docs/methodology.md`](docs/methodology.md) has the exact rules and thresholds; [`docs/data-dictionary.md`](docs/data-dictionary.md) describes every published column; [`docs/decisions.md`](docs/decisions.md) explains why the rules are what they are and what was corrected along the way. In short: a trip is *observed* when the feed shows it making progress, *canceled* when the feed says so, and *unobserved* otherwise. Unobserved means it didn't appear in the public feed, which isn't proof it didn't run. Stop times are estimated from positions about 20 seconds apart, and their accuracy is checked daily against the vehicles' own reports (not independent field observations).

## Credits

The unobserved-trip method follows [Chi Hack Night's Ghost Buses](https://github.com/chihacknight/chn-ghost-buses) project.

## License

Code: [MIT](LICENSE). The license for derived data will be set before data is published.
