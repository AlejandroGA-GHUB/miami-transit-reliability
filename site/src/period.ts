// The period a view covers: a preset window ("1d", "7d", "30d", "all") or one picked service date.
import { dateLabel } from "./format";
import { pick, type Query } from "./router";
import type { DayFile, DayKey, DayRoutes, Overview, RouteDetail, SiteIndex, WindowKey, WindowOverview } from "./types";

export type Period = WindowKey | "all" | DayKey;

export const PERIODS: (WindowKey | "all")[] = ["1d", "7d", "30d", "all"];
export const PERIOD_LABEL: Record<WindowKey | "all", string> = { "1d": "Latest day", "7d": "7 days", "30d": "30 days", all: "All dates" };

export function isDay(p: string | undefined): p is DayKey {
  return p !== undefined && /^\d{4}-\d{2}-\d{2}$/.test(p);
}

/** One service date only, where a trend by day makes no sense. */
export function isSingleDay(p: Period): boolean {
  return p === "1d" || isDay(p);
}

/** "7 days", or "Fri, Nov 27" for a picked date. */
export function periodLabel(p: Period): string {
  return isDay(p) ? dateLabel(p) : PERIOD_LABEL[p];
}

/** The period in the link: a preset the view offers, or any published date. */
export function readPeriod<T extends WindowKey | "all">(q: Query, index: SiteIndex, allowed: readonly T[], fallback: T): T | DayKey {
  const p = q.period;
  if (isDay(p) && index.dates.includes(p)) return p;
  return pick(q, "period", allowed, fallback);
}

/** A picked date's trip detail exists for the most recent dates only. */
export function hasTripDetail(d: DayKey, index: SiteIndex): boolean {
  return index.dates.slice(-index.trip_detail_days).includes(d);
}

/** The overview with a picked date added beside its preset windows. */
export function withDay(o: Overview, day: DayFile): Overview {
  return {
    ...o,
    windows: { ...o.windows, [day.service_date]: day.window },
    trip_detail: { ...o.trip_detail, [day.service_date]: day.trip_detail },
  };
}

/** A route with a picked date added: its figures are in its daily rows, its breakdowns in the date's own file. */
/** The single published day picked, if the route had no service planned for it (then there's nothing to measure). */
export function dayWithoutService(r: RouteDetail, index: SiteIndex, p: Period): DayKey | null {
  const day = isDay(p) ? p : p === "1d" ? (index.latest_date as DayKey) : null;
  return day && index.dates.includes(day) && !r.daily.some((x) => x.service_date === day) ? day : null;
}

export function routeWithDay(r: RouteDetail, d: DayKey, detail?: DayRoutes | null): RouteDetail {
  return {
    ...r,
    windows: { ...r.windows, [d]: r.daily.find((x) => x.service_date === d) ?? null },
    trip_detail: { ...r.trip_detail, [d]: detail?.routes[r.key] ?? null },
  };
}

/** A period's summary. A date whose file isn't loaded still has its totals, from the daily series. */
export function windowOf(o: Overview, p: WindowKey | DayKey): WindowOverview {
  const w = o.windows[p];
  if (w) return w;
  const daily = o.daily.find((d) => d.service_date === p);
  const modes = Object.fromEntries(Object.entries(daily?.modes ?? {}).map(([key, s]) => [key, { ...s, key }]));
  return { start: p, end: p, days_expected: 1, days_with_data: daily ? 1 : 0, modes, routes: [] };
}
