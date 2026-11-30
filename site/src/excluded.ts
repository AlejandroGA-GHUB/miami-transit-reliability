// The routes that can't be measured from the live feed, readable: which city runs each, and its name without the schedule's
// abbreviations and repeated city names.
import { compareRouteKeys } from "./format";
import type { RouteRef } from "./types";

/** Route key prefix -> who runs it. The longest matching prefix wins (MIASPG is Miami Springs, MIAALP is Miami). */
const OPERATOR: [prefix: string, city: string][] = [
  ["AVT", "Aventura"],
  ["CGAB", "Coral Gables"],
  ["DLOOP", "Doral"],
  ["HIA", "Hialeah"],
  ["HOME", "Homestead"],
  ["MB-", "Miami Beach"],
  ["MGD", "Miami Gardens"],
  ["MIASPG", "Miami Springs"],
  ["MIA", "City of Miami"],
  ["MSH", "Miami Shores"],
  ["NMBEAC", "North Miami Beach"],
  ["NOM", "North Miami"],
  ["OPAL", "Opa-locka"],
  ["PAL", "Palmetto Bay"],
  ["SUNNY", "Sunny Isles Beach"],
  ["SWTW", "Sweetwater"],
];

export function operatorOf(key: string): string {
  if (key === "MIA") return "Miami International Airport";
  if (/^\d+$/.test(key)) return "Miami-Dade County"; // the county's own routes are numbered
  const hit = OPERATOR.filter(([p]) => key.startsWith(p)).sort((a, b) => b[0].length - a[0].length)[0];
  return hit?.[1] ?? "Other";
}

/** "City of Miami Bch Trolley - Collins", Miami Beach -> "Trolley - Collins". */
export function excludedName(r: RouteRef): string {
  if (r.key === "MIA") return "MIA Mover (airport train)";
  if (!r.long_name) return "";
  const city = operatorOf(r.key).replace(/^City of /, "");
  let n = r.long_name
    .replace(/\bBch\b/g, "Beach")
    .replace(/\bRte\b|\bRt\b\.?/g, "Route")
    .replace(/\bExp\b/g, "Express")
    .replace(/\bMidBeac\b/g, "Mid-Beach")
    .replace(/\bN Beach\b/g, "North Beach")
    .replace(/\bSoBeach\b/g, "South Beach")
    .replace(/(\w)- /g, "$1 - ")
    .replace(/^(City|Village|Town) of\s+/i, "");
  if (n.toLowerCase().startsWith(city.toLowerCase())) n = n.slice(city.length);
  return n.replace(/^[\s-]+/, "").replace(/^\((.*)\)$/, "$1").trim() || r.long_name;
}

export interface ExcludedRoute {
  key: string;
  name: string;
  city: string;
}

export function excludedRoutes(routes: RouteRef[]): ExcludedRoute[] {
  return routes
    .filter((r) => !r.tracked)
    .map((r) => ({ key: r.key, name: excludedName(r), city: operatorOf(r.key) }))
    .sort((a, b) => a.city.localeCompare(b.city) || compareRouteKeys(a.key, b.key));
}

export function matchesExcluded(r: ExcludedRoute, search: string): boolean {
  const q = search.trim().toLowerCase();
  return [r.key, r.name, r.city].some((x) => x.toLowerCase().includes(q));
}
