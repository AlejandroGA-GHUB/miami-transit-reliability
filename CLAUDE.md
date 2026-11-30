# CLAUDE.md

How the numbers are made is in `docs/methodology.md`; why, in `docs/decisions.md`. Working rules for the maintainer's sessions, when present: @private/rules.md

## Rules
- Never read `.env`. Load it through `node --env-file=.env` or the pipeline's own loader, and never print its values.
- R2's free tier is a hard cap (10 GB storage, 1M Class A and 10M Class B operations per month; LIST counts as Class A). Swiftly's API allows 180 requests per 15 minutes, shared by everything that uses the key.
- Only publish measured numbers, and label accuracy as not independent.

## Layout
- `collector/`: Cloudflare Worker (TypeScript)
- `pipeline/`: Python package; tests in `pipeline/tests`
- `site/`: React + Vite dashboard
- `docs/`: methodology, decisions and data dictionary
- `scripts/`: one-off tools

## Commands
- Pipeline tests: `cd pipeline && pytest`; lint: `ruff check . && ruff format --check .`
- Collector tests: `cd collector && npm test && npm run typecheck`
- Site: `cd site && npm run typecheck && npm test && npm run build` (dev server: `npm run dev`; data in `site/public/data/` from `site-data`)
- Compaction: `cd pipeline && transit-pipeline --env-file ../.env compact [--dry-run] [--date YYYY-MM-DD]`
- Coverage: `cd pipeline && transit-pipeline --env-file ../.env coverage [--date YYYY-MM-DD] [--json]`
- Static GTFS: `cd pipeline && transit-pipeline --env-file ../.env archive-static`
- Static GTFS dedupe: `cd pipeline && transit-pipeline --env-file ../.env dedupe-static [--dry-run]`
- Retention: `cd pipeline && transit-pipeline --env-file ../.env prune [--dry-run]` (60-day raw archives)
- Daily run (local only): `cd pipeline && transit-pipeline --env-file ../.env run --date YYYY-MM-DD [--allow-partial]`
- Leave a route out of every published date: add it to `scope.not_in_realtime_feed`, push, then `gh workflow run remove-route.yml -f route=R -f reason="..."`. No raw data needed. Locally: `cd pipeline && transit-pipeline --env-file ../.env remove-route --route R --reason "..." --no-publish [--out DIR]`
- Site data (dashboard JSON and downloads from processed/): `cd pipeline && transit-pipeline --env-file ../.env site-data --out DIR [--from-dir LOCAL_OUT]`
- Nightly job (process, check, publish to R2): runs only in GitHub Actions. Re-publish dates by dispatching the Daily pipeline workflow (`gh workflow run daily-pipeline.yml -f date="D1 D2"`). Locally: `cd pipeline && transit-pipeline --env-file ../.env daily --date YYYY-MM-DD --no-publish [--out DIR]` (publishing locally is refused: results differ slightly by platform)
- Feed probe: `node --env-file=.env scripts/probe-feeds.mjs`
