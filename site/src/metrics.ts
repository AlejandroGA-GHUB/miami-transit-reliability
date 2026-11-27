// Every figure the site can show, defined once: what it means, how to format it, which way is better, and where
// it exists. Pages build their controls from this list, so a metric is either selectable or shown disabled with
// the reason, never silently missing.
import { count, duration, pct } from "./format";
import type { HeadwayDay, Summary, Thresholds, TripDetailSummary } from "./types";

export type MetricGroup = "service" | "punctuality" | "waits" | "quality";

export const GROUP_LABEL: Record<MetricGroup, string> = {
  service: "Did the trip run?",
  punctuality: "Was it on time?",
  waits: "How long was the wait?",
  quality: "How complete is the data?",
};

export type MetricId =
  | "unobserved_rate"
  | "canceled_rate"
  | "observed_rate"
  | "canceled_then_ran"
  | "judged_share"
  | "on_time_rate"
  | "early_rate"
  | "late_rate"
  | "median_delay_s"
  | "bunching_rate"
  | "gap_rate"
  | "excess_wait_s";

/** Where a metric's numbers come from, which decides the views it supports. */
export type MetricSource =
  | "summary" // trip and on-time counts: daily, per window, per route, by time of day and direction
  | "trip_detail" // trip table only (last 30 days): totals, time of day, direction; no daily series
  | "route_daily" // per-route daily figures only
  | "headways"; // frequent route-directions only

export interface MetricDef {
  id: MetricId;
  label: string;
  group: MetricGroup;
  source: MetricSource;
  kind: "rate" | "count" | "seconds";
  better: "lower" | "higher";
  /** Only buses are judged on time; other modes are measured by headways. */
  busOnly?: boolean;
  /** One or two sentences shown behind the ⓘ marker, quoting the published thresholds. */
  about: string | ((t: Thresholds) => string);
}

/** What a headway is, in words for anyone. Shown wherever a headway figure is. */
export const HEADWAY_PLAIN =
  "A headway is the time between one bus or train and the next at the same stop. When service comes every few minutes, riders just show up instead of checking a timetable, so what matters is that vehicles come evenly spaced.";

/** Why Metrorail and Metromover have no on-time figure. */
export const NO_ON_TIME_PLAIN =
  "Metrorail and Metromover come every few minutes, so riders don't plan around a timetable, and the real-time feed doesn't tie each train to one scheduled trip. So trains aren't judged on time. They're judged by their headways instead: the time between one train and the next, and how often trains come bunched together or after a long gap.";

/** Why observed trips and on-time checks are different counts. Shown wherever an on-time figure is explained. */
export const ON_TIME_PLAIN =
  "Observed only means the bus was seen running the trip. To check it against the schedule, we also need the moment it passed a timed stop: one of the few stops along a route where the county's schedule sets a time. Each trip is checked at every timed stop it passes except the first, where buses wait before leaving. A check is skipped when the bus's location reports around that stop are too far apart to tell when it passed. Most routes have several timed stops, so they get more checks than trips. A few, like the express routes, have times only at their two ends, so they get at most one check per trip.";

/** The short version, for a disabled tile or option. */
export const NO_ON_TIME_SHORT = "Trains are judged by the time between them instead";

const EXAMPLE_MIN = 12; // a typical frequent route, for worked examples

function fraction(r: number): string {
  return ({ 0.25: "a quarter", 0.5: "half", 0.2: "a fifth" } as Record<number, string>)[r] ?? `${pct(r, 0)}`;
}

function times(r: number): string {
  return ({ 2: "twice", 3: "three times" } as Record<number, string>)[r] ?? `${r} times`;
}

export const METRICS: readonly MetricDef[] = [
  {
    id: "unobserved_rate",
    label: "Trips unobserved",
    group: "service",
    source: "summary",
    kind: "rate",
    better: "lower",
    about:
      "Scheduled trips that never appeared in the real-time feed and weren't canceled in it. This is an upper bound on trips that didn't run: a bus with its tracker off looks the same.",
  },
  {
    id: "canceled_rate",
    label: "Trips canceled",
    group: "service",
    source: "summary",
    kind: "rate",
    better: "lower",
    about: "Scheduled trips the feed marked canceled and that never ran.",
  },
  {
    id: "observed_rate",
    label: "Trips observed",
    group: "service",
    source: "summary",
    kind: "rate",
    better: "higher",
    about: (t) =>
      `Scheduled trips seen running in the real-time feed: reported in at least ${t.min_reports} different minutes while moving along the route.`,
  },
  {
    id: "canceled_then_ran",
    label: "Shown canceled, then ran",
    group: "service",
    source: "trip_detail",
    kind: "count",
    better: "lower",
    about:
      "Trips the feed showed as canceled at some point that ran anyway. They count as normal trips everywhere else; this is context for riders who saw the cancellation.",
  },
  {
    id: "on_time_rate",
    label: "On time",
    group: "punctuality",
    source: "summary",
    kind: "rate",
    better: "higher",
    busOnly: true,
    about: (t) =>
      `The share of stop checks where the bus left between ${minutes(t.on_time_early_s)} early and ${minutes(t.on_time_late_s)} late (at its last stop, arriving early is on time). A bus is checked at each timed stop it passes, so this counts stop checks, not trips. Buses only.`,
  },
  {
    id: "late_rate",
    label: "Late",
    group: "punctuality",
    source: "summary",
    kind: "rate",
    better: "lower",
    busOnly: true,
    about: (t) => `Stop checks where the bus left more than ${minutes(t.on_time_late_s)} after the schedule. Buses only.`,
  },
  {
    id: "early_rate",
    label: "Early",
    group: "punctuality",
    source: "summary",
    kind: "rate",
    better: "lower",
    busOnly: true,
    about: (t) =>
      `Stop checks where the bus left more than ${minutes(t.on_time_early_s)} before the schedule. A bus that leaves early can be missed by riders who arrive on time. Buses only.`,
  },
  {
    id: "median_delay_s",
    label: "Median delay",
    group: "punctuality",
    source: "route_daily",
    kind: "seconds",
    better: "lower",
    busOnly: true,
    about: "The middle delay at timed stops on a day (half the stop checks were later). One route at a time, by day.",
  },
  {
    id: "bunching_rate",
    label: "Bunched",
    group: "waits",
    source: "headways",
    kind: "rate",
    better: "lower",
    about: (t) =>
      `Buses or trains arriving almost together: the second one came less than ${fraction(t.bunch_ratio)} of the scheduled time behind the first (on a route scheduled every ${EXAMPLE_MIN} minutes, under ${EXAMPLE_MIN * t.bunch_ratio} minutes apart). The wait for the one after is usually long. Frequent routes only.`,
  },
  {
    id: "gap_rate",
    label: "Long gaps",
    group: "waits",
    source: "headways",
    kind: "rate",
    better: "lower",
    about: (t) =>
      `Waits between one bus or train and the next more than ${times(t.gap_ratio)} as long as scheduled (on a route scheduled every ${EXAMPLE_MIN} minutes, over ${EXAMPLE_MIN * t.gap_ratio} minutes). Frequent routes only.`,
  },
  {
    id: "excess_wait_s",
    label: "Excess wait",
    group: "waits",
    source: "headways",
    kind: "seconds",
    better: "lower",
    about:
      "How much longer the average rider waits than the schedule promises. Someone who shows up at a random time waits longer when vehicles bunch up and leave gaps, even if every trip runs. Frequent routes only.",
  },
  {
    id: "judged_share",
    label: "Trips judged",
    group: "quality",
    source: "summary",
    kind: "rate",
    better: "higher",
    about: (t) =>
      `Share of tracked trips the collector had enough data to judge. Below ${pct(t.min_day_coverage, 0)}, figures for the period are marked partial.`,
  },
];

export const METRIC = Object.fromEntries(METRICS.map((m) => [m.id, m])) as Record<MetricId, MetricDef>;
export const METRIC_IDS = METRICS.map((m) => m.id);

function minutes(s: number): string {
  const m = s / 60;
  return `${m} minute${m === 1 ? "" : "s"}`;
}

export function aboutText(m: MetricDef, t: Thresholds): string {
  return typeof m.about === "string" ? m.about : m.about(t);
}

/** A tile's ⓘ text: the metric's about, plus why on-time checks aren't one per observed trip. */
export function tileInfo(m: MetricDef, t: Thresholds): string {
  return m.group === "punctuality" ? `${aboutText(m, t)} ${ON_TIME_PLAIN}` : aboutText(m, t);
}

export function formatMetric(m: MetricDef, v: number | null | undefined): string {
  if (m.kind === "rate") return pct(v);
  if (m.kind === "seconds") return duration(v);
  return count(v);
}

/** The axis format: whole percents on rate charts. */
export function axisFormat(m: MetricDef): (v: number) => string {
  if (m.kind === "rate") return (v) => pct(v, 0);
  if (m.kind === "seconds") return (v) => duration(v);
  return (v) => count(Math.round(v));
}

type Countable = Partial<Summary & TripDetailSummary & HeadwayDay>;

/** The metric's value from any summary-like row (null when the row doesn't carry it or it can't be computed). */
export function valueOf(m: MetricDef, row: Countable | null | undefined): number | null {
  if (!row) return null;
  const v = (row as Record<string, unknown>)[m.id];
  return typeof v === "number" ? v : null;
}

/** The count and total behind a rate ("312 of 4,880"), for sorting rankings by either. */
export function countsOf(m: MetricDef, row: Countable | null | undefined): { n: number; of: number } | null {
  if (!row) return null;
  const pair = (n: number | undefined, of: number | undefined) => (n === undefined || of === undefined ? null : { n, of });
  switch (m.id) {
    case "unobserved_rate":
      return pair(row.unobserved, row.judged);
    case "canceled_rate":
      return pair(row.canceled, row.judged);
    case "observed_rate":
      return pair(row.observed, row.judged);
    case "on_time_rate":
      return pair(row.on_time, row.timepoints_judged);
    case "late_rate":
      return pair(row.late, row.timepoints_judged);
    case "early_rate":
      return pair(row.early, row.timepoints_judged);
    case "bunching_rate":
      return pair(row.bunched, row.headways);
    case "gap_rate":
      return pair(row.gaps, row.headways);
    default:
      return null;
  }
}

/** What the count and the total are called, for the "Sort by" options. */
export function countNames(m: MetricDef): { n: string; of: string } | null {
  switch (m.id) {
    case "unobserved_rate":
      return { n: "Unobserved trips", of: "Trips" };
    case "canceled_rate":
      return { n: "Canceled trips", of: "Trips" };
    case "observed_rate":
      return { n: "Observed trips", of: "Trips" };
    case "on_time_rate":
      return { n: "On-time stop checks", of: "Stop checks" };
    case "late_rate":
      return { n: "Late stop checks", of: "Stop checks" };
    case "early_rate":
      return { n: "Early stop checks", of: "Stop checks" };
    case "bunching_rate":
      return { n: "Bunched gaps", of: "Gaps measured" };
    case "gap_rate":
      return { n: "Long gaps", of: "Gaps measured" };
    default:
      return null;
  }
}

/** "312 of 4,880 trips" style detail behind a rate, when the row has the counts. */
export function basisOf(m: MetricDef, row: Countable | null | undefined): string | null {
  if (!row) return null;
  const trips = (n: number | undefined) => `${count(n)} of ${count(row.judged)} trips`;
  // On time counts stop checks, not trips: name both, so "57" next to "1,134 trips" doesn't read as missing data.
  const onTrips = row.observed !== undefined ? `, from ${count(row.observed)} observed trips` : "";
  const tps = (n: number | undefined) => {
    const judged = row.timepoints_judged ?? 0;
    if (valueOf(m, row) !== null || n === undefined) return `${count(n)} of ${count(judged)} stop checks${onTrips}`;
    // The rate is blank: say why instead of a "0 of 3" that reads like 0%.
    if (judged === 0) return `No stop checks${onTrips}`;
    return `Only ${count(judged)} stop check${judged === 1 ? "" : "s"}${onTrips}: too few for a rate`;
  };
  switch (m.id) {
    case "unobserved_rate":
      return row.judged !== undefined ? trips(row.unobserved) : null;
    case "canceled_rate":
      return row.judged !== undefined ? trips(row.canceled) : null;
    case "observed_rate":
      return row.judged !== undefined ? trips(row.observed) : null;
    case "on_time_rate":
      return row.timepoints_judged !== undefined ? tps(row.on_time) : null;
    case "late_rate":
      return row.timepoints_judged !== undefined ? tps(row.late) : null;
    case "early_rate":
      return row.timepoints_judged !== undefined ? tps(row.early) : null;
    case "judged_share":
      return row.judged !== undefined && row.scheduled !== undefined
        ? `${count(row.judged)} of ${count((row.scheduled ?? 0) - (row.not_tracked ?? 0))} tracked trips`
        : null;
    case "bunching_rate":
      return row.headways !== undefined ? `${count(row.bunched)} of ${count(row.headways)} gaps` : null;
    case "gap_rate":
      return row.headways !== undefined ? `${count(row.gaps)} of ${count(row.headways)} gaps` : null;
    default:
      return null;
  }
}
