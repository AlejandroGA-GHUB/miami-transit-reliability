# CLAUDE.md

The full design and decision log are in `docs/spec.md`. Read §1 (working agreement) and §18 (decision log) before starting work.

## Hard rules
- **R2 free tier is a hard cap:** 10 GB storage, 1M Class A ops, 10M Class B ops per month. Design for at most 50% of each. Show the projected usage before deploying anything that touches R2. LIST counts as Class A.
- **Swiftly API:** 180 requests per 15 minutes, shared by everything that uses the key.
- **Never read `.env`.** Load `API_KEY` through `node --env-file=.env` or a Wrangler secret, and never print it.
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
- Feed probe: `node --env-file=.env scripts/probe-feeds.mjs`
