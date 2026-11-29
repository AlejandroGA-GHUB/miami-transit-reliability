# Miami Transit Record

**Is Miami-Dade transit running as scheduled?** This project keeps an independent daily record of the county's
buses, Metrorail and Metromover. It saves the live vehicle positions around the clock, compares each day with the
published schedule, and shows the results at **[miamitransitrecord.com](https://miamitransitrecord.com)**.

> Not affiliated with Miami-Dade County or Swiftly.

## What it answers

| Question | What it measures | Covers |
|---|---|---|
| Did the trip show up? | Scheduled trips that never appeared in the live feed ("ghost buses"), and canceled trips | Bus, Metrorail, Metromover |
| Was it on time? | Arrivals and departures at the stops the schedule holds buses to: 1 minute early to 5 minutes late counts as on time | Bus |
| How long was the wait? | Time between vehicles on frequent routes: bunching, long gaps and extra waiting | Frequent routes, all modes |
| Can I trust the data? | How complete each day's recording is, and how accurate the estimated stop times are | Every day |

You can look at the whole system, one route or one direction, over a day, a week or a month.

## Reading the numbers

- **"Never appeared" isn't proof a trip didn't run.** A bus with a broken tracker looks the same. Metromover
  is affected most: the feed often shows fewer cars than scheduled.
- **On time uses a common US window, because the county's own definition is pending.** We've asked the county how
  it defines on time through a public records request. Until it answers, these rates shouldn't be compared with
  the county's figures. Trains aren't judged on time because the feed's trip labels don't follow their timetable.
- **Stop times are estimates** made from vehicle positions. Their accuracy is checked every day against the
  vehicles' own GPS, not by independent observers.
- **Every figure is measured,** never projected, and days with missing data are labeled.

## How it works

```mermaid
flowchart LR
  A["1. Record<br/>every 20 seconds"] --> B["2. Process<br/>every morning"] --> C["3. Publish<br/>to the website"]
```

1. **Record.** A small Cloudflare Worker saves the live vehicle positions every 20 seconds and trip updates every
   5 minutes, plus the county's schedule daily.
2. **Process.** Each morning, GitHub Actions matches yesterday's positions to the schedule, estimates when
   each vehicle reached each stop, and checks the results before saving them.
3. **Publish.** The website is rebuilt from the results.

Everything runs on free tiers (Cloudflare and GitHub).

## What's in here

| Folder | What it is |
|---|---|
| `collector/` | The Cloudflare Worker that records the feed (TypeScript) |
| `pipeline/` | The daily processing (Python) |
| `site/` | The website (React) |
| `.github/workflows/` | The daily automation |
| `docs/` | How the numbers are made |

## Read more

| If you want to know | Read |
|---|---|
| Exactly how each number is calculated | [Methodology](docs/methodology.md) |
| Why it works this way, and what we got wrong | [Decisions](docs/decisions.md) |
| How accurate the stop times are | [Accuracy report](docs/accuracy-report.md) |
| What every column means | [Data dictionary](docs/data-dictionary.md) |

## Try it

Run the tests (no account or key needed; Node and Python 3.12 or newer):

```sh
cd pipeline
python -m venv .venv && . .venv/Scripts/activate   # Windows Git Bash; .venv/bin/activate elsewhere
pip install -e ".[dev]" && pytest

cd ../collector && npm install && npm test
cd ../site && npm install && npm test
```

More commands are in [CLAUDE.md](CLAUDE.md). Processing real days needs your own copy of the recorder; see below.

## Use it for another city

You can, and the license allows it, but it isn't plug-and-play yet. You need your own accounts: a Swiftly API
key for the agency, Cloudflare and GitHub. The agency settings (feed, time zone, route lists, site text) are still
written for Miami in several files.

## Credits and license

The unobserved-trip method follows [Chi Hack Night's Ghost Buses](https://github.com/chihacknight/chn-ghost-buses).
Code: [MIT](LICENSE). Data downloads: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), credit "Miami Transit Record
(miamitransitrecord.com)".
