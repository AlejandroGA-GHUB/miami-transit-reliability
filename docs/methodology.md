# Methodology

How every published number is made. Thresholds are referred to by their names in `pipeline/config.yaml`.
The values in effect for a day are copied into that day's run record (`thresholds`), so a past day can
always be read with the rules that made it. Column definitions are in `data-dictionary.md`; the reasons
behind the main choices, and what was measured, are in `decisions.md`.

## 1. Inputs

- **Real-time feed.** Miami-Dade's GTFS-Realtime feed, served by Swiftly. A Cloudflare Worker saves
  vehicle positions every 20 seconds (every minute before November 27, 2026) and trip updates every 5
  minutes, unchanged, as protobuf snapshots. Vehicles send a new position every 10–11 seconds, so faster
  fetching keeps more of them and sharpens every estimated stop time. A failed fetch is retried once and
  then logged as a failure, so a missed fetch is distinguishable from one nobody tried.
- **Schedule.** The county's GTFS zip, archived every day. Identical downloads are stored once, and each
  download is recorded as a sighting of that version.
- **Schedule version for a day.** Among the versions first seen by the end of the service date that have
  service on it, the most recently seen one (`published-by-date`). A new schedule therefore applies from
  its first service date, even while an older version still lists overlapping service. If no version seen
  by then covers the date, the newest covering version is used and the run record says
  `fallback-published-later`. This follows Chi Hack Night's Ghost Buses project.

## 2. Service days and time

- A service day's trips come from the GTFS calendar for that date. GTFS times are seconds from "noon minus
  12 hours" local time, which is midnight except on daylight-saving change days. Trips after midnight
  (e.g. `25:10:00`) belong to the previous service date.
- **Reviewed "didn't run" days** (`did_not_run` in `pipeline/config.yaml`): when the schedule lists a route on
  a day it publicly doesn't run (a holiday exception missing from the county's schedule), its trips that day
  are removed, as if the schedule had the exception. When service publicly starts late, only the trips
  scheduled to start before that time are removed. Each entry needs a public source, and the run record lists
  how many trips were removed.
- A day's real-time data is read from 1 hour before its first scheduled departure to 1 hour after its last
  scheduled arrival (the observation window). Real-time reports count for a service date only when their
  `start_date` is that date (a cancellation without a `start_date` counts too).
- A day is processed only once it is final: the window has ended, the hour holding its last snapshot is
  over, and the collector's 15-minute grace period has passed.

## 3. Trip status

Every scheduled trip gets exactly one status. They're checked in this order:

1. **Not tracked**: the route is left out of every rate, all of its trips together. The real-time feed
   doesn't send a list of the routes it covers, so a scheduled route that never appears could be one the
   feed doesn't carry or service that didn't run. Three inputs settle it (`scope.py`):
   - **Swiftly's route list**, saved daily from Nov 26, 2026. A route missing from it can't be in the
     feed, so it's not tracked. A run uses the newest list fetched before its date was final.
   - **Config exceptions** (`not_in_realtime_feed`): routes left out anyway, mostly city-run trolleys and
     circulators, including routes Swiftly lists but whose own vehicles don't report (such as route 500).
   - **Joining automatically.** A not-tracked route counts from the day it has at least
     `auto_track_min_observed_share` of its trips observed on `auto_track_days` consecutive days it runs,
     and stays counted. Below that (a partial rollout of trackers) it waits for review: counting it would
     measure the rollout, not the service.

   The whole route is in or out: counting only the trips that happened to report would add a route's
   successes to the rates and none of its misses.
2. **Observed**: the feed has at least `min_reports` distinct position reports for the trip, and the
   vehicle made progress: its reported stop sequence advanced by at least `min_stop_sequence_advance`, or
   its first and last positions are at least `min_straight_line_m` apart. A report repeated in later
   snapshots counts once, and reports count at most once per vehicle per minute, so "3 reports" means the
   trip was seen in at least 3 different minutes whether positions were fetched every minute or every 20 s.
   Three looks a minute still catch a few more brief appearances than one: Nov 28 and 29, 2026, cut down to
   one snapshot a minute, had unobserved rates 0.2 to 0.4 points higher, mostly on Metromover. Allow for that
   when comparing days before and after Nov 27, 2026.
3. **Canceled**: trip updates marked the trip `CANCELED` and didn't take it back before its scheduled start.
   Taking it back means listing the trip as `SCHEDULED` again; a trip that only disappears from trip updates
   stays canceled. If a trip is canceled, restored and canceled again, the notice riders got is counted from
   the last cancellation. Being observed overrides this.
4. **No data**: the collector captured less than `min_trip_collector_coverage` of the minutes in the
   trip's scheduled span. Left out of every rate rather than counted as unobserved.
5. **Unobserved**: anything else.

**Unobserved isn't "didn't run".** A vehicle with a broken GPS unit, logged into the wrong trip, or not
logged in at all looks the same. The measure is "scheduled service that didn't appear in the public feed",
which is what a rider using a real-time app experiences.

**Observed isn't "ran in full".** Three minutes of reports with some movement are enough, so a trip cut short
counts as observed. The unobserved rate is therefore neither an upper nor a lower limit on missed service. On
Dec 3, 15 and 20, 2026, 277 of 13,722 observed bus trips reached under 10% of their stops and were seen for under
a quarter of their scheduled minutes; counting them as missing would have moved the bus unobserved rate from 5.7%
to 7.6%.

**Rates**

- judged = scheduled − no data − not tracked
- unobserved rate = unobserved ÷ judged (canceled and observed rates the same way)
- judged share = judged ÷ (scheduled − not tracked): how much of the tracked schedule a number speaks
  for. Periods under `min_day_coverage` are labeled partial data.
- System and mode totals (`ALL`, `ALL_BUS`, `ALL_RAIL`, `ALL_MOVER`) leave not-tracked routes out
  entirely. Buses, Metrorail and Metromover are always reported separately as well, because the feed
  tracks them differently.
- Over several days, rates come from summed counts, never from averaging daily rates.

## 4. Estimated stop times

The feed reports positions, not stop times, so stop times are estimated for each observed trip:

1. **Vehicle.** If several vehicles reported the trip, the one with the most reports is used.
2. **Projection.** Each report is placed along the trip's GTFS shape. Reports more than `off_shape_m`
   from the shape are dropped. Where the shape passes the same place twice (loops, out-and-back), the
   vehicle's reported next stop picks the pass.
3. **Cleaning.** Reports are kept in time order and must move forward. A step back of up to
   `back_jitter_m` is GPS jitter and is flattened to no movement; a larger one is dropped. So is a report
   implying a speed over `max_speed_mps`, or one with the same timestamp as the previous report.
   Reports are followed from the first one. When that leaves reports behind the vehicle, the run with the
   most forward progress is looked for as well, starting from any report and under the same rules, and it is
   used if it gets farther. Progress across a gap over `max_interp_gap_s` doesn't count toward it.
4. **Crossings.** The arrival at a stop is when the vehicle entered a `stop_radius_m` radius around it,
   and the departure is when it left. Both are interpolated linearly between the report before and the
   report after the crossing.
5. **Gap.** Each estimate keeps the time between those two reports. Estimates with a gap over
   `max_interp_gap_s` are published but not used in on-time or headway metrics.
6. **The last stop.** Buses often wait in the terminal short of the stop itself, so the arrival at the last
   stop is when the vehicle came within `last_stop_radius_m` (150 m) of it, measured along the route and
   never before it left the previous stop. A real queue outside the
   terminal is forgiven too: the feed can't tell it from a layover.
7. **Past the relabel.** Near the end of a trip the feed usually moves the vehicle to its next trip before
   it reaches the last stop, so the trip's own reports stop short. A track that ends within
   `continue_max_short_m` (500 m) of the last stop without arriving continues with the same vehicle's next
   reports, whatever trip they're labeled with, for up to `continue_into_next_s` (15 minutes) and only
   while they stay on the trip's shape. The usual cleaning and gap rules apply. No independent source confirms these arrivals.

## 5. On time

- **Buses only** (`on_time_route_types`). In the feed, Metrorail and Metromover trip labels don't follow
  the timetable trip for trip, so those modes are measured by unobserved trips and headways instead.
- **Timepoints only**: the stops the schedule holds buses to.
- **Judged by departure.** A bus that leaves early is the one riders miss, and a bus that arrives early
  and waits is on time. The last stop is judged by arrival, and arriving early there counts as on time
  (`on_time_early_ok_at_last_stop`): everyone is getting off, so early is never a problem for riders.
- **First stop not judged.** Buses reposition around terminals before leaving, and minute-level GPS can't
  tell that from a departure.
- **Classes.** Delay = estimated event − scheduled event. Early: more than `on_time_early_s` early. Late:
  more than `on_time_late_s` late. On time: anything in between.
- **Minimum sample.** A rate needs at least `on_time_min_timepoints_for_rate` judged timepoints. Below
  that, only the counts are shown.
- **Not comparable with official figures.** The window used (1 minute early to 5 minutes late) is a
  common US convention. Miami-Dade's official on-time definition hasn't been confirmed, so these rates
  shouldn't be compared with the county's published figures.

## 6. Headways (frequent routes)

- **Frequent routes.** A route and direction is frequent when its median scheduled headway between 7 AM
  and 7 PM is `frequent_max_headway_s` or better. That median is taken per stop at timepoints, then over
  the stops.
- **Headways.** The time between consecutive estimated departures at the same timepoint, through the whole
  day. Each trip's first and last stops are left out (layovers; nobody boards at the end). Metrorail and
  Metromover cars that report within `coupled_window_s` of each other count as one train.
- **Excluded headways.** A headway is left out when the collector missed any minute inside it, or when a
  trip without a reliable estimate at that stop (no data, or observed without a usable estimate) was
  scheduled within 5 minutes of it. In those cases the true headway can't be known.
- **Bunched and gaps.** A headway is bunched when it's under `bunch_ratio` × the scheduled headway at that
  stop around that time (the median within 30 minutes). It's a gap when it's over `gap_ratio` × that
  scheduled headway.
- **Excess wait.** For a rider arriving at random, the average wait is Σh² ÷ 2Σh. Excess wait is the
  observed average wait minus the scheduled one, computed over each unbroken run of kept headways and
  weighted by the run's length.
- **Low coverage.** Headways describe vehicles seen in the feed, so a missing vehicle looks like a gap.
  Rows whose observed share (observed ÷ judged trips) is under `headway_min_observed_share` are flagged as
  low coverage. Their gaps mostly measure what the feed is missing.

## 7. Accuracy of estimated stop times

There are no independent field observations. Two checks run every day
against the vehicles' own reports. They measure the estimation method, not GPS error and not a vehicle
logged into the wrong trip. **Every published accuracy figure says it isn't independent.**

1. **Leave one out.** Hide each interior report of a track, estimate its time from the reports on either
   side at its position along the shape, and compare with the real time. Only points where the vehicle
   moved at least 50 m between the neighbors count, and only when the neighbors are at most
   2 × `max_interp_gap_s` apart. Those neighbors are twice the normal spacing apart (about 40 seconds;
   2 minutes before Nov 27, 2026), so this overstates the error of normal estimates.
2. **Stop events.** For each stop visit where the vehicle reported `STOPPED_AT`, hide the first such
   report, estimate the arrival at that stop from the rest of the track, and compare. Only fresh arrivals
   count: the report before must still be short of the stop radius. Otherwise the comparison measures how
   long the vehicle had already been waiting there, not the estimate. The report comes at or after the
   true arrival, so a small negative median is expected. First stops are skipped (layovers).

The figures are the median and 90th percentile of the absolute error, the maximum, the median signed
error and the number of comparisons. They are reported per day in the run record and on the Data quality
page (Accuracy tab).

## 8. Checks before publishing

Each night, every unpublished final date is processed and checked before anything is uploaded:

- **Errors** (block publishing): the scheduled trip count must equal an independent count from the
  schedule's text files, made without the pipeline's GTFS code. Also: no trip ID twice, no unknown status,
  the judged share column present, and a system-wide row in the daily metrics.
- **Flags** (published, listed for review): a route whose unobserved rate moved by more than
  `unobserved_rate_jump_points` from the route's last day with the same kind of service (weekday, Saturday
  or Sunday, from the calendar pattern of its trips; per route, since holidays mix), with both days at
  least `jump_min_judged_trips` judged trips. The run record also lists routes with judged trips but none
  observed (`routes_needing_review`).
- **Alerts for the owner** (published, then the run fails so GitHub emails the owner): the first day a
  tracked route has no trips observed, a not-tracked route starts reporting, a route joins automatically,
  or Swiftly's route list adds or drops a route or stops updating. A tracked route with no trips observed
  keeps counting as unobserved until reviewed, and the site shows the day's rate without it.
- **Collector coverage.** The nightly job fails visibly when the previous UTC day's coverage is under
  `min_day_coverage`.
- **Publishing.** Each uploaded file is read back and its SHA-256 compared before the run record, which
  lists every file's hash, is uploaded last. A date without a run record isn't published.
- **Reproducible.** Re-running a date with the same inputs, code and environment gives byte-identical
  files. The run record names the code version, the environment (Python, platform, library versions), the
  schedule version and every threshold. A date is never replaced by a rerun that has less of its raw data than
  the published version had. A route left out after publishing is removed from the stored results instead
  (`remove_route.py`), and the run record's `adjustments` says so. Only the project's workflows publish, on GitHub's Linux runner with
  pinned libraries: floating-point results can differ in the last digit on another platform, which can move
  a rare stop time across an on-time boundary.

## 9. Known limitations

- Everything depends on the public feed as published, which may differ from the county's internal data.
- Unobserved isn't the same as "didn't run", and observed isn't the same as "ran in full" (section 3).
- Metromover inner loop (MMI): the feed often shows fewer cars than the schedule needs. On Nov 18–19,
  cars reporting at once were 0.17–0.85 of the cars the schedule had in service, varying by hour and by
  day; the outer loop (MMO) was mostly 0.8–1.07. The cars that do report cover trips at the scheduled
  rate, so the missing trips are cars absent from the feed. The feed can't tell a car that didn't run from
  one that ran without reporting, so MMI's unobserved rate mostly measures feed coverage. Its headway rows
  are flagged as low coverage.
- Coral Gables Trolley (CGABLE): 31% of its trips were unobserved over Nov 18 – Dec 21, 2026 (26% to 43% each day),
  about five times the rate of all buses. On the two weekdays checked hour by hour (Dec 3 and 15), fewer trolleys
  were reporting than the schedule had in service in most hours. As with the inner loop, the feed can't tell a
  trolley that didn't run from one that ran without reporting. It counts in the bus figures: without it, the bus
  unobserved rate over those days would be 5.4% instead of 6.3%.
- Stop times are estimated from reports about 20 seconds apart (a minute before Nov 27, 2026). Accuracy is
  measured against the same GPS (section 7).
- On-time uses a common US window, not a confirmed county definition (section 5).
- Some schedules have timepoints only at the two ends of each trip (routes 136, 302, 338, 400, 601, 602 and
  the Coral Gables Trolley). The first stop isn't judged, so those routes are judged only by arrival at
  their last stop.
- Collector outages reduce coverage. Affected trips are "no data", and affected headways are left out.

## Credit

The unobserved-trip method, including choosing the schedule version in effect each day, follows Chi Hack
Night's [Ghost Buses](https://github.com/chihacknight/chn-ghost-buses) project in Chicago.
