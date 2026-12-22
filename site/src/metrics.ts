// Every figure the site can show, defined once: what it means, how to format it, which way is better, and where
// it exists. Pages build their controls from this list, so a metric is either selectable or shown disabled with
// the reason, never silently missing.
import { count, duration, pct } from "./format";
import type { QA } from "./components/controls";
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
  /** One plain sentence, always in sight, quoting the published thresholds. */
  about: string | ((t: Thresholds) => string);
  /** Short questions and answers behind the ⓘ marker and "More about this figure". */
  more?: (t: Thresholds) => QA[];
}

/** Why Metrorail and Metromover have no on-time figure. */
export const NO_ON_TIME_PLAIN = "Metrorail and Metromover aren't judged on time.";
export const NO_ON_TIME_MORE: QA[] = [
  { q: "Why not?", a: "The live feed doesn't tie each train to one trip in the timetable, so there's nothing reliable to compare." },
  { q: "What's used instead?", a: "The wait between one train and the next: how often trains come bunched together, or after a long gap." },
];

/** What a headway is, in words for anyone. Shown wherever a headway figure is. */
function headwayParts(t: Thresholds): QA[] {
  return [
    { q: "What's a headway?", a: "The time between one bus or train and the next at the same stop." },
    {
      q: "Which routes?",
      a: `Frequent ones: scheduled every ${t.frequent_max_headway_s / 60} minutes or less between ${clock(t.frequent_window_start_s)} and ${clock(t.frequent_window_end_s)}, with a timed stop somewhere between their two ends.`,
    },
    { q: "Which days?", a: "Days when too few of a route's vehicles were in the feed are left out. The gaps would look longer than they were." },
  ];
}

/** What a stop check is, and why there isn't one per observed trip. Shown wherever an on-time figure is. */
function onTimeParts(): QA[] {
  return [
    {
      q: "What's a stop check?",
      a: "Buses are checked at timed stops: the few stops on a route where the county's schedule sets a time. One trip passes several, so most routes have more checks than trips.",
    },
    { q: "First and last stop", a: "The first stop isn't checked, because buses wait there before leaving. At the last stop, arriving early is on time." },
    {
      q: "Why isn't every trip checked?",
      a: "A check is skipped when the bus's location reports were too far apart to tell when it passed. A few routes, like 601 and 602, have timed stops only at their two ends, so they get one check per trip at most.",
    },
  ];
}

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
    about: "Scheduled trips that didn't show up in the live feed, or only briefly, and weren't canceled.",
    more: () => [
      {
        q: "Does that mean they didn't run?",
        a: "Not always. A bus with its tracker off, or logged into the wrong trip, looks the same.",
      },
      {
        q: "Could it miss some?",
        a: "Yes. A bus seen for only part of its trip counts as observed, even if it didn't finish.",
      },
    ],
  },
  {
    id: "canceled_rate",
    label: "Trips canceled",
    group: "service",
    source: "summary",
    kind: "rate",
    better: "lower",
    about: "Scheduled trips the live feed marked as canceled and that weren't seen running.",
    more: () => [
      {
        q: "What if a cancellation is taken back?",
        a: "If the feed restores the trip before its scheduled start, it isn't counted as canceled. This often happens overnight.",
      },
    ],
  },
  {
    id: "observed_rate",
    label: "Trips observed",
    group: "service",
    source: "summary",
    kind: "rate",
    better: "higher",
    about: "Scheduled trips seen running in the live feed.",
    more: (t) => [
      {
        q: "What counts as seen?",
        a: `The vehicle reported its position in at least ${t.min_reports} different minutes and moved along the route.`,
      },
      { q: "Did it run the whole way?", a: "Not necessarily. A bus seen for only part of its trip counts too." },
    ],
  },
  {
    id: "canceled_then_ran",
    label: "Shown canceled, then ran",
    group: "service",
    source: "trip_detail",
    kind: "count",
    better: "lower",
    about: "Trips the live feed showed as canceled and didn't restore before their start, but that ran anyway.",
    more: () => [
      { q: "How are they counted?", a: "As normal trips. They're shown here because riders who saw the cancellation may have given up on them." },
    ],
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
      `Stop checks where the bus left no more than ${minutes(t.on_time_early_s)} early or ${minutes(t.on_time_late_s)} late. Buses only.`,
    more: onTimeParts,
  },
  {
    id: "late_rate",
    label: "Late",
    group: "punctuality",
    source: "summary",
    kind: "rate",
    better: "lower",
    busOnly: true,
    about: (t) => `Stop checks where the bus was more than ${minutes(t.on_time_late_s)} late. Buses only.`,
    more: onTimeParts,
  },
  {
    id: "early_rate",
    label: "Early",
    group: "punctuality",
    source: "summary",
    kind: "rate",
    better: "lower",
    busOnly: true,
    about: (t) => `Stop checks where the bus left more than ${minutes(t.on_time_early_s)} early. Buses only.`,
    more: () => [{ q: "Why does early matter?", a: "Riders who come on time miss a bus that left early." }, ...onTimeParts()],
  },
  {
    id: "median_delay_s",
    label: "Median delay",
    group: "punctuality",
    source: "route_daily",
    kind: "seconds",
    better: "lower",
    busOnly: true,
    about: "The middle delay of the day: half the stop checks were later than this, half earlier.",
    more: onTimeParts,
  },
  {
    id: "bunching_rate",
    label: "Bunched",
    group: "waits",
    source: "headways",
    kind: "rate",
    better: "lower",
    about: (t) =>
      `Buses or trains that came almost together: under ${fraction(t.bunch_ratio)} of the scheduled time apart. On a route scheduled every ${EXAMPLE_MIN} minutes, that's under ${EXAMPLE_MIN * t.bunch_ratio} minutes.`,
    more: (t) => [{ q: "Why does it matter?", a: "After a bunch, the wait for the next one is usually long." }, ...headwayParts(t)],
  },
  {
    id: "gap_rate",
    label: "Long gaps",
    group: "waits",
    source: "headways",
    kind: "rate",
    better: "lower",
    about: (t) =>
      `Waits more than ${times(t.gap_ratio)} as long as scheduled. On a route scheduled every ${EXAMPLE_MIN} minutes, that's over ${EXAMPLE_MIN * t.gap_ratio} minutes.`,
    more: headwayParts,
  },
  {
    id: "excess_wait_s",
    label: "Excess wait",
    group: "waits",
    source: "headways",
    kind: "seconds",
    better: "lower",
    about: "How much longer the average rider waited than the schedule promises.",
    more: (t) => [
      { q: "Why would it be longer?", a: "When vehicles bunch up, gaps open behind them, so riders wait longer even if every trip runs." },
      ...headwayParts(t),
    ],
  },
  {
    id: "judged_share",
    label: "Trips judged",
    group: "quality",
    source: "summary",
    kind: "rate",
    better: "higher",
    about: "How many of the tracked trips we recorded enough data to judge.",
    more: (t) => [
      { q: "What lowers it?", a: `Gaps in our own recording. Below ${pct(t.min_day_coverage, 0)}, the period is marked as partial data.` },
    ],
  },
];

export const METRIC = Object.fromEntries(METRICS.map((m) => [m.id, m])) as Record<MetricId, MetricDef>;
export const METRIC_IDS = METRICS.map((m) => m.id);

/** Seconds after midnight to a clock time: 25200 -> "7 AM". */
export function clock(s: number): string {
  const h = Math.floor(s / 3600);
  return `${h % 12 === 0 ? 12 : h % 12} ${h < 12 ? "AM" : "PM"}`;
}

function minutes(s: number): string {
  const m = s / 60;
  return `${m} minute${m === 1 ? "" : "s"}`;
}

export function aboutText(m: MetricDef, t: Thresholds): string {
  return typeof m.about === "string" ? m.about : m.about(t);
}

/** The questions and answers behind a metric's one-line meaning. */
export function aboutParts(m: MetricDef, t: Thresholds): QA[] {
  return m.more?.(t) ?? [];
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
