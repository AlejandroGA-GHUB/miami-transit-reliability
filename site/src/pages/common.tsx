import { WarningBadge } from "../components/ui";
import { count, pct } from "../format";
import type { RouteRef, SiteIndex, TripSummary } from "../types";

export const MODE_COLOR = { bus: "--series-1", rail: "--series-2", mover: "--series-3", other: "--series-1" } as const;
export const MODE_AGGREGATE = { ALL_BUS: "bus", ALL_RAIL: "rail", ALL_MOVER: "mover" } as const;

/** "6,589 of 7,721 trips seen" style detail line for a summary. */
export function judgedDetail(s: TripSummary | null | undefined): string {
  if (!s) return "No data in this period";
  if (s.judged === 0) return "No trips could be judged";
  return `${count(s.unobserved)} of ${count(s.judged)} trips unobserved`;
}

/** A warning badge when less of the period could be judged than the coverage threshold, or days are missing. */
export function CoverageBadge(props: {
  summary: TripSummary | null | undefined;
  index: SiteIndex;
  daysWithData?: number;
  daysExpected?: number;
}) {
  const { summary, index, daysWithData, daysExpected } = props;
  const reasons: string[] = [];
  const share = summary?.judged_share;
  if (share !== null && share !== undefined && share < index.thresholds.min_day_coverage) {
    reasons.push(`only ${pct(share, 0)} of tracked trips could be judged`);
  }
  if (daysWithData !== undefined && daysExpected !== undefined && daysWithData < daysExpected) {
    reasons.push(`${daysWithData} of ${daysExpected} days have data`);
  }
  if (reasons.length === 0) return null;
  return <WarningBadge title={reasons.join("; ")}>Partial data: {reasons.join("; ")}</WarningBadge>;
}

export function routeMap(index: SiteIndex): Map<string, RouteRef> {
  return new Map(index.routes.map((r) => [r.key, r]));
}

export function routeTitle(r: RouteRef | undefined, key: string): string {
  return r?.long_name ? `${key} · ${r.long_name}` : key;
}

const AGGREGATE_NAME: Record<string, string> = { ALL: "All service", ALL_BUS: "All Metrobus", ALL_RAIL: "All Metrorail", ALL_MOVER: "All Metromover" };

/** "Route 95", or "All Metrorail" for a whole mode. */
export function serviceName(key: string): string {
  return AGGREGATE_NAME[key] ?? `Route ${key}`;
}

/** On-time is judged only for these route types (buses); other modes are reported by headways. */
export function measuresOnTime(index: SiteIndex, routeType: string | null | undefined): boolean {
  return routeType !== null && routeType !== undefined && index.thresholds.on_time_route_types.includes(routeType);
}
