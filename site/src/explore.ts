// What Explore can show for each choice of metric, scope, breakdown and period, and the figures themselves.
// Pure functions over the loaded site files, so every combination is testable without rendering.
import { addDays, compareRouteKeys, directionLabel, MODE_LABEL } from "./format";
import { isDay, isSingleDay, PERIOD_LABEL, PERIODS, periodLabel, windowOf, type Period } from "./period";
import { basisOf, countsOf, METRIC, type MetricDef, type MetricId, valueOf } from "./metrics";
import { routeHref } from "./router";
import type { BarGroup, DailySeries, ResultData } from "./components/MetricResult";
import type { AggregateKey, DayKey, Frequent, Mode, Overview, RouteDetail, SiteIndex, WindowKey } from "./types";

export type ScopeKey = "ALL" | "ALL_BUS" | "ALL_RAIL" | "ALL_MOVER" | "modes" | "routes";
export type By = "day" | "time_of_day" | "direction" | "ranking";
export { PERIOD_LABEL, PERIODS, periodLabel, type Period };

export const SCOPES: ScopeKey[] = ["ALL", "ALL_BUS", "ALL_RAIL", "ALL_MOVER", "modes", "routes"];
export const BYS: By[] = ["day", "time_of_day", "direction", "ranking"];
/** Rankings sort by the rate, the count behind it, or the total it's out of. */
export type RankSort = "rate" | "count" | "total";
export type SortDir = "desc" | "asc";
export const RANK_SORTS: RankSort[] = ["rate", "count", "total"];
export const MAX_ROUTES = 3;

export const SCOPE_LABEL: Record<ScopeKey, string> = {
  ALL: "All tracked service",
  ALL_BUS: "Metrobus",
  ALL_RAIL: "Metrorail",
  ALL_MOVER: "Metromover",
  modes: "Compare modes",
  routes: "Pick routes",
};
export const BY_LABEL: Record<By, string> = {
  day: "By day",
  time_of_day: "By time of day",
  direction: "By direction",
  ranking: "Rank routes",
};

const MODE_KEYS: { key: AggregateKey; mode: Mode }[] = [
  { key: "ALL_BUS", mode: "bus" },
  { key: "ALL_RAIL", mode: "rail" },
  { key: "ALL_MOVER", mode: "mover" },
];
export const MODE_SERIES_COLOR: Record<string, string> = {
  ALL: "--series-1",
  ALL_BUS: "--series-1",
  ALL_RAIL: "--series-2",
  ALL_MOVER: "--series-3",
};
/** Route slots keep their color while selected: removing one route doesn't repaint the others. */
export const SLOT_COLOR = ["--series-1", "--series-2", "--series-3"];

export interface ExploreState {
  metric: MetricId;
  scope: ScopeKey;
  /** MAX_ROUTES slots; "" = empty slot. */
  routes: string[];
  period: Period;
  by: By;
  /** Rankings only. Default: by the rate, worst first. */
  sort?: RankSort;
  dir?: SortDir;
}

/** The ranking's order: the reader's choice, else worst first. */
export function rankDir(s: ExploreState, m: MetricDef): SortDir {
  return s.dir ?? (m.better === "lower" ? "desc" : "asc");
}

/** Which route page tab shows a metric. */
function routeTab(m: MetricDef): string {
  if (m.group === "punctuality") return "ontime";
  if (m.group === "waits") return "headways";
  return "trips";
}

export interface ExploreData {
  index: SiteIndex;
  overview: Overview;
  frequent?: Frequent | null;
  routeFiles: Record<string, RouteDetail | undefined>;
}

function selectedRoutes(s: ExploreState): string[] {
  return s.routes.filter(Boolean);
}

function directionNames(index: SiteIndex, key: string | undefined): Record<string, string> | undefined {
  return key === undefined ? undefined : index.routes.find((r) => r.key === key)?.directions;
}

function routeMode(index: SiteIndex, key: string): Mode | undefined {
  return index.routes.find((r) => r.key === key)?.mode;
}

/** Why a metric can't be shown for this scope at all (shown on the metric option). */
export function metricUnavailable(m: MetricDef, s: ExploreState, index: SiteIndex): string | undefined {
  if (m.busOnly && (s.scope === "ALL_RAIL" || s.scope === "ALL_MOVER")) return "buses only";
  const routes = selectedRoutes(s);
  if (m.busOnly && s.scope === "routes" && routes.length > 0 && routes.every((k) => routeMode(index, k) !== "bus")) {
    return "buses only";
  }
  if (m.source === "route_daily" && s.scope !== "routes") return "pick a route";
  if (m.id === "excess_wait_s" && s.scope !== "routes") return "pick a route";
  return undefined;
}

/** Why a breakdown can't be shown for this metric and scope (shown on the breakdown option). */
export function byUnavailable(by: By, m: MetricDef, s: ExploreState): string | undefined {
  const routes = selectedRoutes(s);
  switch (by) {
    case "day":
      if (m.source === "trip_detail") return "no daily figures";
      if (m.source === "headways" && s.scope !== "routes") return "pick a route";
      if (m.source === "headways" && routes.length > 1) return "one route at a time";
      return undefined;
    case "time_of_day":
      if (m.source === "route_daily" || m.source === "headways") return "by day only";
      return undefined;
    case "direction":
      if (s.scope !== "routes") return "pick a route";
      if (m.source === "route_daily" || m.source === "headways") return "by day only";
      return undefined;
    case "ranking":
      if (s.scope === "routes" || s.scope === "modes") return "choose all service or one mode";
      if (m.source === "trip_detail" || m.source === "route_daily" || m.id === "excess_wait_s") return "not ranked";
      if (m.id === "judged_share") return "not ranked";
      return undefined;
  }
}

/** Why a period can't be used with this breakdown. */
export function periodUnavailable(p: Period, by: By): string | undefined {
  if (by !== "day" && p === "all") return "by day only";
  return undefined;
}

/** Applies a choice. One day has no trend, so choosing a single day moves "By day" to the nearest other
 * breakdown, and choosing "By day" widens a single day to 30. Figures that exist only by day stay: they show
 * that day's values. */
export function choose(s: ExploreState, next: Partial<ExploreState>): ExploreState {
  const out = { ...s, ...next };
  if (out.by !== "day" || !isSingleDay(out.period)) return out;
  if (next.by === "day") return { ...out, period: "30d" };
  const other = BYS.find((b) => b !== "day" && !byUnavailable(b, METRIC[out.metric], out));
  return other ? { ...out, by: other } : out;
}

/** Moves an impossible combination to the nearest possible one, so the view always shows something. */
export function normalize(s: ExploreState, index: SiteIndex): ExploreState {
  let next = { ...s, routes: [...s.routes, "", "", ""].slice(0, MAX_ROUTES) };
  const m = METRIC[next.metric];
  if (metricUnavailable(m, next, index)) next = { ...next, metric: "unobserved_rate" };
  const metric = METRIC[next.metric];
  if (byUnavailable(next.by, metric, next)) {
    const by = BYS.find((b) => !byUnavailable(b, metric, next));
    if (by) next = { ...next, by };
  }
  if (periodUnavailable(next.period, next.by)) next = { ...next, period: "30d" };
  return next;
}

/** Dates of the period, oldest first. */
export function periodDates(index: SiteIndex, p: Period): string[] {
  if (p === "all") return index.dates;
  if (isDay(p)) return index.dates.filter((d) => d === p);
  const days = p === "1d" ? 1 : p === "7d" ? 7 : 30;
  const start = addDays(index.latest_date, -(days - 1));
  return index.dates.filter((d) => d >= start);
}

interface ScopeItem {
  id: string;
  label: string;
  color: string;
  aggregate?: AggregateKey;
  route?: string;
}

export function scopeItems(s: ExploreState): ScopeItem[] {
  if (s.scope === "modes") {
    return MODE_KEYS.map(({ key, mode }) => ({ id: key, label: MODE_LABEL[mode], color: MODE_SERIES_COLOR[key]!, aggregate: key }));
  }
  if (s.scope === "routes") {
    return s.routes
      .map((k, slot) => ({ k, slot }))
      .filter(({ k }) => k)
      .map(({ k, slot }) => ({ id: k, label: `Route ${k}`, color: SLOT_COLOR[slot]!, route: k }));
  }
  return [{ id: s.scope, label: SCOPE_LABEL[s.scope], color: MODE_SERIES_COLOR[s.scope]!, aggregate: s.scope }];
}

/** Headway counts over some dates. Low-coverage days are left out: their gaps measure the feed, not the spacing. */
export function sumHeadways(days: { service_date: string; headways: number; bunched: number; gaps: number; low_coverage: boolean }[], dates: string[]) {
  const use = days.filter((h) => !h.low_coverage && dates.includes(h.service_date));
  const headways = use.reduce((a, h) => a + h.headways, 0);
  const bunched = use.reduce((a, h) => a + h.bunched, 0);
  const gaps = use.reduce((a, h) => a + h.gaps, 0);
  return { headways, bunched, gaps, bunching_rate: headways ? bunched / headways : null, gap_rate: headways ? gaps / headways : null };
}

/** One day's values as rows, for figures that exist only by day. */
function singleDay(series: DailySeries[], rowHeader: string): ResultData {
  const rows = series
    .filter((x) => x.values.length > 0)
    .map((x) => ({ id: x.id, name: x.label, text: x.label, value: x.values[0] ?? null, basis: x.basis?.[0] }));
  return { kind: "bars", groups: [{ id: "day", label: "", rows }], rowHeader };
}

/** The figures for a valid state. */
export function buildResult(s: ExploreState, d: ExploreData): ResultData {
  const m = METRIC[s.metric];
  const items = scopeItems(s);
  if (s.by === "day") {
    const dates = periodDates(d.index, s.period);
    if (m.source === "headways") {
      const route = items[0]?.route ? d.routeFiles[items[0].route] : undefined;
      const directions = [...new Set((route?.headways ?? []).map((h) => h.direction_id))].sort();
      const series: DailySeries[] = directions.map((dir, i) => {
        const byDate = new Map((route?.headways ?? []).filter((h) => h.direction_id === dir).map((h) => [h.service_date, h]));
        // A low-coverage day's gaps measure the cars missing from the feed, not the spacing: no point drawn.
        const usable = (date: string) => {
          const h = byDate.get(date);
          return h && !h.low_coverage ? h : undefined;
        };
        return {
          id: dir ?? "none",
          label: directionLabel(dir, directionNames(d.index, items[0]?.route)),
          color: SLOT_COLOR[i % SLOT_COLOR.length]!,
          values: dates.map((date) => valueOf(m, usable(date))),
          basis: dates.map((date) => (byDate.get(date)?.low_coverage ? "Low coverage: not counted" : basisOf(m, byDate.get(date)))),
        };
      });
      return isSingleDay(s.period) ? singleDay(series, "Direction") : { kind: "daily", dates, series };
    }
    const series: DailySeries[] = items.map((it) => {
      if (it.aggregate) {
        const byDate = new Map(d.overview.daily.map((x) => [x.service_date, x.modes[it.aggregate!]]));
        return {
          ...it,
          values: dates.map((date) => valueOf(m, byDate.get(date))),
          basis: dates.map((date) => basisOf(m, byDate.get(date))),
        };
      }
      const byDate = new Map((d.routeFiles[it.route!]?.daily ?? []).map((x) => [x.service_date, x]));
      return {
        ...it,
        values: dates.map((date) => valueOf(m, byDate.get(date))),
        basis: dates.map((date) => basisOf(m, byDate.get(date))),
      };
    });
    return isSingleDay(s.period) ? singleDay(series, "Service") : { kind: "daily", dates, series };
  }

  const w: WindowKey | DayKey = s.period === "all" ? "30d" : s.period;
  if (s.by === "time_of_day" || s.by === "direction") {
    const groups: BarGroup[] = items.map((it) => {
      const detail = it.aggregate ? d.overview.trip_detail[w]?.[it.aggregate] : d.routeFiles[it.route!]?.trip_detail[w];
      const rows =
        s.by === "time_of_day"
          ? (detail?.time_of_day ?? []).map((b) => ({ id: b.band, name: b.label, text: b.label, value: valueOf(m, b), basis: basisOf(m, b) }))
          : (detail?.directions ?? []).map((x) => ({
              id: x.direction_id ?? "none",
              name: directionLabel(x.direction_id, directionNames(d.index, it.route)),
              text: directionLabel(x.direction_id, directionNames(d.index, it.route)),
              value: valueOf(m, x),
              basis: basisOf(m, x),
            }));
      return { id: it.id, label: it.label, rows };
    });
    return { kind: "bars", groups, rowHeader: s.by === "time_of_day" ? "Scheduled start" : "Direction" };
  }

  // Ranking of the routes in the scope: worst first unless the reader sorts otherwise. Names link to the route.
  const mode = MODE_KEYS.find((x) => x.key === s.scope)?.mode;
  const inScope = (key: string) => mode === undefined || routeMode(d.index, key) === mode;
  const dirSign = rankDir(s, m) === "desc" ? -1 : 1;
  type Ranked = { id: string; key: string; value: number | null; n: number | null; of: number | null };
  const sortKey = (r: Ranked) => (s.sort === "count" ? r.n : s.sort === "total" ? r.of : r.value) ?? 0;
  const order = (a: Ranked, b: Ranked) => dirSign * (sortKey(a) - sortKey(b)) || compareRouteKeys(a.id, b.id);
  const link = (key: string) => routeHref(key, { tab: routeTab(m), metric: m.id, period: w });
  const longName = (key: string) => d.index.routes.find((r) => r.key === key)?.long_name;
  const named = (key: string, suffix = "") => {
    const ln = longName(key);
    return `${key}${ln ? ` · ${ln}` : ""}${suffix}`;
  };
  if (m.source === "headways") {
    const dates = periodDates(d.index, w);
    const rows = (d.frequent?.route_directions ?? [])
      .filter((r) => inScope(r.key))
      .map((r) => {
        const sum = sumHeadways(r.daily, dates);
        const v = sum[m.id as "bunching_rate" | "gap_rate"] ?? null;
        const id = `${r.key}/${r.direction_id ?? ""}`;
        const text = `${r.key} · ${directionLabel(r.direction_id, directionNames(d.index, r.key))}`;
        const c = countsOf(m, sum);
        return { id, key: r.key, name: text, text, value: v, basis: basisOf(m, sum), href: link(r.key), n: c?.n ?? null, of: c?.of ?? null };
      })
      .filter((r) => r.value !== null)
      .sort(order);
    return { kind: "bars", groups: [{ id: "rank", label: "Routes", rows }], rowHeader: "Route and direction" };
  }
  const minJudged = d.overview.rank_min_judged;
  const rows = windowOf(d.overview, w)
    .routes.filter((r) => inScope(r.key) && r.judged >= minJudged)
    .map((r) => {
      const c = countsOf(m, r);
      const text = named(r.key);
      return { id: r.key, key: r.key, name: text, text, value: valueOf(m, r), basis: basisOf(m, r), href: link(r.key), n: c?.n ?? null, of: c?.of ?? null };
    })
    .filter((r) => r.value !== null)
    .sort(order);
  return { kind: "bars", groups: [{ id: "rank", label: "Routes", rows }], rowHeader: "Route" };
}

export interface Headline {
  id: string;
  label: string;
  value: number | null;
  basis: string | null;
}

/** The period's single figure for each scope item, shown above the chart. */
export function headlines(s: ExploreState, d: ExploreData): Headline[] {
  const m = METRIC[s.metric];
  if (s.period === "all" || m.source === "route_daily") return [];
  const w = s.period;
  return scopeItems(s).map((it) => {
    let row: object | null | undefined;
    if (m.source === "headways") {
      const sum = sumHeadways(d.routeFiles[it.route ?? ""]?.headways ?? [], periodDates(d.index, w));
      row = sum.headways ? sum : null;
    } else if (m.source === "trip_detail") {
      row = it.aggregate ? d.overview.trip_detail[w]?.[it.aggregate]?.totals : d.routeFiles[it.route!]?.trip_detail[w]?.totals;
    } else {
      row = it.aggregate ? windowOf(d.overview, w).modes[it.aggregate] : d.routeFiles[it.route!]?.windows[w];
    }
    return { id: it.id, label: it.label, value: valueOf(m, row as never), basis: basisOf(m, row as never) };
  });
}
