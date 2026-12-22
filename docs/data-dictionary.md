# Data dictionary

The processed tables the pipeline publishes for each service day, and the run record that describes how
they were made. Every column below is in the files as published (checked against the 2026-11-18 output).
For how each value is computed and why, see `methodology.md` and `decisions.md`; for how accurate the estimates are, `accuracy-report.md`.

Four of the tables are offered on the site's Downloads page under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the raw feed isn't.

| Download | Table | Dates | Differences |
|---|---|---|---|
| Daily figures (CSV) | `daily_metrics` | all, in one file | without routes whose trips are all `not_tracked` |
| Bunching and gaps (CSV) | `headways` | all, in one file | adds `service_date` and `route_short_name` |
| The same two (Excel) | | all, in one file | fewer columns, readable names, percentages and minutes; explained on their Notes sheet |
| Trips (Parquet) | `trips` | one file per day | the published file, byte for byte |
| Stop times (Parquet) | `arrivals` | one file per day, the last 30 | without `vehicle_id`; the date is in the file name |

CSV decimals are rounded to 6 places. An empty cell is a null.

## Layout and conventions

```
processed/{agency}/
  trips/service_date=YYYY-MM-DD/part.parquet            one row per scheduled trip
  daily_metrics/service_date=YYYY-MM-DD/part.parquet    one row per route, plus system and mode totals
  arrivals/service_date=YYYY-MM-DD/part.parquet         one row per stop of each tracked trip
  headways/service_date=YYYY-MM-DD/part.parquet         one row per frequent route and direction
  unmatched_trips/service_date=YYYY-MM-DD/part.parquet  trips in the feed that aren't in the schedule
  runs/service_date=YYYY-MM-DD.json                     the run record (published last)
```

- **Service date.** A service day runs from its first scheduled trip to its last, so a trip at 1:10 AM can
  belong to the previous date. Tables without a `service_date` column take it from the folder name;
  Hive-aware readers (Polars `scan_parquet(..., hive_partitioning=True)`, DuckDB, Arrow) add it as a column.
- **Times** are UTC. Convert to `America/New_York` for local time.
- **IDs** (`trip_id`, `route_id`, `stop_id`, `vehicle_id`, `direction_id`, `route_type`, `service_id`) are
  strings, exactly as in the GTFS schedule or the real-time feed. `route_type` follows GTFS: `3` bus,
  `1` Metrorail, `0` Metromover.
- **Files** are Parquet (zstd). The run record lists the SHA-256 of each data file. Re-running a date with
  the same inputs, code and environment gives byte-identical files (an adjusted date is the exception, below).
  Published dates are made only by the project's workflows (GitHub's Linux runner, libraries pinned in `pipeline/constraints.txt`); another platform
  can differ in the last floating-point digit, enough to move a rare stop time across an on-time boundary.
- **Empty values.** A null means "not defined" (e.g. a rate with nothing to divide by), never zero.
- A date is republished only when a rule is corrected and its raw data still exists; the run record's
  `pipeline_version` says which code made a file. So far: Nov 18–24, 2026 on Nov 25, Nov 18–28 on Nov 29 (the
  last-stop rule), and Nov 18 – Dec 21 from Dec 22 (following the real run, and cancellations taken back before the
  start; both in `decisions.md`). Files made before that last correction have no `cancellation_withdrawn` column.
- A route left out later is removed from every published date by recalculating the stored
  tables; the run record's `adjustments` lists it. On those dates `accuracy` and the report counts under `arrivals`
  still include the route, and the totals' median and 90th percentile delays come from times rounded to the second.

## trips

One row per trip in the schedule version in effect that day, including routes the real-time feed doesn't
carry.

| Column | Type | Meaning |
|---|---|---|
| `service_date` | date | Service date. |
| `trip_id` | string | GTFS trip ID. |
| `route_id` | string | GTFS route ID. |
| `route_short_name` | string | Route name riders see (e.g. `77`, `MMO`). The site's route key. |
| `route_type` | string | GTFS route type. |
| `direction_id` | string | GTFS direction (`0` or `1`). |
| `service_id` | string | GTFS service (calendar) ID. |
| `start_utc` | datetime | Scheduled departure from the first stop. |
| `end_utc` | datetime | Scheduled arrival at the last stop. |
| `stop_count` | uint32 | Stops in the trip. |
| `n_reports` | uint32 | Distinct position reports for this trip on this date (a report repeated in later snapshots counts once). 0 if never seen. |
| `n_report_minutes` | uint32 | Reports counted at most once per vehicle per snapshot minute; the observed rule uses this. Equal to `n_reports` while positions were fetched every minute (before 2026-11-27). |
| `n_vehicles` | uint32 | Distinct vehicles that reported this trip. |
| `first_seen_utc` | datetime | First report time. Null if never seen. |
| `last_seen_utc` | datetime | Last report time. Null if never seen. |
| `stop_sequence_advance` | int32 | Highest minus lowest `current_stop_sequence` reported. Null if never seen. |
| `straight_line_m` | float64 | Straight-line distance between the first and last reported positions, in meters. Null if never seen. |
| `canceled_first_seen_utc` | datetime | Collector snapshot time at which trip updates first showed the cancellation that stood (the last one, if the trip was restored in between). Null if there was none. |
| `canceled_in_feed` | bool | Trip updates marked the trip canceled and didn't take it back before `start_utc`. |
| `cancellation_withdrawn` | bool | Trip updates marked the trip canceled, then listed it as scheduled again before `start_utc`. Never true together with `canceled_in_feed`. |
| `collector_coverage` | float64 | Share of the minutes from `start_utc` to `end_utc` in which the collector stored a readable vehicle-positions snapshot (0–1, 4 decimals). |
| `status` | string | One of `observed`, `canceled`, `unobserved`, `no_data`, `not_tracked` (below). |
| `seen_briefly` | bool | Had at least one report but didn't qualify as observed. |
| `schedule_sha256` | string | SHA-256 of the schedule zip the trip came from. |

**Status**, assigned in this order:

1. `not_tracked`: the route is left out of every rate (run record `route_scope.not_tracked`): it isn't in
   Swiftly's route list, or it's a config exception (`thresholds.not_in_realtime_feed`) that hasn't joined
   automatically. Every trip of the route gets this status, observed or not (`n_reports` still shows any
   reports). Before Nov 26, 2026 the route list wasn't collected and an observed trip stayed `observed`;
   none of the not-tracked routes had an observed trip on those dates.
2. `observed`: `n_report_minutes` ≥ `min_reports`, and the vehicle made progress (`stop_sequence_advance` ≥
   `min_stop_sequence_advance` or `straight_line_m` ≥ `min_straight_line_m`). Observed wins over a
   cancellation.
3. `canceled`: `canceled_in_feed`.
4. `no_data`: `collector_coverage` < `min_trip_collector_coverage`; the collector missed too much to judge.
5. `unobserved`: everything else. This means the trip didn't appear in the feed, which isn't proof it
   didn't run.

## daily_metrics

One row per route in the schedule, plus aggregate rows `ALL` (every tracked trip), `ALL_BUS` (route type
3), `ALL_RAIL` (1 and 2) and `ALL_MOVER` (0). Aggregate rows leave out `not_tracked` trips entirely and have
null `route_short_name` and `route_type`. Rows are ordered `ALL`, the mode rows, then routes by `route_id`.

| Column | Type | Meaning |
|---|---|---|
| `service_date` | date | Service date. |
| `route_id` | string | GTFS route ID, or an aggregate name. |
| `route_short_name` | string | Route name; null on aggregate rows. |
| `route_type` | string | GTFS route type; null on aggregate rows. |
| `scheduled` | uint32 | Trips scheduled (aggregates: tracked routes only). |
| `observed`, `canceled`, `unobserved`, `no_data`, `not_tracked` | uint32 | Trips with each status. |
| `judged` | uint32 | `scheduled − no_data − not_tracked`: trips the numbers speak for. |
| `unobserved_seen_briefly` | uint32 | Unobserved trips that did appear in the feed, too briefly to count. |
| `unobserved_rate` | float64 | `unobserved / judged`. Null when `judged` is 0. |
| `canceled_rate` | float64 | `canceled / judged`. |
| `observed_rate` | float64 | `observed / judged`. |
| `judged_share` | float64 | `judged / (scheduled − not_tracked)`. The site marks days under `min_day_coverage` as partial data. |
| `mean_trip_collector_coverage` | float64 | Mean `collector_coverage` over the row's trips. |
| `timepoints_judged` | uint32 | Timepoint departures judged for on-time (buses only, below). Null for a route with none; 0 on an aggregate row with none. |
| `on_time`, `early`, `late` | uint32 | Judged timepoints in each class. |
| `median_delay_s` | float64 | Median signed delay of the judged timepoints, in seconds (positive = late). |
| `p90_delay_s` | float64 | 90th percentile (nearest rank) of the signed delay. |
| `on_time_rate`, `early_rate`, `late_rate` | float64 | Class ÷ `timepoints_judged`. Null below `on_time_min_timepoints_for_rate` judged timepoints; the counts are kept. |

Rates over several days must be recomputed from summed counts, not by averaging daily rates.

## arrivals

Estimated stop times. One row per stop of every observed trip that could be tracked: the trip has a shape
and stop locations, and the vehicle with the most reports is used when several reported the trip. Ordered
by `trip_id`, `stop_sequence`.

| Column | Type | Meaning |
|---|---|---|
| `trip_id` | string | GTFS trip ID. |
| `route_id` | string | GTFS route ID. |
| `direction_id` | string | GTFS direction. |
| `vehicle_id` | string | The vehicle whose reports were used. |
| `stop_sequence` | int32 | GTFS stop sequence. |
| `stop_id` | string | GTFS stop ID. |
| `timepoint` | bool | The schedule holds vehicles to this stop (GTFS `timepoint = 1`, or no `timepoint` value but an exact time). |
| `is_first`, `is_last` | bool | First or last stop of the trip. |
| `stop_dist_m` | int32 | Stop's distance along the trip's shape, in whole meters. |
| `arrival_utc` | datetime | When the vehicle entered the `stop_radius_m` radius around the stop (at the last stop, when it came within `last_stop_radius_m`), interpolated between the reports on either side. Whole seconds. Null when the reports don't bracket it (e.g. the vehicle was already there when it started reporting). |
| `departure_utc` | datetime | When it left that radius. Whole seconds. Null when not bracketed. |
| `arrival_gap_s` | int32 | Seconds between the two reports that bracket `arrival_utc`. A larger gap means a less certain estimate. |
| `departure_gap_s` | int32 | Same, for `departure_utc`. |
| `scheduled_event_utc` | datetime | The scheduled time the stop is judged against: the departure, or the arrival at the last stop. |
| `uncertain` | bool | The judged event (`departure_utc`, or `arrival_utc` at the last stop) is missing or its gap exceeds `max_interp_gap_s`. |
| `otp_class` | string | `early`, `on_time` or `late`. Null where the stop isn't judged: not a timepoint, the first stop, not a bus route, or `uncertain`. |

Two values are left out because they follow exactly from the others:

- `event_utc` = `departure_utc`, or `arrival_utc` where `is_last`.
- `delay_s` = `event_utc − scheduled_event_utc`, in seconds (positive = late). At the last stop an early arrival is `on_time`; elsewhere `early` is a delay below
  `−on_time_early_s`; `late` is above `on_time_late_s`.

`otp_class` and the daily on-time counts are computed before times are rounded to whole seconds.
Recomputing the class from the stored times gives a different answer for events within half a second of
a boundary (28 of 19,079 judged timepoints on 2026-11-18). Use `otp_class` to match the published rates.

## headways

One row per route and direction whose scheduled headway is `frequent_max_headway_s` or better between
7 AM and 7 PM (`frequent_window_start_s`–`frequent_window_end_s` from the start of the service day). The
headways themselves cover the whole day.

| Column | Type | Meaning |
|---|---|---|
| `route_id`, `direction_id` | string | Route and direction. |
| `scheduled_headway_median_s` | float64 | Median over timepoints of each stop's median scheduled headway in the 7 AM–7 PM window. |
| `headways` | int64 | Observed headways kept: time between consecutive estimated departures at the same timepoint, leaving out each trip's first and last stops. Metrorail and Metromover cars reporting within `coupled_window_s` of each other count as one train. |
| `headways_excluded` | int64 | Headways left out because the collector missed a minute inside them, or a trip with no reliable estimate at that stop was scheduled within 5 minutes of them. |
| `observed_headway_median_s` | float64 | Median of the kept headways. |
| `bunched` | int64 | Kept headways under `bunch_ratio` × the scheduled headway nearby (median scheduled headway at that stop within 30 minutes). |
| `gaps` | int64 | Kept headways over `gap_ratio` × the scheduled headway nearby. |
| `excess_wait_s` | float64 | Average wait implied by the observed headways (Σh² ÷ 2Σh) minus the scheduled one, over each unbroken run of kept headways, weighted by the run's length. |
| `observed_share` | float64 | Observed ÷ (observed + unobserved + canceled) trips for the route and direction. |
| `bunching_rate`, `gap_rate` | float64 | `bunched / headways`, `gaps / headways`. Null when `headways` is 0. |
| `low_coverage` | bool | `observed_share` < `headway_min_observed_share`: gaps here mostly measure what the feed is missing rather than the service. |

## unmatched_trips

Trip IDs the vehicle-positions feed reported for this service date that the selected schedule doesn't
contain. Usually empty. Many rows suggest the wrong schedule version was selected, or the feed ran ahead
of a schedule change.

| Column | Type | Meaning |
|---|---|---|
| `trip_id` | string | Trip ID as reported. |
| `n_reports`, `n_report_minutes`, `n_vehicles`, `first_seen_utc`, `last_seen_utc`, `stop_sequence_advance`, `straight_line_m` | | As in `trips`. |

## Run record (`runs/service_date=D.json`)

| Field | Meaning |
|---|---|
| `agency`, `service_date` | What was processed. |
| `final` | The real-time data for the date was complete when processed. |
| `pipeline_version` | Git commit of the code. |
| `environment` | `python` version, `platform` and the versions of the numeric `packages` (numpy, polars, protobuf). Records from before Nov 25, 2026 don't have it. |
| `thresholds` | Every threshold used (from `pipeline/config.yaml`). |
| `schedule` | The schedule version used: object `key`, `sha256`, and `selection` (why it was chosen). |
| `observation_window_utc` | The span of real-time data read: first scheduled departure − 1 h to last scheduled arrival + 1 h. |
| `input_snapshots` | Snapshots read per feed and UTC day, within the window. |
| `collector` | Per feed: `expected` collector fetches in the window (vehicle positions every minute, and in 3 slots (:00, :20, :40) of every minute from 2026-11-27 05:00 UTC, each shifted by the cron run's start delay; trip updates every 5 minutes; from the collector's start), `captured` (stored), `failed` (fetch failed and was logged). Missing = expected − captured − failed. |
| `decode_failures` | Snapshots that couldn't be decoded. |
| `scheduled_trips`, `status_counts` | Trip totals, by status. |
| `did_not_run` | Reviewed days a route didn't run although the schedule lists it (config `did_not_run`): `route`, `trips` removed from the schedule, `reason`, `source`, and `before` when only trips scheduled to start before that local time were removed. Empty on most days. The `checks` count adds these trips back. |
| `unmatched_trip_ids` | Rows in `unmatched_trips`. |
| `routes_needing_review` | Routes with at least `review_zero_observation_min_judged` judged trips and none observed. |
| `route_scope` | Which routes counted (from Nov 25, 2026): `route_list` (the Swiftly route list used: `key`, `sha256`, `fetched_utc`, `short_names`; the newest one fetched before the date was final, or null), `not_in_route_list`, `config_not_tracked`, `candidate_shares` (observed ÷ judged trips for each route that could be left out, judged as if counted), `auto_tracked` (route → the date it joined automatically, carried forward), `not_tracked` (the routes left out). |
| `route_day_types` | Per route ID and aggregate row: `weekday`, `saturday` or `sunday`, the calendar pattern most of its trips follow that day. Jump flags compare each route with its last date of the same type. |
| `adjustments` | Changes made to the stored results after the date was published, if any: `action` (`remove_route`), `route`, `reason`, `pipeline_version` (the code that made the change). |
| `alerts` | Events for the owner, each raised once: `route_not_reporting`, `not_tracked_route_reporting`, `route_auto_tracked`, `route_list_added`, `route_list_removed`, `route_list_stale` (newest list fetched over 48 h before the date was final), `route_list_missing`. The nightly workflow fails after publishing when there are any, so GitHub emails the owner. |
| `arrivals` | Estimation counts: `trips_tracked`, `reports_kept`, reports dropped by reason (`off_shape`, `backward`, `jump`, `same_time`, `other_run`: not part of the run the vehicle was followed on), `trips_with_multiple_vehicles`, `trips_continued` (tracks that ended within `continue_max_short_m` of the last stop and continued with the vehicle's next reports), `last_stops_reached_by_continuation`, `stop_estimates`, `departures_estimated`, `events_uncertain`, `timepoints_judged`. |
| `frequent_route_directions` | Rows in `headways`. |
| `accuracy` | Stop-time checks against the vehicles' own reports (not independent): `leave_one_out` and `stopped_at_events`, each with `n`, `median_abs_s`, `p90_abs_s`, `max_abs_s`, `median_signed_s`, `median_bracket_s`. |
| `checks` | The daily run's data checks: `independent_scheduled_trips` (a separate count from the schedule's text files, which must equal `scheduled_trips`), `errors` (block publishing) and `flags` (routes whose unobserved rate moved sharply from `previous_date`, the route's last date of the same day type; before Nov 25, 2026, the day before). |
| `outputs` | SHA-256 of each data file. |
