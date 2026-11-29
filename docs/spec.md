# Miami Transit Record: project spec

> **Status:** Planned. Spec written 2026-11-15. Not started.
> **Name:** Miami Transit Record (chosen 2026-11-20, see §17). Use no county logos or branding.
> **Handoff note:** This file is the complete brief for a new Claude Code session. Read all of it before writing code. Facts marked **[VERIFY]** came from research but haven't been confirmed against the live system.

---

## 0. Summary

**What:** An open-source, public service that records Miami-Dade Transit's real-time vehicle data around the clock and compares it with the published schedule. It measures, per route and per day:
1. **Unobserved trips** ("ghost buses"): scheduled trips that never appeared in the real-time data.
2. **On-time performance** at timepoints and stops.
3. **Headway reliability** on frequent routes (every 15 minutes or better): gaps, bunching, excess wait.
4. **Feed health:** how complete and correct the county's own data is.

Results are published as a static dashboard and open downloadable datasets, with the methodology documented in full.

**Why it matters:** The 2025–26 "Better Bus Network" redesign brought rider complaints about unpredictable service and overcrowding. The county acknowledges ghost buses but publishes no route-level numbers. Service was also cut in July 2026, which gives natural before/after comparisons (sources in §19).

**Who it's for:** riders, Transit Alliance Miami, local reporters (WLRN, Miami Herald), county commissioners, and anyone checking how the county's service compares with its schedule.

**Cost:** **$0** apart from the already-owned domain `alejandroga.dev`. The only allowed services are Cloudflare's free tier (Workers, R2, Pages) and GitHub's free tier (public repo plus Actions).

**Stack:**
- **Collector:** TypeScript (Cloudflare Worker).
- **Pipeline:** Python (Polars, NumPy, gtfs-realtime-bindings).
- **Frontend:** TypeScript + React (Vite).
- **Data format:** Parquet.

**License:** MIT (or Apache-2.0, user's choice at repo setup). Public GitHub repo under `github.com/AlejandroGA-GHUB`.

---

## 1. Goals and working agreement

**Main goal:** an independent, public record of Miami-Dade transit service that people can rely on:
- a data pipeline that runs every day without attention, owned end to end,
- numbers measured from the county's own published data, never projected,
- accuracy measured and labeled honestly (spec §12.3),
- a public dashboard and open data with real outside users.

**Not a goal:** making money.

**How to work in each session (required):**
- **One phase at a time.** Build one phase or sub-section (§15), test it end to end, then **stop**. Report what changed, how it was tested, and any caveats, and wait for the user to approve the next section. **Claude commits** at meaningful checkpoints (conventional `type(scope): summary` messages, no spam commits, no attribution trailers). **Only the user pushes.**
- **Keep each diff scoped** to that section, plus any docs it makes stale.
- **No browser automation for UI testing.** Don't drive Claude in Chrome to test the dashboard. Test through the CLI, unit tests and the build. List the UI checks the user should do by hand.
- **Measured numbers only.** Published and README numbers must come from real runs. Never invent or project them.
- **Watch local disk.** The user's C: drive was about 88% full (Nov 2026), so keep local caches and sample data small. Bulk data lives in R2, not on the local disk.
- **No paid services, and no "free trial" that turns into charges.**

---

## 2. Background (from research on 2026-11-15)

- **Riders' complaints:** WLRN (Apr 2026) reports unpredictable trips and overcrowding after the Better Bus Network rollout, especially on routes **100** and **77**. The number of frequent routes (every 15 minutes or better) rose from 5 to **19**.
- **The county's position:** it says ghost trips are "carefully monitored," with no public route-level figures.
- **Service cuts:** in July 2026 one route was removed and three were halved in frequency, saving about $2M a year (Miami Today).
- **Ridership:** dropped 2–10% a month from Oct–Dec 2025 (Planetizen, citing the Miami Herald).
- **Data available:**
  - The static schedule (GTFS) is public.
  - Real-time GTFS-RT is provided by **Swiftly** and needs a free API key requested through a form. It covers Miami-Dade buses, Metrorail, Metromover and the Coral Gables Trolley.
  - The county also has its own transit API (`mdcware.miamidade.gov`).
- **Known feed quality issues:** MobilityData's quality report (May 2026) shows errors and warnings in the county's static schedule.

---

## 3. Prior work and what's different

| Project | What it does | Relation to this project |
|---|---|---|
| **Chi Hack Night "Ghost Buses"** (Chicago, open source, `chihacknight/chn-ghost-buses`, launched Nov 2022) | Counts distinct trips seen in real-time data vs. trips scheduled, per route per day. Ran into the "which schedule version applies" problem and used the last version published each day | **Adopt this method for the unobserved-trip metric and credit it** in the README and methodology. Check their repo's license before copying any code. |
| **Transit Alliance Miami "Metrorail Audit"** (2018) | Metrorail delay tracking | Older, rail only. Possible partner or user, so contact them in phase 6 |
| **wayline-miami** (`cscape/wayline-miami`) | Old community tool that produced Miami vehicle-position data | No reliability analysis. Not a competitor |
| Swiftly (the vendor) | Sells analytics to the agency | Not public |

**What's different here:**
- Miami-specific, and ongoing.
- Analysis after the redesign.
- **Headway and bunching analysis** for frequent routes.
- A public **feed health** report.
- **Accuracy measured against ground-truth rides.**
- Open data downloads.

It doesn't have to be the only project of its kind, just not a generic one.

---

## 4. Scope

**In scope (v1):**
- Miami-Dade bus routes. Metrorail and Metromover only if they're in the same feed and cheap to include; they're secondary.
- The metrics in §5, published daily.
- A public dashboard, methodology page, data downloads and feed health page.
- An accuracy report backed by ground-truth observations.

**Out of scope (v1):**
- Rider trip planning or arrival predictions. This isn't a bus-tracker app.
- Push notifications or user accounts.
- Any AI or machine-learning models. Plain statistics and geometry are enough.
- Paid infrastructure.
- Any branding that implies affiliation with Miami-Dade County, DTPW or Swiftly.

**Possible later (phase 7):** other cities through the feed adapter, a weekly digest or RSS feed, alerts when a route's reliability drops.

---

## 5. Definitions and metrics

All thresholds live in a single config file (`pipeline/config.yaml`) and are listed on the methodology page. **Before finalizing, check MDT's official definitions, e.g. its on-time window, and match them where they're public. [VERIFY]**

**Service date:** the date a trip belongs to in GTFS terms. Trips can run past midnight: a time of `25:10:00` belongs to the previous service date. Timezone is `America/New_York`, including DST transitions.

**Scheduled trip:** a `trip_id` from the static schedule whose `service_id` is active on the service date (from `calendar.txt` plus exceptions in `calendar_dates.txt`), using the schedule version in effect that day (§10.3).

**Observed trip:** a scheduled trip that appears in the real-time vehicle data with at least `min_obs` position reports (default 3) assigned to its `trip_id` and showing forward progress along the route shape. An alternative match by route, direction and start time, for feeds missing `trip_id`, is a **[VERIFY]**-dependent fallback.

**Canceled trip:** a trip explicitly marked `CANCELED` in trip updates. Reported separately from unobserved trips; a canceled trip that was announced is better than a silent ghost.

**Unobserved-trip rate:** per route and day, `(scheduled − observed − canceled) / scheduled`. **Call it "unobserved," not "didn't run."** A bus with a broken GPS unit looks the same (see §12).

**Coverage (confidence):** the share of the service day's minutes for which the collector has a valid snapshot (§9.4), and the share of the agency's active vehicles that report positions. **Every metric is shown with its coverage**, and days below `min_coverage` (default 90%) are flagged or greyed out.

**On-time performance:** estimated arrival at timepoints (or at every stop, configurable), compared with the scheduled arrival. Default window: **1 minute early to 5 minutes late** (a common US convention; configurable).

**Headway metrics (frequent routes only):**
- **Headway:** the time between consecutive vehicles on the same route and direction at the same stop.
- **Excess wait time:** actual average wait minus scheduled average wait, using the standard formula wait = Σh² / (2·Σh).
- **Bunching:** headway < `bunch_ratio` × scheduled headway (default 0.25).
- **Gap:** headway > `gap_ratio` × scheduled headway (default 2.0).

**Feed health:**
- How often the feed was available, and how fresh it was (feed header timestamp vs. fetch time).
- The share of vehicles without a `trip_id`.
- `trip_id`s that don't match the schedule.
- Impossible jumps in position.
- Static schedule validator findings.

---

## 6. Data sources

| Source | Access | Details |
|---|---|---|
| Static GTFS | Public, no key | `https://www.miamidade.gov/transit/googletransit/current/google_transit.zip`, from the county's [open data page](https://www.miamidade.gov/global/transportation/open-data-feeds.page) |
| GTFS-RT (Swiftly) | **API key granted** (see §18). Docs: https://realtime-docs.goswift.ly/ | **Confirmed 2026-11-17:** `https://api.goswift.ly/real-time/miami/gtfs-rt-vehicle-positions` and `.../gtfs-rt-trip-updates`. The key goes in the `Authorization` header (raw key, no prefix). Responses are uncompressed protobuf (`application/x-protobuf`). Alerts are **not enabled** for this key. Limit: **180 requests / 15 min**. One trip-updates call returns the whole system |
| County transit API | Unknown | `https://mdcware.miamidade.gov/swagger/ui/index`. A backup source; explore in phase 0 |
| Fallback feed for development | Public, no key | Use any agency's public GTFS-RT feed that needs no key to develop the pipeline before the Miami key arrives (e.g. MBTA's public feeds **[VERIFY]**). It also exercises the multi-source adapter |

**Key request (the user does this):** state the use plainly: polling about once a minute, archiving, and publishing aggregate statistics and derived open data. Ask about rate limits and redistribution terms. **Save the written reply** and record its terms in §18.

**Rule:** don't publish the raw Swiftly feed archive unless the terms allow it. Publishing derived metrics is the default plan.

---

## 7. Open questions (resolve in phase 0 or 1)

1. Key approval timeline, rate limits, and permission to archive and publish derived data.
2. The exact agency key and endpoints, and how authentication works.
3. **Feed sizes** (vehicle positions and trip updates, raw and gzipped), measured over a full day. This drives the storage plan in §13.
4. Do trip updates use `CANCELED`? Do vehicle positions carry `trip_id` reliably?
5. Are rail and Metromover in the same feed, under separate route IDs?
6. How often does the static schedule change, and does the county pre-publish future versions?
7. What does the county's API offer, and is it a better source for anything?
8. MDT's official on-time window and timepoint definitions.

**Status (2026-11-17):**
- **Q1:** answered. Key approved. The reply gave no archiving or redistribution restrictions beyond the "as is" terms.
- **Q2:** answered. See §6.
- **Q4:** partly answered from one snapshot. `CANCELED` is used in TU. About 70% of vehicles carry `trip_id`; the rest are probably out of service.
- **Q5:** the snapshot had 72 route IDs. Whether rail and Metromover are included is unresolved.
- **Q3:** needs the 24h measurement.
- **Q6, Q7, Q8:** unresolved, deferred to after the collector is live.

---

## 8. Architecture

```
                 every minute (cron)                      once a day (cron)
┌──────────────────────────────┐        ┌──────────────────────────────────────┐
│ Collector                    │        │ Pipeline (Python)                    │
│ Cloudflare Worker (TS)       │        │ GitHub Actions (fallback: user's PC) │
│ - fetch VP + TU (+ alerts)   │  R2    │ - list raw snapshots for date D      │
│ - store raw bytes            ├──────► │ - decode protobuf -> observations    │
│ - write a heartbeat record   │ bucket │ - pick schedule version for date D   │
│ - daily: fetch static GTFS,  │        │ - build scheduled trips              │
│   store if it changed        │        │ - match, infer arrivals, metrics     │
└──────────────────────────────┘        │ - write Parquet + summary JSON       │
                                        └──────────────────┬───────────────────┘
                                                           │ public R2 bucket or
                                                           ▼ Pages build output
                                        ┌──────────────────────────────────────┐
                                        │ Static site (React + Vite)           │
                                        │ Cloudflare Pages on a subdomain of   │
                                        │ alejandroga.dev; precomputed JSON;   │
                                        │ Parquet downloads; DuckDB-WASM opt.  │
                                        └──────────────────────────────────────┘
```

**Design principles:**
- **The collector stays minimal:** fetch and store, with no parsing. This keeps it within the free plan's CPU limit (§13) and makes it hard to break.
- **Raw data is the source of truth.** Every derived output can be regenerated from raw files plus the archived schedule.
- **The pipeline is idempotent per service date.** Re-running date D in the same environment gives byte-identical outputs, so a missed run is fixed by running again. Only the workflow publishes (pinned libraries in `pipeline/constraints.txt`, Linux runner); local runs use `--no-publish`.
- **Missing data is explicit.** Gaps in collection are recorded and never read as ghost buses.
- **The feed source sits behind an adapter interface** (an agency config with endpoints, auth and timezone), so a second city is a config change, not a code change.

**Repo layout (monorepo):**
```
/collector        Cloudflare Worker (TypeScript, wrangler)
/pipeline         Python package + CLI (uv or pip; pyproject.toml)
  /src/...        decode, schedule, match, infer, metrics, publish
  /tests          unit, property-based, golden-day fixtures
  config.yaml     thresholds and agency configs
/site             React + Vite static dashboard
/docs             methodology.md, accuracy-report.md, data-dictionary.md, ops.md
/groundtruth      ride logs (CSV) + protocol.md
/.github/workflows  ci.yml, daily-pipeline.yml, deploy-site.yml
```

---

## 9. Collector (Cloudflare Worker)

### 9.1 Behavior
- **Cron Trigger:** `* * * * *` (every minute). The free plan allows **5 cron triggers per account**, so 2 are enough (every-minute and daily).
- **Each run:** fetch vehicle positions and trip updates in parallel (alerts optional, possibly every 5 minutes), with a timeout of about 10 seconds each.
- **Store each response body unchanged** in R2, with no protobuf parsing.
- **Write one heartbeat record per run:** timestamp, per feed HTTP status, bytes, latency, error text.
- **Daily (separate cron):** fetch the static GTFS zip. Hash it, and store it only if the hash is new. Update a `gtfs/index.json` that maps hash to first and last seen dates.

### 9.2 R2 key layout
```
raw/{agency}/{feed}/{YYYY-MM-DD}/{HHmmss}.pb        # UTC minute in the key; heartbeat in custom metadata
raw/{agency}/{feed}/{YYYY-MM-DD}/{HHmmss}.err.json  # written instead of .pb when a fetch fails
archive/{agency}/{feed}/{YYYY-MM-DD}.tar.zst        # compacted day (tar + manifest with SHA-256), raw deleted
control/{agency}/state.json                          # budget state the collector obeys (pause flags)
control/{agency}/usage/{YYYY-MM-DD}.json             # hourly storage measurement
gtfs/{agency}/fetched/{YYYY-MM-DDTHHmmssZ}.zip      # static GTFS copies; moved by dedupe-static into:
gtfs/{agency}/versions/{sha256}.zip                 # one copy per distinct zip, kept forever
gtfs/{agency}/versions.json                          # index: service range + every sighting (download time, ETag)
gtfs/{agency}/latest.json
processed/{agency}/{table}/service_date={D}/part.parquet  # trips, daily_metrics, arrivals, headways, unmatched_trips
processed/{agency}/runs/service_date={D}.json      # run record, written last; lists every file's SHA-256
```
**As built (2026-11-17):** heartbeats are object metadata (no separate heartbeat objects), and every scheduled fetch leaves exactly one `.pb` or `.err.json`. Compaction runs daily (`.github/workflows/compact.yml`, `transit-pipeline compact`), moved up from phase 4 to keep storage flat.
Appending to a single NDJSON file isn't possible in R2, so either write one small heartbeat object per run or put the heartbeat in object metadata. **Check the R2 operation counts against the free tier (§13).**

### 9.3 Compression
Compressing inside the Worker (`CompressionStream`) uses CPU. **Measure the CPU time in phase 1.** If it risks the 10ms limit, store uncompressed and let the daily pipeline compress and compact each day into one archive per feed.

### 9.4 Secrets and operations
- The API key goes in a Wrangler secret. It must never be committed.
- An alerting cron isn't required for v1. The daily pipeline reports coverage, and a coverage drop is the alert. Optional: the pipeline opens a GitHub issue when coverage < threshold.

---

## 10. Pipeline (Python)

### 10.1 Runner
- **Primary:** a GitHub Actions workflow (`daily-pipeline.yml`), once a day at around 06:00 ET, processing the previous service date plus any unprocessed dates. R2 credentials (an S3-compatible access key) go in repo secrets.
- **Why Actions is OK here:** one daily build-and-publish job is within "producing and publishing the project." **Don't** use Actions as the every-minute collector; that's a terms gray area and unreliable.
- **As built (2026-11-19, timing changed 2026-11-20):** `daily-pipeline.yml` runs when compaction finishes. The Worker starts compaction at 13:00 UTC (8 AM EST, 9 AM EDT), once yesterday's service day is final (latest 12:15 UTC, after the overnight routes). The date's first UTC day is compacted by then and its second is read raw (~870 R2 GETs per date, ~26K a month, 0.3% of Class B). Yesterday's results appear around 8 AM. Each night it processes every unpublished date from `daily.first_service_date` (oldest first, at most 7), runs the §12.2 checks, publishes to R2, applies retention and checks yesterday's collector coverage (< 90% fails the run, and GitHub emails the owner).
- **Fallback:** the same CLI runs on the user's PC (`pipeline run --date YYYY-MM-DD`). It catches up because processing is idempotent.

### 10.2 Steps for service date D
1. **List raw snapshots** from D 03:00 local to D+1 about 04:00 local (to cover trips after midnight). Adjust the window to the latest scheduled time in that day's schedule.
2. **Decode** with `gtfs-realtime-bindings`. Normalize vehicle positions into `vehicle_observations(ts, vehicle_id, trip_id, route_id, direction_id, lat, lon, bearing, speed, feed_ts)`, and trip updates into `trip_status(ts, trip_id, schedule_relationship, stop_time_updates…)`. Remove duplicates where the same vehicle and timestamp appear in consecutive snapshots.
3. **Choose the schedule version** (§10.3) and load it with DuckDB or Polars.
4. **Build scheduled trips** for D: active `service_id`s, trips, stop_times, and times converted to absolute timestamps in the right timezone, handling times ≥ 24:00 and DST.
5. **Match** observations to scheduled trips by `trip_id`. Log unmatched `trip_id`s for feed health.
6. **Infer arrivals** (§11).
7. **Compute metrics** (§5) per route, direction, time-of-day band and day, plus system-wide.
8. **Mask gaps:** using the heartbeats, mark minutes with no data. Trips scheduled entirely inside a gap count as "no data," not unobserved.
9. **Write outputs:**
   - `processed/{agency}/trips/service_date=D/part.parquet` (one row per scheduled trip: status, delays, coverage)
   - `processed/{agency}/arrivals/service_date=D/part.parquet`
   - `processed/{agency}/daily_metrics/service_date=D/part.parquet`, plus `headways/` and `unmatched_trips/` the same way
   - `processed/{agency}/runs/service_date=D.json`: the run record, uploaded last after every data file is read back and its SHA-256 verified. Retention and the pending-date search key off it.
   - `site-data/{agency}/summary/D.json` plus rolling indexes for the frontend
10. **Record run metadata:** pipeline version (git SHA), schedule hash, input object count, output hashes.

### 10.3 Schedule versioning (a known trap)
- Archive every static schedule version (§9.1).
- For date D, use the version whose `feed_info` or `calendar` dates cover D and that was **live on D**. Chicago found that the last version published on a given date is the best proxy.
- If a version expires mid-period, log it and pick the newest version covering D.
- **Never** recompute past dates with a newer schedule unless it's explicitly versioned.

### 10.4 Retention (tie to §13)
- After a date is processed and verified, compact that day's raw minute files into one compressed archive per feed (fewer objects, smaller size).
- Keep raw data for `raw_retention_days` (default 30, adjust to measured sizes).
- Keep processed Parquet forever.
- Keep every static schedule zip forever (small).

---

## 11. Inferring arrivals from position pings

1. **Project each position onto the trip's shape** (`shapes.txt`) to get distance along the shape. If a stop's `shape_dist_traveled` is missing, compute it by projecting stop coordinates onto the shape.
2. **Clean the sequence:**
   - Distance along the trip must not decrease (allow small backward jitter, otherwise drop the point).
   - Drop points more than X meters from the shape (detours or GPS errors).
   - Handle layovers at terminals (a stationary vehicle before departure).
3. **Interpolate** the time the vehicle passed each stop's distance, using the observations just before and after. If the gap between those observations is larger than `max_interp_gap` (default 180s), mark that arrival "uncertain" and leave it out of on-time stats.
4. **Optionally cross-check** with trip-updates arrival times where provided (Swiftly predictions/actuals **[VERIFY]**) and report how often the two agree.
5. **Error budget:** the accuracy report (§12.3) measures interpolation error with the data-derived checks. Every on-time figure links to that measured error.

**As built (2026-11-18, `arrivals.py`, `performance.py`, `accuracy.py`):**
- Positions are projected onto the trip's shape; where a shape passes a point more than once, the vehicle's reported stop picks the pass. Stop distances come from `shape_dist_traveled` when complete (97.5% of Miami stop_times; blank = first stop), otherwise from ordered projection.
- Arrival = entering a 25 m radius around the stop; departure = leaving it. Estimates bracketed by reports more than 180 s apart are not used (captured reports were ~60 s apart until 2026-11-26; vehicles send one every 10–11 s and the collector keeps one in two from Nov 27, §18).
- **On-time** is judged by departure at timepoints (arrival at the last stop), not at the first stop, and **for buses only** (§18, 2026-11-18).
- **Headways** use departures at timepoints except first and last stops, for route directions whose median scheduled headway 7 AM–7 PM is ≤ 15 min. Coupled rail/Metromover cars within 30 s count as one train. A headway is dropped when the collector missed a minute inside it or a not-reliably-tracked trip was scheduled within 5 min; excess wait is computed per unbroken run. Rows with < 80% of trips observed are flagged `low_coverage`.

---

## 12. Validation and testing

### 12.1 Automated tests (CI on every push: `ci.yml`)
- **Unit tests** (pytest) for decoding, the schedule calendar, time conversion, matching, interpolation and metrics.
- **Property-based tests** (Hypothesis):
  - service-date math around midnight, `25:xx:xx` times, and both DST transitions;
  - headway and excess-wait-time identities;
  - interpolation never produces a timestamp outside its bracketing observations;
  - rates are always between 0 and 1.
- **Golden-day fixtures:** small hand-built schedules plus synthetic vehicle tracks with known answers (one ghost trip, one canceled trip, one late trip, one bunching pair, one collector gap). The pipeline must reproduce the expected Parquet output exactly.
- **Reproducibility test:** running the same date twice gives identical output hashes.
- **Static schedule validation:** run MobilityData's open-source `gtfs-validator` on each new schedule version, and show its findings on the feed-health page.
- **Collector:** unit tests for key naming, heartbeat format and error handling (Vitest + Miniflare/Wrangler local).
- **Frontend:** type check, build, and a few component tests. UI review is done by hand by the user (no browser automation by Claude).

### 12.2 Data checks in the daily run (fail loudly or flag)
- The scheduled trip count for D matches an independent count from the schedule.
- No trip is counted in two statuses.
- Coverage is computed and attached to every metric row.
- Sudden metric jumps (e.g. a route's unobserved rate changing by more than X points day over day) are flagged for review, not hidden.

### 12.3 Ground truth

> **Decision 2026-11-17: no field observations.** The owner won't collect in-person ride or stop logs. Accuracy is validated from data instead:
> 1. Inferred arrivals vs vehicle-reported `STOPPED_AT` events (stop_id + timestamp) at scale.
> 2. Leave-one-out: hold out real position reports, interpolate, and measure the error.
> 3. Agreement with Swiftly trip-update times, plus the synthetic golden-day fixtures in CI.
>
> These come from the same vehicle GPS, so they're **not independent ground truth**, and every claim must say so (e.g. "within ±X s (p90) of N vehicle-reported stop events"). The original field protocol below is kept for reference only.
- **Protocol** (`/groundtruth/protocol.md`): the user rides or watches buses at chosen stops and logs the real arrival times (route, direction, stop_id, vehicle number if visible, time to the second from the phone clock) into a CSV.
- **Target:** at least 120 observations across at least 5 routes, peak and off-peak, including at least 2 frequent routes. Also note any scheduled trip that clearly never came (ghost ground truth).
- **Output** (`docs/accuracy-report.md`): the distribution of interpolation error (median, p90, max), the ghost classification confusion matrix where ground truth exists, and the known failure modes.
- **README metric:** e.g. "inferred arrivals within ±X s (p90) of N ground-truth observations." Only real numbers.

---

## 13. Hosting, limits and cost

| Service | Free allowance (researched 2026-11-15) | Our use |
|---|---|---|
| Cloudflare Workers (Free) | 100k requests/day, **10 ms CPU per run** (network wait doesn't count), **5 cron triggers per account** | About 1,440 runs/day plus 1 daily |
| Cloudflare R2 | **10 GB-month storage**, 1M Class A ops/month, 10M Class B ops/month, no egress fees | 2–3 writes per minute is about 90–130k Class A/month. Storage depends on feed size |
| Cloudflare Pages | Free static hosting with a custom domain | The site |
| GitHub (public repo) | Actions free for public repos | CI plus one daily pipeline job |
| Domain | Already owned (`alejandroga.dev`) | Subdomain, e.g. `transit.alejandroga.dev` |

**Confirm each limit on the official pages in phase 0.** Some aggregator sites contradict them.

**Storage math (measured 2026-11-18, first full UTC day):**

| | Vehicle positions | Trip updates | Total |
|---|---|---|---|
| Snapshots | 1,433/1,440 every minute | 287/288 every 5 min | |
| Raw | 55.3 MB (avg 39 KB) | 208.1 MB (avg 725 KB) | **263.4 MB/day** |
| Compacted (tar + zstd 19) | 6.83 MB (8.1×) | 9.14 MB (22.8×) | **16.0 MB/day** |

- Raw exists for at most ~1 day before compaction (peak ~0.27 GB; a few missed compactions add ~0.26 GB each).
- Archives: ~486 MB/month. **Retention 90 days (decided 2026-11-18)** → ~1.45 GB steady state. *Superseded 2026-11-25: positions every 20 s, 60-day retention, new projection in §18.*
- Static GTFS: ~8.5 MB per distinct version, kept forever.
- Processed outputs (measured on Nov 18, the first full service day): arrivals **3.5 MB/day** as stored (every stop, whole seconds; decided 2026-11-19), all other tables 0.24 MB/day: **~3.8 MB/day, ~1.37 GB/year, kept forever**.
- Projection: ~2.9 GB (29%) after year 1, the 40% warning about 1.8 years in, and 50% about 2.6 years in. The user accepts a small paid upgrade later if the project is worth it; until then, older arrivals can be trimmed to timepoints only (0.34 MB/day).
- Steady state before processed data: ~1.8 GB (~18% of 10 GB), under the 40% warning.
- Site-data build (nightly): 1 LIST plus ~3 GETs per published date, plus up to 30 trips tables and the schedule zip: about 1,100 Class B a night after a year (~34k/month, 0.3%), growing about 1k/month per year of history.
- Daily pipeline operations per date: 6 PUTs + 1 LIST (Class A); ~6 archive GETs, 1 schedule GET (a second for the independent count), 6 read-backs and ~3 HEADs (Class B). ~250 Class A and ~500 Class B per month, negligible.
- Operations (from the design, per month): Class A ≈ 1,728 collector PUTs/day + hourly budget LIST/PUTs + compaction ≈ 56k (~6% of 1M); Class B ≈ 1,440 control-state GETs/day + compaction reads ≈ 100k (~1% of 10M).

**Ways to stay under 10 GB:** retention (§10.4), daily compaction, skipping identical snapshots (compare the feed header timestamp in the pipeline), polling trip updates less often than vehicle positions, and slower polling overnight.

**Hosting options that were considered and rejected:**
- **Oracle Always Free VM:** now 2 cores / 12 GB. Frequent "out of capacity" errors. **Oracle reclaims instances where CPU, network and memory all stay under 20% over 7 days**, and a light poller looks exactly like that. There's also a trial-end deletion risk, and it needs a card.
- **GitHub Actions as an every-minute collector:** 5-minute minimum, runs often delayed or skipped, and a terms-of-service gray area.
- **The user's PC as the collector:** needs to be on 24/7, and outages leave gaps.

---

## 14. Frontend (static site)

**Pages:**
1. **Overview:** system-wide unobserved-trip rate, on-time rate and coverage for yesterday, the last 7 days and the last 30 days, plus worst and best routes.
2. **Route detail:** daily trend, time-of-day breakdown, direction split, a list of unobserved trips (time, scheduled trip), and on-time distribution.
3. **Frequent routes:** headway charts, bunching and gaps, excess wait time.
4. **Feed health:** collector uptime, feed freshness, unmatched IDs, validator findings.
5. **Methodology:** definitions, thresholds, known limitations, credit to Chi Hack Night, a link to the accuracy report.
6. **Data:** Parquet/CSV downloads, data dictionary, license for derived data (e.g. CC BY 4.0, subject to the Swiftly/county terms).
7. **About:** what this is and isn't, an independence disclaimer (not affiliated with Miami-Dade County, DTPW or Swiftly), and contact.

**Site data (as built 2026-11-19, `transit-pipeline site-data`):** built from the published `processed/` tables only, before each deploy, and baked into the Pages build (static requests are free; no public R2 bucket, so visitors never cost R2 operations). Files under `data/{agency}/`:
- `index.json`: dates, routes (key = `route_short_name`, stable across schedule versions; long name; mode; tracked or not), thresholds and the accuracy-source note.
- `overview.json`: system and mode summaries for the latest day, 7 and 30 days, per-route summaries for ranking (only routes with ≥ 20 judged trips are ranked), the daily series, and per window and mode the trip detail from the trips tables (time of day, on-time counts, cancellations by notice, "canceled, then ran"; last 30 days; schema 2, 2026-11-25).
- `routes/{key}.json`: daily series, 1/7/30-day summaries, trip detail per window (time of day, direction, on time, cancellation notice), the list of unobserved, canceled and canceled-then-ran trips (last 30 days), and frequent-route headways.
- `frequent.json`: daily headway, bunching, gap and excess-wait figures per frequent route-direction, plus 7-day bunching and gap rates.
- `feed-health.json`: per date, collector coverage (from the run record), decode failures, unmatched trip IDs, routes needing review, check flags, accuracy and the schedule hash.

Window figures are recomputed from summed counts (rates are never averaged across days) and always carry days with data, judged trips and judged share. Excess wait isn't combined across days (it needs per-headway sums), so it's shown per day. Same published data gives byte-identical files.

**Rules:**
- Mostly precomputed JSON for fast pages. DuckDB-WASM is optional, for ad-hoc exploration.
- **Every number shows its coverage or confidence.** Low-coverage days are visibly marked.
- Wording: "unobserved," "estimated," "according to the real-time feed." Avoid accusatory language.
- The site itself should meet WCAG 2.1 AA: chart colors with enough contrast, text alternatives or tables for charts. Mobile-friendly.
- No county logos, colors or names that suggest an official source.

---

## 15. Phases (build in this order; stop after each section for the user to commit)

### Phase 0: Access and setup
- **[USER]** Submit the Swiftly API key form (link in §6). Record the response in §18.
- **[USER]** Create a Cloudflare account (free) and the R2 bucket, and point a subdomain of `alejandroga.dev` at it.
- Create the repo: license, README skeleton, monorepo layout (§8), `.gitignore`, a basic CI workflow.
- Confirm the free-tier limits in §13 on the official pages, and update the table.
- Explore the county API (`mdcware`) and write down what it offers.
- Pick and wire up a public development feed (§6) so phases 1–2 aren't blocked waiting for the key.
- **Done when:** the repo exists with CI passing on an empty test suite, and open questions 2, 7 and 8 are answered or logged as unresolved.

### Phase 1: Collector goes live (**top priority once the key arrives; past days can't be collected later**)
- The Worker from §9: every-minute fetch, raw storage, heartbeats, daily static schedule archiving.
- Measure feed sizes and Worker CPU time over 24 hours, then decide on compression (§9.3) and retention (§10.4). Fill in §13's storage math.
- **Done when:** 24 hours of uninterrupted snapshots are in R2, heartbeats show at least 99% of minutes captured, and the measured sizes are recorded in this file.

### Phase 2: Pipeline core (unobserved trips + coverage)
- Decoding, normalization, schedule versioning, building scheduled trips, matching, gap masking, unobserved/canceled/coverage metrics, Parquet output, and the CLI.
- Golden-day fixtures and property-based tests (§12.1).
- **Done when:** a real day's output exists; re-running gives identical hashes; scheduled trip counts match an independent count; tests are green.

### Phase 3: Arrival inference, on-time and headways
- Shape projection, interpolation, on-time metrics, headway/excess-wait/bunching/gap metrics for frequent routes.
- Write the ground-truth protocol. **[USER]** collects the first batch of ride observations.
- **Done when:** metrics are computed for 7+ real days and an initial accuracy measurement exists.

### Phase 4: Daily automation and publishing
- `daily-pipeline.yml`: process new dates, compact and enforce retention, publish site data, data checks (§12.2), and optionally open a GitHub issue when coverage drops.
- **Done when:** 7 days in a row run unattended, and a deliberately skipped day is caught up correctly.

### Phase 5: Dashboard
- The site from §14 on Cloudflare Pages at the chosen subdomain.
- **Done when:** the site builds and deploys from CI, every page renders real data, and the user has done the UI check by hand.

### Phase 6: Accuracy, documentation and outreach
- Finish the ground-truth batch (120+ observations). Write `accuracy-report.md`, `methodology.md` and `data-dictionary.md`.
- README with architecture diagram, measured numbers, and how to run it locally.
- **[USER]** contacts Transit Alliance Miami and local transit reporters.
- **Done when:** the accuracy report is written, and the README's numbers are measured and link to their sources.

### Phase 7 (optional): Extensions
- A second agency through the adapter, an RSS or weekly digest, reliability-drop alerts, before/after comparison pages for service changes.

---

## 16. Launch checklist

- **Data page:** downloads of the derived daily tables (never the raw feed) under CC BY 4.0, with the data dictionary. Approved by Swiftly (§18, 2026-11-23).
- **Domain:** done 2026-11-26: `miamitransitrecord.com` (Cloudflare Registrar) serves the Pages project. Redirect `miami-transit-reliability.pages.dev` to it (Cloudflare Bulk Redirect).
- **Indexing:** remove `noindex` from the site.
- **Repository:** make it public.
- **Site files:** trim the growth of large route files (MMI grows ~45 KB a day).

---

## 17. Name

**Chosen 2026-11-20: Miami Transit Record**, with the tagline "An independent daily record of Miami-Dade transit service." Neutral and not official-sounding (the About page and footer state it isn't affiliated with the county or Swiftly); "Transit" because it measures service across bus, Metrorail and Metromover, not rides; singular "Record" for one continuous account. No conflicting project, app or GitHub name found. Domain: `miamitransitrecord.com`, registered by the owner on 2026-11-26 (preferred over `miamitransit.dev`, which sounds official and drops "Record"). Earlier candidates: "Ghost Trip Miami," "Bus Pulse MIA," "On Time or Not," "Headway Watch," "Miami Transit Ledger," "Miami Ride Record."

---

## 18. Decisions and log

| Date | Decision / event |
|---|---|
| 2026-11-15 | Project chosen. Spec written. Hosting set to Cloudflare Workers + R2 + Pages with a GitHub Actions daily job. Oracle VM rejected (§13). |
| by 2026-11-17 | Swiftly API key approved. agencyKey `miami`. Enabled: GTFS-rt trip updates + vehicle positions (no alerts). Limit 180 req / 15 min. Terms: provided "as is", no warranty or liability, access revocable at any time. Nothing in the reply restricts archiving or publishing derived data; still don't publish the raw feed (§6 rule). |
| 2026-11-17 | R2 bucket `transit-reliability-data` created. **Hard rule from the user: never exceed the R2 free tier (10 GB storage, 1M Class A, 10M Class B per month). Plan for at most 50% of each, and warn the user at 40%.** R2 has no spending cap. |
| 2026-11-17 | Repo stays **public**. License: **MIT**. Default branch `main`. Domain corrected to `alejandroga.dev`; plan is a subdomain (e.g. `transit.alejandroga.dev`) in phase 5. |
| 2026-11-17 | Single probe (~14:47 ET, weekday): VP **52 KB raw / 19 KB gz**, 597 vehicles, 416 with `trip_id`. TU **946 KB raw / 304 KB gz**, 1,275 trips (15 `CANCELED`), ~39k stop_time_updates (predictions for all upcoming stops). **TU every minute would be ~13 GB/month gzipped, over the limit on its own.** A 24h measurement is still needed. |
| 2026-11-17 | Polling: VP every minute; **TU every 5 minutes**. The daily pipeline shrinks raw TU to trip-level Parquet and deletes the raw files. Projection: storage < 1 GB steady state, ~52k Class A/month. The collector keeps a size guard so it can't run past the budget. |
| 2026-11-17 | Commit policy: Claude commits at meaningful checkpoints and the user pushes. |
| 2026-11-17 | **Collector live since 2026-11-17 20:39 UTC** (Worker `transit-collector`; crons `* * * * *`, `7 * * * *`, `15 9 * * *`). New cron triggers took about 10 minutes to start firing after deploy. The static GTFS fetch returned HTTP 403 in a local test; check it from the deployed Worker. Fallback: fetch from GitHub Actions or the Mobility Database (mdb-331). |
| 2026-11-17 | R2 API token (Object Read & Write, scoped to this bucket) created for the compaction/pipeline jobs. Local `.env` keys: `SWIFTLY_API_KEY`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`. |
| 2026-11-17 | Repo created: `github.com/AlejandroGA-GHUB/miami-transit-reliability`, with R2 secrets set for Actions. Made **private while in development** (2,000 Actions min/month; expected use 200–400). Plan to make it public at launch. |
| 2026-11-17 | Worker CPU time measured in production: **2 ms** per run with both feeds (limit 10 ms). |
| 2026-11-17 | First compaction (Nov 17, 3:39–7 PM ET; started by hand because GitHub's scheduled run was 20+ min late): **TU 16.4×, VP 8.0×** (34.8→2.1 MB, 10.4→1.3 MB). A full day projects to about 24 MB of archive vs 322 MB raw. Added a backup cron at 06:40 UTC. Coverage Nov 17: VP 200/201 (one missed trigger, 3:58 PM ET), TU 40/40. |
| 2026-11-17 | **Static GTFS trap confirmed (§10.3):** the county's `current` zip (Last-Modified Nov 17) is a *future* version with service from 2026-11-23 to 2027-04-25. Only 231 of 1,679 live trip_ids seen on Nov 17 exist in it. The version in effect Nov 17–22 must come from the Mobility Database archive (mdb-331). Saved the new version as `gtfs/miami/fetched/2026-11-18T010859Z.zip` (sha256 dde82194…). Q5: route_types 0/2/3 (Metromover, Metrorail, bus) are all in the same feeds. |
| 2026-11-17 | **Previous GTFS backfilled** from the Mobility Database (dataset `mdb-331-202608010003`, downloaded manually without an API token) as `gtfs/miami/fetched/2026-08-01T000300Z.zip` (sha256 78546018…). All 1,679 live trip_ids and 74 route_ids from Nov 17 match (100%). Scheduled: Tue 11/17 9,959 trips, Sat 11/21 7,968, Sun 11/22 6,358. Its services overlap the new version on Nov 23+, so version selection must let the newer version take over from its start date. From now on the project archives every version itself, so the Mobility Database is only needed for this backfill. |
| 2026-11-17 | **Real-time scope finding:** the county GTFS includes 40 city-run trolley/circulator routes (Doral, City of Miami, Hialeah, Coral Gables, etc.) and the MIA Mover, none of which appear in the Swiftly feed. Every one of their trips was unobserved. They're configured as `not_tracked` (`pipeline/config.yaml` scope, keyed by route_short_name) so they're never counted as ghosts, and runs flag any other tracked route with zero observations. On the partial Nov 17 sample (3:39–7 PM ET, sanity check only, not a result): bus unobserved 8.8% of 2,020 judged trips, Metrorail 9.8% of 112, Metromover 45% of 494 (tracking looks partial; inner loop worst). Metromover is reported separately from buses. Spec §2's "Coral Gables Trolley in the feed" is not supported by the data. |
| 2026-11-17 | **No field ground truth** (owner's decision). Accuracy is validated against vehicle-reported stop events, leave-one-out interpolation and trip-update agreement (§12.3). Published and README wording must not imply independent field verification. Phase 3's "[USER] collects ride observations" and Phase 6's "120+ observations" are replaced by these automated checks. |
| 2026-11-18 | **Static GTFS from Cloudflare works:** the first daily run (4:15 AM ET) got `304 Not Modified` in 217 ms wall / 1 ms CPU, using the validators from `latest.json` that `archive-static` wrote. The earlier local 403 was the missing User-Agent; Cloudflare's IPs aren't blocked. No fallback needed. |
| 2026-11-18 | Audit at 12:05 PM ET: collector coverage Nov 18 (UTC, so far) VP 1,020/1,024 (99.61%), TU 204/205; 4 missed triggers (no marker) and 1 Swiftly timeout (10 s) since go-live. GitHub scheduled runs were 75 min and ~15 h late (both found nothing pending). Storage 177.9 MB (1.78%). |
| 2026-11-18 | **Compaction is now started by the Worker** (cron `40 0 * * *`, 7:40 PM EST) through GitHub's workflow_dispatch API, because GitHub's own schedule ran 75 min to ~15 h late. Token: fine-grained, this repo only, Actions read/write (repo contents denied), Worker secret `GITHUB_TOKEN`, local `.env` `GITHUB_API_KEY`, **expires 2027-02-16**. Each result is written to `control/miami/dispatch.json` (+1 Class A/day). GitHub's 06:40 UTC schedule stays as the backup. |
| 2026-11-18 | **Static GTFS deduplicated by content:** `dedupe-static` (run after daily compaction) moves each download to `versions/{sha256}.zip` and records it as a *sighting* in `versions.json`. Version selection treats every sighting as a publication, so a re-published older zip takes over again from that time. Downloads are deleted only after the copy is re-read and its hash verified. |
| 2026-11-18 | **Collector retries once** after a timeout or 5xx (4 VP timeouts at 10 s on Nov 18). Worst case 36 Swiftly requests per 15 min (limit 180); no R2 change. |
| 2026-11-18 | **Phase 3 method fixed against real data** (Nov 18, partial day, 4,673 trips tracked). First pass gave bus on-time 47.9% with 26.5% early. Measured causes and fixes: (1) trips "leaving the first stop" >3 min early were back on schedule by the next timepoint (median −24 s): terminal repositioning, so first stops aren't judged; (2) buses arrive early at timepoints and hold: judge departures; (3) Metrorail/Metromover delays were near-constant within a trip (median spread 59 s) but spread up to 32 min across trips (53% of rail trips > 5 min "late" throughout): feed trip labels don't follow the timetable for those modes, so on-time is bus-only and rail/mover use headways; (4) Metromover inner-loop cars report as two vehicles 0–21 s apart (50% "bunching"): merge passes within 30 s for rail/mover; (5) excess wait mixed excluded spans with full schedule spans (values to −7,400 s): computed per unbroken run. After: bus on-time 51.8% / 21.2% early / 27.0% late (partial day, not for publication; MDT's window still [VERIFY]). |
| 2026-11-18 | **Initial accuracy (Nov 18, partial; same-GPS checks, not independent):** leave-one-out over ~120 s brackets: median 17.4 s, p90 47.1 s (n = 194,344). Hidden STOPPED_AT reports vs estimated arrival: median −12.0 s signed, p90 81.7 s absolute (n = 95,241). |
| 2026-11-18 | **Phase 1 closed.** First full UTC day (Nov 18): VP 1,433/1,440 (99.51%), TU 287/288 (99.65%); raw 263.4 MB → 16.0 MB compacted (VP 8.1×, TU 22.8×). First Worker-dispatched compaction: GitHub run created 7:40:14 PM ET, 14 s after the cron. R2 at 49.9 MB (0.5%). **Raw archive retention: 90 days** (`transit-pipeline prune` in the nightly workflow; deletes only once both service dates an archive feeds are processed). |
| 2026-11-19 | **First full service day (Nov 18, final).** 9,959 scheduled trips = independent plain-CSV count. Tracked 7,729, all judged (no collector gap hid a trip): observed 6,589, canceled 381 (all bus), unobserved 759. Unobserved rate (after excluding SUNNYBL): bus 6.7%, Metrorail 11.0%, Metromover 20.5% (MMI 33.2%, MMO 7.8%). Bus on-time 51.3% / 20.5% early / 28.1% late (19,079 timepoints; MDT window still [VERIFY]). Accuracy (same GPS, not independent): leave-one-out median 17.0 s, p90 46.7 s (n = 276,113); STOPPED_AT median −11.4 s signed, p90 79.4 s (n = 136,404). Outputs: arrivals 5.97 MB/day (~2.2 GB/yr, so its published form is a Phase 4 decision), all other tables < 0.25 MB. SUNNYBL (Sunny Isles Beach, 0 of 8 observed) added to the not-in-feed list; on-time rates need ≥ 20 judged timepoints (CGABLE showed "100%" from 1). Reproducibility re-run found the run record counted snapshots past the observation window on a day still being collected (data tables were identical); inputs are now limited to the window. |
| 2026-11-19 | **Phase 2 closed** (Nov 18: real output, identical hashes on re-run, trip count = independent count, tests green). |
| 2026-11-19 | **Phase 4 started: daily automation and publishing.** Arrivals are stored for every stop (user's choice over timepoints only: detail can be trimmed later, never recovered), with whole-second times and two derivable columns left out (`event_utc`, `delay_s`): 3.5 MB/day vs 6.0. `transit-pipeline daily` processes every unpublished date, runs the §12.2 checks (independent trip count, one status per trip, coverage column, ≥ 15-point day-over-day jumps in a route's unobserved rate flagged), publishes to `processed/` with verified uploads and the run record last, and is run by `daily-pipeline.yml` after each compaction. Retention moved there from compaction. Both workflows now use `shell: bash` (pipefail): before, `cmd \| tee` hid failures. User guidance on R2: stay in the free tier for now, but don't strip useful detail to save space; a small paid upgrade later is acceptable. |
| 2026-11-19 | **Site data (Phase 4, publish site data):** `transit-pipeline site-data` builds the dashboard JSON (§14 "Site data") from `processed/` only; the nightly workflow builds it after publishing and keeps it as a 7-day workflow artifact until Phase 5 deploys it to Pages. Checked against the pipeline on Nov 18: system 7,721 judged / 751 unobserved, bus on-time 51.31%, route 77's 27 unobserved trips; 123 files, 609 KB for one day. Run records now include collector coverage (expected, captured and failed runs per feed in the observation window). Actions moved to v7 (Node 24). |
| 2026-11-19 | **Phase 5 started (dashboard).** `site/`: React 19 + Vite 8, hash routes (no server rewrites), pages Overview, Routes, Route detail, Frequent routes, Feed health, Methodology, About. Hand-built SVG line charts and meter lists using the validated reference palette (bus / Metrorail / Metromover = categorical slots 1-3; passes the validator in light and dark; light aqua < 3:1, so every chart has end labels and a table view), keyboard-readable crosshair tooltips, coverage badges (icon + label) on partial data. The Data page (downloads) waits for launch. Tests render every page to static markup from a golden fixture that `pipeline/tests/test_site_fixture.py` keeps identical to the pipeline's output, plus a smoke test on the real data before each deploy. `deploy-site.yml` runs after each daily pipeline run: builds site data from R2, tests, builds and deploys with `wrangler pages deploy` (token: `CLOUDFLARE_API_TOKEN`, Pages Edit only; project `miami-transit-reliability`, created on first deploy). Site marked noindex (`robots.txt`, `X-Robots-Tag`) until launch; Cloudflare Access on the pages.dev URL is optional. Found and fixed: test GTFS zips had wall-clock timestamps (the intermittent byte-identical failure), and collector "captured" counts started before collection start. |
| 2026-11-19 | **Phase 5 closed.** First unattended chain: compaction 7:40 PM ET, Nov 18 published at 7:47 PM (6 files, 3.87 MB, every hash re-read and matched the run record), site deployed from CI at 7:48 PM (`miami-transit-reliability.pages.dev`, 123 data files, real-data smoke test green). The owner checked the UI by hand. The site stays unlisted (noindex) on pages.dev; the custom subdomain waits for the name (§17) and launch. R2 after the run: 69.9 MB (0.7%). |
| 2026-11-20 | **STOPPED_AT accuracy check fixed (dwell counted as error).** It compared the estimated arrival with every STOPPED_AT report at a stop, so a vehicle sitting at a stop added its dwell as "error" (Nov 18 max 7,052 s; repeat reports and vehicles parked by a stop that only later said STOPPED_AT). Now only the first report of each stop visit is used, and only when the report before it was short of the stop radius (a fresh arrival). Nov 18 re-measured locally: n = 109,845, median 17.8 s, p90 45.4 s, max 574.5 s, median signed −4.4 s (was n = 136,404, p90 79.4 s), in line with leave-one-out (17.0 / 46.7 s). No cutoff applied; all figures are measured. Nov 18's published run record keeps the old figure; days processed from tonight use the new rule. Same GPS, not independent. |
| 2026-11-20 | **Metromover inner loop (MMI) investigated.** Not a matching or labeling problem: start dates are right, and each MMI car that reports covers trips at the scheduled rate (~12 trip IDs per car-hour for 6-minute trips). The feed simply shows fewer cars than the schedule needs: cars reporting at once ÷ scheduled trips in progress was 0.31–0.85 by hour on Nov 18 (5–8 AM ≈ 0.4, matching 55–63% unobserved) and 0.17–0.64 on Nov 19 to 7 PM. MMO was 0.81–1.04 and 0.75–1.07. The feed can't separate cars that didn't run from cars running without reporting, so MMI's unobserved rate is published with that caveat (methodology §9), not as missed service. Possible later addition: "cars reporting vs cars scheduled" by route and hour on the Feed health page. |
| 2026-11-20 | **MDT on-time definition: still unconfirmed.** No current DTPW document found that states the thresholds. Found: DTPW quarterly report FY2024-25 Q4, Metrobus on-time 62.2% (Sep 2025) and 63.3% FYTD vs a 78% target (definition not stated); 2002-03 Metrobus Fleet Management Plan defined on time as 0–5 min late (any early departure = early); a Miami Today opinion column (2026-11-04) says 1 min early to 5 min late and that DTPW is re-evaluating its standards for BRT; the 2025-2034 TDP progress report has no OTP definition. Our Nov 18 bus rate under each rule (departure-based, 19,079 timepoints): −1/+5 min 51.5%, 0/+5 min 39.0%, −1/+5:59 55.4%; arrival-based −1/+5 47.1%. Keep −1/+5 by departure, labeled as a common convention, and never compare with county figures. Ask DTPW directly. |
| 2026-11-20 | **Data terms reviewed.** County open-data page: no license or developer terms for GTFS or GTFS-RT; the site disclaimer is "as is", no warranty. Swiftly's key reply: "as is", revocable, nothing on archiving or derived data. Swiftly's generic click-through API License Agreement (updated 2025-09-22), if it applies to agency keys, has broad language: no sharing Content with third parties (4(vi)), no automated download/copy (4(xi)), Swiftly owns "output" of the APIs (5), California law. It never mentions agency feeds. Decision pending: ask Swiftly (and DTPW) in writing before publishing per-trip / per-stop downloads; aggregate statistics on the site are the default. Not legal advice. |
| 2026-11-20 | **Name chosen: Miami Transit Record** (§17). Applied to the site title, header, About page, page description, README and this spec. The repo and Pages project keep their current names. |
| 2026-11-20 | **Nightly chain moved to 8 AM ET** (Worker cron `0 13 * * *`, GitHub backup `0 15 * * *`). A service day is final only at ~7:15 AM ET the next morning (window ends 1 h after the last overnight arrival, ~11:47 UTC; final at 12:15 UTC), so the 7:40 PM dispatch always published the day that ended that morning, about 12 h late, and GitHub's late backup sometimes beat it (Nov 19 was published at 10:43 AM ET by the backup). Now each day publishes about 45 minutes after it's final. The date's second UTC day is read raw: ~870 extra Class B reads a day (~26K/month, 0.3% of the free 10M) and ~2 LISTs, no extra writes. Nov 19 was published before the stop-event fix, so its run record keeps the old STOPPED_AT figure; the fix applies from Nov 20. |
| 2026-11-20 | **Requests sent by the owner.** (1) Swiftly: written confirmation that the current use (private 90-day archive, published statistics) and public downloads of derived tables (per-trip status, estimated stop times; never the raw feed) under CC BY 4.0 are allowed for this key, or the right county contact. (2) DTPW public records request (Ch. 119) for the documents defining Metrobus on-time performance (thresholds, departure vs arrival, timepoints, methodology behind the quarterly figures). A data-use note to DTPW waits for Swiftly's answer. Until replies: statistics only, no downloads, on-time labeled "not comparable with county figures". |
| 2026-11-22 | **Swiftly replied (AI support agent, not a human decision).** Allowed: use the API to build and run an application and display the data within it. Not allowed: distributing raw API content, "including sharing or publishing the data obtained from the APIs as standalone datasets"; the agency may have its own policies. Decision: the site stays a dashboard (statistics and per-route detail displayed in the app); **no dataset downloads** unless a human at Swiftly confirms derived tables (trip statuses, estimated stop times) aren't "API content". Follow-up asking a human the narrow question (are displayed statistics and derived tables \"API content\"?) drafted for the owner to send. County data-use message on hold (the county can't widen Swiftly's license). On-time records request to DTPW still pending. |
| 2026-11-23 | **Skipped-day test passed (Phase 4).** Daily pipeline disabled by the owner on Nov 21 evening; Sunday's 8 AM chain compacted but published nothing, and the late GitHub backup (3:58 PM) found nothing to do. Re-enabled Sunday night; Monday's run (8:11–8:17 AM ET) published Nov 21 and Nov 22 oldest first (Nov 22's jump check read Nov 21's just-published metrics) and the site showed 5 days at 8:19 AM. Weekend results: Sat 7,968 scheduled, 10.8% unobserved, bus on-time 50.9%; Sun 6,358, 9.9%, 48.3%. Collector gap Sat 7:14–7:29 PM ET (13 of 15 minutes, no failure markers; the 13 trips inside became `no_data`, judged share 99.8%). To review with the week: weekend routes with no observations (CGABDT, OPALKAN, 500), and comparing jump flags with the same day type instead of the previous day. |
| 2026-11-23 | **Swiftly approved the use case (human reply, Technical Support, 9:09 PM ET):** "your use-case is approved and you should feel free to move forward with usage." It answers the thread that described private archiving, statistics displayed on the site, and public downloads of derived tables (trip statuses, estimated stop times) under an open license such as CC BY 4.0, never the raw feed. **Downloads are back in scope for launch** (Data page + license), limited to derived tables; the raw feed is never published. The owner keeps the email as the written permission. County data-use note now optional (no county terms exist); the on-time records request is still pending. |
| 2026-11-25 | **First full week (Nov 18–24) audited.** All 7 days published by the nightly chain with no manual step (apart from the deliberate skipped-day test), every file's SHA-256 matches its run record, every day's trip count equals the independent count (9,959 Wed–Fri on the old schedule; 10,171 Mon–Tue on the schedule in effect from Nov 23, 7,982 of them on tracked routes; Sat 7,968, Sun 6,358). Collector: vehicle positions 99.05–99.88% per service day, trip updates 99.11–100%. Week as published: 50,247 judged trips, 12.0% unobserved (bus 8.0%, Metrorail 9.0%, Metromover 26.8%), 1,508 canceled, 13 no data; bus on-time 51.3% / 18.2% early / 30.5% late (127,591 timepoints). Accuracy (same GPS, not independent): leave-one-out median 17.0–18.1 s, p90 46.2–47.9 s every day; stop events with the fixed rule (Nov 20–24) median 17.5–18.3 s, p90 44.9–45.7 s, but the max rose to 1,577 s (Nov 23) and 3,103 s (Nov 24): a remaining tail to investigate for the accuracy report. R2: 347 MB (3.5%). |
| 2026-11-25 | **Not-tracked list missed 12 routes; fixed for future days.** The schedule version in effect from Nov 23 (`83c35e87`, first seen Nov 20) adds 10 city circulators (CGABSL, MB-COL, MB-MID, MB-NBL, MB-SBLA, MB-SBLB, MGDBLU, MGDGRN, MGDORG, MGDRED: 326 trips a day), and the weekend schedule has CGABDT and OPALKAN (29 trips on Nov 21). None had a single feed report all week and no unknown trip IDs appeared, so the feed doesn't carry them; the review flag listed them each day. They inflated the published unobserved rate: Nov 23 15.0% → 11.4% without them, Nov 24 13.2% → 9.6%. Added to `scope.not_in_realtime_feed` (now 54). Nov 21, 23 and 24 as published still count them; republishing is the owner's call. A new schedule version (`06a1afea`, first seen Nov 25) has the same 127 routes and 2 fewer trips. Route 500 had no observations on Sunday only and stays tracked. |
| 2026-11-25 | **Phase 3 closed** (metrics for 7 real days, Nov 18–24, and the initial accuracy measurement in every run record). **Phase 4 closed** (7 consecutive days published unattended; the skipped day was caught up on Nov 23). Open from the week review: jump flags should compare the same day type (weekday vs weekend differences flag many routes), the stop-event accuracy tail, and the site's route files growing ~45 KB a day for MMI (trip detail). |
| 2026-11-25 | **Week republished; platform difference found; publishing restricted to CI.** The owner approved republishing Nov 18–24 with the current rules before launch (the 12 routes not tracked; Nov 18–19 get the fixed stop-event check), the one exception to "publish once". The first republish ran locally (Windows, Python 3.13) and passed every check, but Nov 21 and 22 each had one bus timepoint classed differently from CI (8,558 vs 8,557 on time on Nov 21): floating-point results differ in the last digit by platform, and a rare stop time sits on an on-time boundary. Local reruns are byte-identical to each other, and so are CI reruns, so this is platform, not randomness. Also found: dependencies were unpinned and CI moved from polars 2.1.0 to 2.2.0 on Nov 24 unrecorded. Fix: exact versions for every runtime dependency in `pipeline/constraints.txt` (used by all workflows), the runner image and Python pinned in every workflow (`ubuntu-26.04`, 3.12.16; `ubuntu-latest` already points at 26.04 and would move silently), the run record now lists the environment (Python, platform, numpy/polars/protobuf), and `daily` refuses to publish outside GitHub Actions (`--allow-local-publish` for emergencies). The workflow's date input takes several dates, and the week is republished from CI. |
| 2026-11-25 | **Week republished from CI (`0978744`, linux-x86_64, Python 3.12.16, numpy 2.5.5, polars 2.2.0, protobuf 7.36.2): the first week's figures of record.** All 7 days published in one dispatch (~10 min); every check passed, every file's SHA-256 matches its run record, and all 7 records list the same environment. Nov 21 and 22 match Monday's original CI run exactly (on time 8,557 and the earlier leave-one-out count), confirming the local difference was platform. Week (Nov 18–24): 49,579 scheduled on tracked routes, 49,566 judged; 10.8% unobserved (bus 6.3% of 36,706, Metrorail 9.0% of 2,260, Metromover 26.8% of 10,600); 1,508 canceled; 13 no data; bus on time 51.3% / early 18.2% / late 30.5% (127,591 timepoints). Stop-event accuracy with the fixed rule on every day: median 17.5–18.3 s, p90 44.9–45.7 s, max 528–3,103 s. Site redeployed with 7 days. R2: 358 MB (3.6%). |
| 2026-11-25 | **Which routes count is now automatic, and owner alerts added.** The real-time feed carries no list of its routes, so a scheduled route that never appears could be one the feed doesn't carry or service that didn't run. Swiftly's API has `GET /info/{agency}/routes` (the old docs link now returns 404; probed once with the key): 86 routes, IDs equal to GTFS route_ids. Compared with the week: all 77 observed routes are listed; the 40 unlisted scheduled routes were never observed (all already on the not-tracked list); 9 listed routes never reported (Miami Beach and Miami Gardens circulators). So "not listed" reliably means not tracked, "listed" doesn't guarantee reports. Owner's decisions: (1) the Worker saves the list daily at 09:15 UTC with the static GTFS (`swiftly/{agency}/routes/`), and a run uses the newest list fetched before its date was final, so reruns are reproducible and earlier dates keep their answer; unlisted routes are not tracked automatically; config `not_in_realtime_feed` keeps the listed-but-silent exceptions. (2) A not-tracked route joins automatically once ≥80% of its trips are observed on 3 consecutive days it runs (`auto_track_*`), and stays tracked; below that it waits for review (a partial tracker rollout would otherwise read as missing service). (3) A tracked route with no observations keeps counting as unobserved until reviewed, and the Overview shows the day's rate without it. (4) A not-tracked route is now left out whole: before, its reporting trips counted as observed and its missing ones were left out, which would have added only successes (no route was affected Nov 18–24). (5) Owner alerts, each raised once (`alerts` in the run record): tracked route not reporting, not-tracked route reporting, route joined, route added to or dropped from Swiftly's list, list stale over 48 h; the workflow fails after publishing so GitHub emails the owner, and the site still deploys. (6) Jump flags compare each route with its last day of the same type (weekday/Saturday/Sunday by its trips' calendar pattern), per route because holidays mix: on Thanksgiving 2026 Metrobus and Metrorail run Sunday service and Metromover weekday. Projected use: Swiftly 1 request/day; R2 ~30 PUTs and ~30 LISTs + ~30 GETs a month, ~14 KB a day (~5 MB a year), under 0.01% of every limit; the pipeline reads up to 14 earlier run records per date (~30 Class B). |
| 2026-11-25 | **Stop-event outliers explained; check fixed.** Of 123,365 stop events on Nov 24, 45 were off by over 5 minutes (0.04%). Two causes. (1) **Labels that contradict the GPS:** route 602's buses reported STOPPED_AT stops far ahead of their own position (at 4:56 AM bus 24503 said it was at its last stop, 31.9 km along, while its GPS put it at 13.6 km; it got there at 5:48), so the reference was wrong, not the estimate. The check now uses a STOPPED_AT report only when the stop it names is the trip's stop nearest the vehicle's GPS position; 3% of events drop out. Nov 23/24: median 18.2/18.1 s → 17.9/17.8 s, p90 45.6/45.4 s → 45.0/44.9 s, max 1,577/3,103 s → 1,577/1,458 s. (2) **Holding just outside the stop radius:** a route 27 bus stopped 40 m short of a stop at 6:36 PM, waited 24 minutes, and entered the 25 m radius at 7:00, so the estimated arrival is 24 minutes after the feed's STOPPED_AT. This is a real limit of radius-based arrivals and stays in the check; it doesn't affect on-time figures, which judge departures (the bus left at ~7:01 either way). The remaining maxima (route 36 on Nov 23, route 27 on Nov 24) are this case. |
| 2026-11-25 | **Vehicle positions every 20 s from Nov 27; raw retention 60 days; budget levels 80/90/95% (owner).** Measured: vehicles send a position every 10–11 s (580 vehicles polled 6 times 10 s apart: median 11 s between reports), so fetching once a minute kept one in six, and interpolating across ~60 s is most of the stop-time error (median 18 s, p90 45 s). 22.6% of the week's 127,591 on-time verdicts sit within 45 s of a window edge; simulated estimate noise moves the system rate ~0.9 points (one route over a week: ±0.9). Trip updates stay at 5 min: of 276 cancellations on Nov 24 only 6 were visible in a single snapshot (median 5.5 h). The collector fetches positions at :00, :20 and :40 from 2026-11-27 05:00 UTC (midnight ET; the cron run waits for the later slots; Cloudflare free plan: waiting isn't CPU time, 15 min wall time, 50 subrequests, a minute uses ≤ 13). Swiftly: 48 requests per 15 min, 96 if every fetch were retried (limit 180). The observed rule counts reports at most once per vehicle per minute (`n_report_minutes`), identical to before on 60 s data. Projection (VP archive 7 → ~21 MB/day, to be replaced by the measured size): with 60-day raw retention ~3.6 GB at 3 months and ~4.5 GB (45%) after a year; Class A ~146k/month (15%), Class B ~72k (0.7%). Budget levels moved from 40/50/70% to warn 80%, pause trip updates 90%, pause all 95% at the owner's request (a full pause stops nearly all growth). Before the switch, on-time verdicts rest on ~60 s brackets; days carry their accuracy figures, so the change is visible. |
| 2026-11-25 | **"Canceled, then ran."** 143 of 147 Nov 24 trips that the feed had marked canceled ran anyway (observed; counted as normal trips, which observed-wins already does). All 143, on 32 routes, were shown canceled for exactly 5.5 h and reinstated 2–14 h before their start (median 8.7 h): one batch, not individual buses. To show as context on the site (a count and a mark in trip lists), never in rates. |
| 2026-11-25 | **Dashboard reorganized (UI iteration 1, owner to judge on the local dev site).** The owner found the pages too crowded and wanted every figure checkable on its own. Inventory of user-facing data grouped by question (did trips run, were they on time, how long was the wait, how complete is the data), then: a metric registry (one definition per figure: meaning quoting the published thresholds, format, better direction, where it exists); controls in one row above what they change, with unavailable options shown disabled and the reason; chart or table by switch, never both; view state in the URL. Pages: Overview (one mode, four selectable tiles driving one trend chart, cancellations, routes to watch), Explore (any figure × service × breakdown × period), Routes (searchable, sortable, frequent filter with bunching and gaps), route pages in tabs (Summary, Trips, On time, Headways, Trip list), Data quality in tabs (Collection, Checks & alerts, Accuracy). Frequent routes and Feed health pages folded in (old links redirect). Site data schema 2 adds trip detail per window (on time by time of day and direction from the arrivals tables; cancellations by notice; "canceled, then ran") and a per-route trip list; a test checks the trip-table counts equal daily_metrics for every window. Republish of Nov 18–24 with the stop-label fix done from CI (alert: route 500 had 0 of 6 trips observed on Nov 22, and 11–33% on other days). |
| 2026-11-26 | **Domain connected; launch set for Nov 28.** The owner registered `miamitransitrecord.com` at Cloudflare and attached it to the Pages project as a custom domain (deploys still come only from `deploy-site.yml`; the repo is not connected to Pages). Checked: the site and its data files load on the domain and `noindex` still applies. `miami-transit-reliability.pages.dev` is retired as the address. Launch (§16) follows the first measured 20 s day: accuracy report and README numbers, then UI polish. |
| 2026-11-27 | **Cron runs start ~28 s late; 20 s slots now keep their spacing.** First 20 s day audited: 2,572 of 2,575 position fetches by 12:38 ET (3 timed out at 7:01 AM ET on Swiftly's side, after a retry each). But the :20 snapshot was byte-identical to :00 in 180 of 180 (13:00–16:00 UTC): `fetchedAt` shows the cron run starts 28.0–28.5 s after the minute (8–38 s on Nov 18, 28 s since Nov 22), so :00 and :20 fetched together and the run got 2 distinct snapshots a minute (at ~:28 and :40), not 3. Nothing double-counted (reports dedupe on their own timestamp). Fix: the slots shift by the measured start delay and stay 20 s apart (:28, :48, :08 of the next minute); keys still name the slot. Same Swiftly requests and R2 writes. Nov 27 is the first day at 20 s in name only; accuracy before/after must say so. Thanksgiving (Nov 26): the county schedule ran Sunday service (calendar exceptions), but listed the Coral Gables trolley (CGABLE, service `21`) as running; the city doesn't run it on Thanksgiving, the feed showed 11 stray reports from 5 vehicles, and the owner alert fired as designed (230 unobserved trips; 16.0% unobserved with them, 12.3% without). |
| 2026-11-27 | **Reviewed "didn't run" days (owner).** The owner chose to remove the Coral Gables Trolley's 230 Thanksgiving trips rather than count them unobserved: the city doesn't run it that day, and the county's schedule lacks the exception. `did_not_run` in config.yaml (route, date, reason, public source) removes a route's trips for a date before matching, as a schedule correction; the run record lists them, the independent schedule-count check adds them back, and reports naming those trips don't count as unknown trip IDs. Christmas Day 2026 entered ahead. Nov 26 to be republished from CI with this rule. Collector fix deployed 12:48 PM ET (version `9b36142b`): from the 12:49 PM minute, fetches at :28, :48 and :08, each snapshot distinct. |
| 2026-11-27 | **UI: plain-language headways and direction names (owner).** The owner asked that "n/a" for on time on trains, and bunching and long gaps in Explore, be explained for ordinary riders, and that directions stop showing as 0/1. Figures now show what they mean in plain sight under each chart title (Overview, Explore, route tabs), and every headway figure adds "What's a headway?". Bunched and long gaps use a worked example from the published thresholds (every 12 minutes: under 3 minutes apart, over 24 minutes). A disabled on-time tile says "Trains are judged by the time between them instead" and its ⓘ says why; the Routes table and Explore say the same. Directions are named from the schedule (`directions.py`): the headsign's destination when one covers 80% of trips (or two cover 90%), else the main last stop, else the compass direction; reviewed names in config.yaml win (Metrorail). 89 of 132 routes named, all tracked routes but 132, 207, 208 and 500, which show "Direction 1/2". Names go in `index.json`. |
| 2026-11-27 | **Low-coverage headway days left out of rankings; last-stop arrivals rarely measured.** (1) The owner questioned the Metromover inner loop's 74.6% long gaps (7-day ranking). It's an artifact: scheduled every 150 s, only 37-56% of its trips in the feed, so the cars that report look ~6 min apart (observed median ~362 s every day) and nearly every gap counted as long. Every one of its days was already flagged low coverage, but `frequent.json`'s 7-day window summed them anyway. Now low-coverage days stay in the daily rows (flagged in the route's table) but are left out of the window (`days_used`), the ranking and the daily chart; a route-direction with no other days isn't ranked. Inner loop: 0 of 7 days used; outer loop ~10% long gaps; Metrorail ~13%. (2) The Coral Gables Trolley has 2 timepoints per trip (first and last stop; Metrobus 7-10). First stops aren't judged, and on 113 of 156 Nov 25 trips tracking reached the second-to-last stop but not the last (likely the vehicle is relabeled to its next trip before arriving), so ~1 departure a day is judged: no rate. The same holds for buses: only 7% of Metrobus last-stop arrivals were measured on Nov 25 (vs 92% at middle timepoints), so bus on-time is in practice judged at middle timepoints. For the accuracy report; attributing the terminal arrival from the vehicle's next-trip reports is a possible later fix. |
| 2026-11-27 | **Last-stop arrivals continue past the feed's relabel; early at the last stop is on time.** Only 7% of Metrobus last-stop arrivals were measured (Nov 25), because the feed moves a vehicle to its next trip shortly before it reaches the end, and routes whose schedules have no mid-route timepoints (136, 302, 338, 400, 601, 602, CGABLE) had almost no judged departures. A track that ends short of the last stop now continues with the same vehicle's next reports (any label) for up to `continue_into_next_s` = 900 s, until one leaves the trip's shape; the usual cleaning and 180 s gap rules apply. Nov 25 reprocessed locally: last-stop arrivals judged 354 to 3,883 of 5,179; bus departures judged 19,876 to 23,425 (+18%); CGABLE 1 to 63; leave-one-out unchanged (16.9 to 17.1 s median). Checked against the vehicle's own STOPPED_AT report at that stop (2,117 of 3,529 recovered arrivals had one, almost all under the next trip's label): median difference 15 s, p90 67 s, 89% within 60 s. The owner decided early arrival at the last stop counts as on time (`early_ok_at_last_stop`): riders' goal is to arrive by a time, and everyone gets off there. First-stop departures (option 2) wait for a full 20 s day; judging at non-timepoint stops was rejected (the county doesn't hold buses to those times). |
| 2026-11-28 | **Audit; trip updates get 20 s per attempt.** Nov 27 published with no alerts: 6,715 observed, 778 unobserved (10.2%), 4,624 last stops reached by continuation, 24,470 bus stop checks. First 20 s data (from 12:48 PM ET Nov 27): leave-one-out median 6.5 s, p90 20.8 s (Nov 25: 17.1 / 47.7); STOPPED_AT check 8.2 / 23.9 s (17.3 / 44.8); full-day figures from Nov 28. Nov 27 UTC archives: VP 11.3 MB (3,719 snapshots, most at 20 s), TU 8.4 MB, under the ~21 MB/day projected; storage 408 MB (4.1%). Trip updates: 4 of 340 fetches on Nov 27 (12:45, 1:25, 2:25, 9:15 PM ET) got a 200 whose ~1 MB body didn't finish within 10 s on either attempt (0-1 a day before). Trip updates now allow 20 s per attempt (`timeoutMs`): same request count, no R2 change, and a 5-minute feed can't overlap its next fetch. Vehicle positions keep 10 s. |
| 2026-11-29 | **Last stop judged 150 m out; recoveries only from within 500 m (owner). Corrects 2026-11-27.** The first full 20 s day (Nov 28) reprocessed without and with the Nov 27 method: bus on time 53.3% before it, 50.9% with recovery and early counted early, 55.2% live, so the rise came from the early rule alone (an explanation given to the owner, that last-stop arrivals tend to be on time, was wrong: 37% by the strict rule). Two flaws: (1) 11.3% of recovered last-stop arrivals took over 2 min from 150 m to 25 m (1.7% of arrivals from the trip's own reports), median position about 60 m short, so terminal waits counted as late; (2) 82 of 3,051 recoveries began over 500 m away, one 33 km. The Nov 27 STOPPED_AT validation could not see (1), since those reports exist only at the stop, and used the same GPS. Now `last_stop_radius_m` 150 (never before leaving the previous stop) and `continue_max_short_m` 500. Nov 28 re-measured: 3,710 last-stop checks (70.0% on time, was 62.8%), 1,415 of them from next-trip reports; approaches over 2 min in the 150 m before the point of arrival 2.8%; bus on time 56.6% of 21,359 checks; stop-time accuracy unchanged (leave-one-out 6.3 s median, 19.0 s p90; Sat Nov 21 at 60 s: 17.3 / 46.6). Terminal waiting does not explain 601 and 602 (42.1% and 34.2% on time that day); whether their trip labels follow the timetable is untested. |

---

## 19. Research sources (2026-11-15)

- WLRN, Better Bus riders still waiting (Apr 2026): https://www.wlrn.org/transportation/2026-04-24/better-bus-promised-speed-riders-are-still-waiting
- Miami Today, route cuts saving $2M (Apr 2026): https://www.miamitodaynews.com/2026/04/15/bus-route-cuts-in-july-to-save-county-2-million/
- Planetizen, Better Bus Network hasn't delivered: https://www.planetizen.com/news/2026/04/137431-miami-promised-better-bus-network-riders-say-it-hasnt-delivered
- Miami-Dade Transit open data feeds: https://www.miamidade.gov/global/transportation/open-data-feeds.page
- Swiftly API key request form: https://docs.google.com/forms/d/e/1FAIpQLScy9Jye91QPSTS3WVEU-13es0A1rT9Ep5JhAmXUZEiop7fmIw/viewform
- Swiftly API use cases: https://swiftly.zendesk.com/hc/en-us/articles/43227501351437-API-Use-cases-Real-time-passenger-information-applications-and-integrations
- Mobility Database, Miami-Dade feed quality: https://mobilitydatabase.org/feeds/gtfs/mdb-331
- Chi Hack Night Ghost Buses: https://chihacknight.org/projects/2022/11/11/ghost-buses (repo: https://github.com/chihacknight/chn-ghost-buses)
- Next City, Transit Alliance Metrorail audit (2018): https://nextcity.org/urbanist-news/new-tool-is-tracking-delays-of-miami-trains-in-real-time
- wayline-miami: https://github.com/cscape/wayline-miami
- Cloudflare Workers limits: https://developers.cloudflare.com/workers/platform/limits
- Cloudflare Workers pricing: https://developers.cloudflare.com/workers/platform/pricing/
- Oracle Always Free resources: https://docs.oracle.com/iaas/Content/FreeTier/resourceref.htm
- GitHub additional product terms (Actions): https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features
- GTFS Realtime reference: https://gtfs.org/realtime/
- MobilityData GTFS validator: https://github.com/MobilityData/gtfs-validator

---

## 20. Checklist for a new session

1. Read this whole file.
2. Ask the user: has the API key been approved? Which phase or section is next? Fill in §18 with their answers.
3. Work only on that section, following §1. End with what changed, how it was tested, the UI checks left for the user, and caveats. Then stop.
