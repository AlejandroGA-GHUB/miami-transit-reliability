# CLAUDE.md

The full design and decision log are in `docs/spec.md`. Read §1 (working agreement) and §18 (decision log) before starting work.

## Hard rules
- **R2 free tier is a hard cap:** 10 GB storage, 1M Class A ops, 10M Class B ops per month. Design for at most 50% of each. Show the projected usage before deploying anything that touches R2. LIST counts as Class A.
- **Swiftly API:** 180 requests per 15 minutes, shared by everything that uses the key.
- **Never read `.env`.** It holds `SWIFTLY_API_KEY`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY`. Load them through `node --env-file=.env` (or the pipeline's own loader) or as secrets, and never print them.
- $0 infrastructure: only Cloudflare free tier (Workers, R2, Pages) and GitHub free tier.
- Work one phase at a time (spec §15). Stop after each phase and report what changed, how it was tested, and any caveats.
- Claude commits at meaningful checkpoints (conventional messages, no attribution trailers). Only the user pushes.
- No browser automation for UI testing.
- Only publish measured numbers.

## Layout
- `collector/`: Cloudflare Worker (TypeScript)
- `pipeline/`: Python package; tests in `pipeline/tests`
- `site/`: React + Vite dashboard
- `docs/`: spec and methodology
- `scripts/`: one-off tools

## Commands
- Pipeline tests: `cd pipeline && pytest`; lint: `ruff check . && ruff format --check .`
- Collector tests: `cd collector && npm test && npm run typecheck`
- Site: `cd site && npm run typecheck && npm test && npm run build` (dev server: `npm run dev`; data in `site/public/data/` from `site-data`)
- Compaction: `cd pipeline && transit-pipeline --env-file ../.env compact [--dry-run] [--date YYYY-MM-DD]`
- Coverage: `cd pipeline && transit-pipeline --env-file ../.env coverage [--date YYYY-MM-DD] [--json]`
- Static GTFS: `cd pipeline && transit-pipeline --env-file ../.env archive-static`
- Static GTFS dedupe: `cd pipeline && transit-pipeline --env-file ../.env dedupe-static [--dry-run]`
- Retention: `cd pipeline && transit-pipeline --env-file ../.env prune [--dry-run]` (90-day raw archives)
- Daily run (local only): `cd pipeline && transit-pipeline --env-file ../.env run --date YYYY-MM-DD [--allow-partial]`
- Site data (dashboard JSON from processed/): `cd pipeline && transit-pipeline --env-file ../.env site-data --out DIR [--from-dir LOCAL_OUT]`
- Nightly job (process, check, publish to R2): runs only in GitHub Actions. Re-publish dates by dispatching the Daily pipeline workflow (`gh workflow run daily-pipeline.yml -f date="D1 D2"`). Locally: `cd pipeline && transit-pipeline --env-file ../.env daily --date YYYY-MM-DD --no-publish [--out DIR]` (publishing locally is refused: results differ slightly by platform)
- Feed probe: `node --env-file=.env scripts/probe-feeds.mjs`
