# Collector

A Cloudflare Worker that stores Swiftly GTFS-RT snapshots in R2 unchanged. It does no parsing; all processing happens in `../pipeline`.

## Schedule (UTC cron triggers)

| Cron | Job | R2 operations per run |
|---|---|---|
| `* * * * *` | Vehicle positions in slots :00, :20 and :40 (once a minute before 2026-11-27 05:00 UTC; the run waits for the later slots, and when it starts late, all three shift by the delay to stay 20 s apart; keys name the slot, `fetchedAt` the real time); trip updates when minute % 5 == 0 | 1 GET (control state) + 3–4 PUTs |
| `7 * * * *` | Budget check: sum every object's size, write `control/{agency}/state.json` | 1 LIST per 1,000 objects + 2 PUTs |
| `15 9 * * *` | Static GTFS: conditional download, stored only if ETag/Last-Modified changed. Then Swiftly's route list (`/info/{agency}/routes`, one request), stored daily | 1 GET + 0–2 PUTs, + 1 PUT |
| `0 13 * * *` | Start the nightly chain (compaction, then processing and publishing) at 8 AM EST, once yesterday's service day is final; result in `control/{agency}/dispatch.json` | 1 PUT |

## R2 layout

```
raw/{agency}/{feed}/{YYYY-MM-DD}/{HHmmss}.pb        raw protobuf; heartbeat in custom metadata
raw/{agency}/{feed}/{YYYY-MM-DD}/{HHmmss}.err.json  written instead when a fetch fails
control/{agency}/state.json                          budget state the collector obeys
control/{agency}/usage/{YYYY-MM-DD}.json             latest budget report for the day
control/{agency}/dispatch.json                       last compaction dispatch: outcome, token expiry
gtfs/{agency}/fetched/{YYYY-MM-DDTHHmmssZ}.zip      static GTFS copies (pipeline dedupes by SHA-256)
gtfs/{agency}/latest.json                            validators of the last stored copy
swiftly/{agency}/routes/{YYYY-MM-DDTHHmmssZ}.json   Swiftly's route list, daily (~14 KB)
```

Every scheduled fetch leaves exactly one object (`.pb` or `.err.json`). A missing minute means the Worker didn't run.

## Budget guard

The R2 free tier is a hard cap (see `../CLAUDE.md`). Every hour, the budget check measures total bucket storage against 10 GB:

| Storage used | Level | Effect |
|---|---|---|
| ≥ 80% | `warn` | Logged as a `budget-alert` |
| ≥ 90% | `pause-trip-updates` | The collector stops storing trip updates |
| ≥ 95% | `pause-all` | The collector stops storing anything |

Levels set by the owner on 2026-11-25 (previously 40/50/70%). Projected use is ~45% after a year, so the warning leaves months to decide.

Pauses lift on their own once storage drops back below the threshold. If the control state can't be read, trip updates are paused.

## Commands

```sh
npm test               # unit tests (Vitest, in-memory R2)
npm run typecheck
npx wrangler deploy    # deploy (needs `npx wrangler login`)
npx wrangler secret put SWIFTLY_API_KEY
npx wrangler secret put GITHUB_TOKEN   # fine-grained, this repo only, Actions: read and write
npx wrangler tail      # live logs
```

The GitHub token expires (current one: 2027-02-16). From 14 days before, the dispatch log line is a warning and `dispatch.json` carries `tokenWarning`. If dispatch fails, the workflow's own 06:40 UTC schedule still compacts, just later.

Run locally against simulated R2: put `SWIFTLY_API_KEY=...` in `collector/.dev.vars` (gitignored), run `npm run dev`, then open `http://127.0.0.1:8787/__scheduled?cron=*+*+*+*+*`.
