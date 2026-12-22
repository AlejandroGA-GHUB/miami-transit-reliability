import type { Mode } from "./types";

export const SITE_NAME = "Miami Transit Record";
export const REPO_URL = "https://github.com/AlejandroGA-GHUB/miami-transit-reliability";
const DASH = "–";

export const MODE_LABEL: Record<Mode, string> = {
  bus: "Bus",
  rail: "Metrorail",
  mover: "Metromover",
  other: "Other",
};

/** Notes shown on a route's own page, for routes that are exceptions to how their mode is described. */
export const ROUTE_NOTES: Record<string, string> = {
  CGABLE:
    "This trolley is run by the City of Coral Gables, not Miami-Dade County. It's the only city-run route in the " +
    "live feed, and it counts in the Metrobus figures (about 4% of weekday bus trips). Its schedule has timed stops " +
    "only at the two ends of each trip, so on time comes only from arrivals at the last stop. The feed often shows " +
    "fewer trolleys than scheduled and can't tell one that didn't run from one that didn't report, so read its " +
    "unobserved rate with care.",
};

/** 0.0669 -> "6.7%"; null -> "–". */
export function pct(x: number | null | undefined, digits = 1): string {
  if (x === null || x === undefined || Number.isNaN(x)) return DASH;
  return `${(x * 100).toFixed(digits)}%`;
}

/** 7721 -> "7,721". */
export function count(n: number | null | undefined): string {
  if (n === null || n === undefined) return DASH;
  return n.toLocaleString("en-US");
}

/** 1, "trip" -> "1 trip"; 2 -> "2 trips" (counts formatted with separators). */
export function plural(n: number | null | undefined, one: string, many = `${one}s`): string {
  return `${count(n)} ${n === 1 ? one : many}`;
}

/** 175 -> "2 min 55 s"; 47.4 -> "47 s"; negative values keep their sign. */
/** "149 KB", "3.7 MB". */
export function fileSize(bytes: number): string {
  return bytes < 1_000_000 ? `${Math.max(1, Math.round(bytes / 1000))} KB` : `${(bytes / 1_000_000).toFixed(1)} MB`;
}

export function duration(s: number | null | undefined): string {
  if (s === null || s === undefined || Number.isNaN(s)) return DASH;
  const sign = s < 0 ? "−" : "";
  const total = Math.round(Math.abs(s));
  const m = Math.floor(total / 60);
  const sec = total % 60;
  if (m === 0) return `${sign}${sec} s`;
  return sec === 0 ? `${sign}${m} min` : `${sign}${m} min ${sec} s`;
}

/** Signed delay: 93.9 -> "+1 min 34 s". */
export function delay(s: number | null | undefined): string {
  if (s === null || s === undefined || Number.isNaN(s)) return DASH;
  return s > 0 ? `+${duration(s)}` : duration(s);
}

function parseDate(d: string): Date {
  const [y, m, day] = d.split("-").map(Number);
  return new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, day ?? 1));
}

/** "2026-11-18" -> "Wed, Nov 18" (service dates are calendar dates, not instants). */
export function dateLabel(d: string, withYear = false): string {
  return parseDate(d).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    ...(withYear ? { year: "numeric" } : {}),
    timeZone: "UTC",
  });
}

/** "2026-11-18" -> "Nov 18". */
export function shortDate(d: string): string {
  return parseDate(d).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}

/** "2026-11-18" -> "November 2026". */
export function monthLabel(d: string): string {
  return parseDate(d).toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
}

/** 0 = Sunday. */
export function weekday(d: string): number {
  return parseDate(d).getUTCDay();
}

export function rangeLabel(start: string, end: string): string {
  return start === end ? dateLabel(end) : `${shortDate(start)} to ${shortDate(end)}`;
}

/**
 * Local clock time of a scheduled start written with its UTC offset ("2026-11-19T01:10:00-05:00"),
 * read without converting time zones: "1:10 AM", plus "(next day)" when it falls after the service date.
 */
export function localTime(iso: string, serviceDate: string): string {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})/.exec(iso);
  if (!m) return iso;
  const [, day, hh, mm] = m;
  const h = Number(hh);
  const label = `${h % 12 === 0 ? 12 : h % 12}:${mm} ${h < 12 ? "AM" : "PM"}`;
  return day !== serviceDate ? `${label} (next day)` : label;
}

/** What riders call a direction: the route's own name for it, else "Direction 1" / "Direction 2". */
export function directionLabel(d: string | null, names?: Record<string, string>): string {
  if (d === null) return "Unknown direction";
  return names?.[d] ?? `Direction ${Number(d) + 1}`;
}

/** Route keys sort naturally: 3, 9, 11, 77, 100, 2600, CGABLE, MMI. */
export function compareRouteKeys(a: string, b: string): number {
  return a.localeCompare(b, "en-US", { numeric: true });
}

/** Calendar arithmetic on "YYYY-MM-DD" dates. */
export function addDays(d: string, days: number): string {
  const t = parseDate(d);
  t.setUTCDate(t.getUTCDate() + days);
  return t.toISOString().slice(0, 10);
}

/** Published service dates inside the window of `days` dates ending at `latest`. */
export function datesInWindow(dates: string[], latest: string, days: number): number {
  const start = addDays(latest, -(days - 1));
  return dates.filter((d) => d >= start && d <= latest).length;
}
