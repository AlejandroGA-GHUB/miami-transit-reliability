// Shapes of the JSON written by `transit-pipeline site-data` (pipeline/src/transit_pipeline/site_data.py).
// The golden fixture in src/fixtures is checked against the pipeline by pipeline/tests/test_site_fixture.py.

export type Mode = "bus" | "rail" | "mover" | "other";
export type WindowKey = "1d" | "7d" | "30d";
/** One service date, "2026-11-27". */
export type DayKey = `${number}-${number}-${number}`;
/** Preset windows, plus the date the reader picked once its file is loaded (period.ts). */
export type ByPeriod<T> = Record<WindowKey, T> & { [date: DayKey]: T | undefined };
export type AggregateKey = "ALL" | "ALL_BUS" | "ALL_RAIL" | "ALL_MOVER";

/** Trip-status counts with rates recomputed from them. Rates are null when nothing could be judged. */
export interface TripSummary {
  scheduled: number;
  observed: number;
  canceled: number;
  unobserved: number;
  no_data: number;
  not_tracked: number;
  unobserved_seen_briefly: number;
  judged: number;
  unobserved_rate: number | null;
  canceled_rate: number | null;
  observed_rate: number | null;
  judged_share: number | null;
  days: number;
}

/** Trip counts plus on-time counts at timepoints (buses only). Rates are null below the minimum sample. */
export interface Summary extends TripSummary {
  timepoints_judged: number;
  on_time: number;
  early: number;
  late: number;
  on_time_rate: number | null;
  early_rate: number | null;
  late_rate: number | null;
}

export interface RouteRef {
  key: string;
  long_name: string | null;
  route_type: string | null;
  mode: Mode;
  tracked: boolean;
  file: string;
  /** direction_id -> what riders call it ("To Downtown Miami", "Northbound"); missing when the schedule can't say. */
  directions?: Record<string, string>;
}

export interface Thresholds {
  min_reports: number;
  min_stop_sequence_advance: number;
  min_straight_line_m: number;
  min_trip_collector_coverage: number;
  min_day_coverage: number;
  not_in_realtime_feed: string[];
  auto_track_min_observed_share?: number;
  auto_track_days?: number;
  on_time_early_s: number;
  on_time_late_s: number;
  on_time_route_types: string[];
  on_time_min_timepoints_for_rate: number;
  frequent_max_headway_s: number;
  frequent_window_start_s: number;
  frequent_window_end_s: number;
  bunch_ratio: number;
  gap_ratio: number;
  headway_min_observed_share: number;
  stop_radius_m: number;
  last_stop_radius_m?: number;
  max_interp_gap_s: number;
  off_shape_m: number;
  coupled_window_s: number;
  [other: string]: unknown;
}

export interface SiteIndex {
  schema_version: number;
  agency: string;
  timezone: string;
  first_date: string;
  latest_date: string;
  dates: string[];
  windows: Record<WindowKey, number>;
  trip_detail_days: number;
  time_of_day_bands: { band: string; label: string }[];
  routes: RouteRef[];
  thresholds: Thresholds;
  pipeline_version: string | null;
  accuracy_source: string | null;
}

export interface WindowOverview {
  start: string;
  end: string;
  days_expected: number;
  days_with_data: number;
  modes: Partial<Record<AggregateKey, Summary & { key: string }>>;
  routes: (Summary & { key: string })[];
}

export interface UnderReview {
  service_date: string;
  routes: string[];
  trips: number;
  unobserved_rate_without: number | null;
}

/** Events the pipeline raised for the owner (pipeline scope.route_alerts). */
export interface PipelineAlert {
  alert: string;
  route?: string;
  observed_share?: number;
  detail?: string;
}

/** Trip-table figures for a window: Summary plus cancellation notice and "canceled, then ran" (last 30 days). */
export interface TripDetailSummary extends Summary {
  canceled_then_ran: number;
  canceled_notice_1h_plus: number;
  canceled_notice_15_60m: number;
  canceled_notice_under_15m: number;
  canceled_after_start: number;
}

export interface TripDetail {
  totals: TripDetailSummary;
  time_of_day: (TripDetailSummary & { band: string; label: string })[];
  /** Route files only. */
  directions?: (TripDetailSummary & { direction_id: string | null })[];
}

export interface Overview {
  latest_date: string;
  rank_min_judged: number;
  /** Service dates the trip detail covers (at most index.trip_detail_days). */
  trip_detail_days: number;
  trip_detail: ByPeriod<Partial<Record<AggregateKey, TripDetail>>>;
  /** Latest day's tracked routes with no observed trips, counted as unobserved until reviewed. */
  under_review?: UnderReview | null;
  windows: ByPeriod<WindowOverview>;
  daily: { service_date: string; modes: Partial<Record<AggregateKey, Summary>> }[];
}

/** days/{date}.json: one service date, shaped like a window. */
export interface DayFile {
  service_date: DayKey;
  window: WindowOverview;
  trip_detail: Partial<Record<AggregateKey, TripDetail>>;
}

/** days/{date}-routes.json: that date's trip detail per route (last 30 days). */
export interface DayRoutes {
  service_date: DayKey;
  routes: Record<string, TripDetail>;
}

export interface DownloadFile {
  /** Path under the site data folder. */
  file: string;
  bytes: number;
}

export interface DownloadTable {
  rows: number;
  excel: DownloadFile;
  csv: DownloadFile;
}

/** downloads.json: what the Downloads page offers. */
export interface Downloads {
  first_date: string;
  latest_date: string;
  tables: { daily_figures: DownloadTable; bunching_and_gaps: DownloadTable };
  /** Stop times are offered for the most recent days only. */
  days: { date: string; trips: DownloadFile | null; stop_times: DownloadFile | null }[];
}

export interface HeadwayDay {
  service_date: string;
  direction_id: string | null;
  scheduled_headway_median_s: number | null;
  headways: number;
  headways_excluded: number;
  observed_headway_median_s: number | null;
  bunched: number;
  gaps: number;
  bunching_rate: number | null;
  gap_rate: number | null;
  excess_wait_s: number | null;
  observed_share: number | null;
  low_coverage: boolean;
}

export interface RouteDetail {
  key: string;
  long_name: string | null;
  mode: Mode;
  route_type: string | null;
  tracked: boolean;
  daily: (Summary & { service_date: string; median_delay_s: number | null; p90_delay_s: number | null })[];
  windows: ByPeriod<Summary | null>;
  trip_detail_days: number;
  trip_detail: ByPeriod<TripDetail | null>;
  /** Unobserved, canceled, and canceled-then-ran trips of the last trip_detail_days dates. */
  trip_list: TripListEntry[];
  headways: HeadwayDay[];
}

export type TripKind = "unobserved" | "canceled" | "canceled_then_ran";

export interface TripListEntry {
  service_date: string;
  trip_id: string;
  direction_id: string | null;
  start_local: string;
  kind: TripKind;
  seen_briefly: boolean;
  /** Seconds between the feed first showing the cancellation and the scheduled start (negative = after it). */
  notice_s: number | null;
}

export interface Frequent {
  latest_date: string;
  route_directions: {
    key: string;
    direction_id: string | null;
    mode: Mode;
    daily: Omit<HeadwayDay, "direction_id">[];
    window_7d: {
      days: number;
      /** Days counted: low-coverage days are left out (their gaps measure the feed, not the spacing). */
      days_used: number;
      headways: number;
      bunched: number;
      gaps: number;
      bunching_rate: number | null;
      gap_rate: number | null;
      low_coverage_days: number;
    };
  }[];
}

export interface CollectorFeed {
  expected: number;
  captured: number;
  failed: number;
  coverage: number | null;
}

export interface AccuracyStat {
  n: number;
  median_abs_s?: number;
  p90_abs_s?: number;
  max_abs_s?: number;
  median_signed_s?: number;
  median_bracket_s?: number;
}

export interface FeedHealth {
  daily: {
    service_date: string;
    collector: Record<string, CollectorFeed> | null;
    judged_share: number | null;
    decode_failures: number;
    unmatched_trip_ids: number | null;
    routes_needing_review: string[];
    /** `key` is the route riders know; `route_id` is the schedule's internal ID. */
    flags: { check: string; route_id: string; key: string; previous: number; previous_date?: string | null; today: number }[];
    alerts?: PipelineAlert[];
    accuracy: { source: string; leave_one_out: AccuracyStat; stopped_at_events: AccuracyStat } | null;
    schedule_sha256: string | null;
    pipeline_version: string | null;
  }[];
}
