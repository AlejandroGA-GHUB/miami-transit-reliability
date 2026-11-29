import { useCallback, useEffect, useState } from "react";

// Hash routes work on any static host without rewrite rules. Each view keeps its controls in the query, so
// every view has a link that reproduces it:
//   #/  #/explore?metric=…  #/routes  #/routes/{key}?tab=…  #/quality?tab=…  #/downloads  #/methodology  #/about
export type Page = "overview" | "explore" | "routes" | "route" | "quality" | "downloads" | "methodology" | "about" | "not-found";

export type Query = Record<string, string>;

export type Route =
  | { page: "overview" | "explore" | "routes" | "quality" | "downloads" | "methodology" | "about"; query: Query }
  | { page: "route"; key: string; query: Query }
  | { page: "not-found"; path: string; query: Query };

const SIMPLE = new Set(["explore", "routes", "quality", "downloads", "methodology", "about"]);
/** Old links keep working. */
const ALIASES: Record<string, { page: Route["page"]; query: Query }> = {
  health: { page: "quality", query: {} },
  frequent: { page: "routes", query: { frequent: "1" } },
};

export function parseHash(hash: string): Route {
  const raw = hash.replace(/^#/, "");
  const [pathPart = "", queryPart = ""] = raw.split("?", 2);
  const query: Query = Object.fromEntries(new URLSearchParams(queryPart));
  const path = pathPart.replace(/\/+$/, "") || "/";
  const parts = path.split("/").filter(Boolean);
  if (parts.length === 0) return { page: "overview", query };
  const [first = "", second] = parts;
  if (first === "routes" && second !== undefined && parts.length === 2) {
    return { page: "route", key: decodeURIComponent(second), query };
  }
  if (parts.length === 1 && SIMPLE.has(first)) return { page: first as "explore", query };
  const alias = parts.length === 1 ? ALIASES[first] : undefined;
  if (alias) return { ...alias, query: { ...alias.query, ...query } } as Route;
  return { page: "not-found", path, query };
}

function pathOf(route: Route): string {
  switch (route.page) {
    case "overview":
      return "/";
    case "route":
      return `/routes/${encodeURIComponent(route.key)}`;
    case "not-found":
      return `/${route.path}`;
    default:
      return `/${route.page}`;
  }
}

/** A link to a page with the given query (empty values are left out). */
export function href(page: Exclude<Route["page"], "route" | "not-found">, query: Query = {}): string {
  return `#${pathOf({ page, query } as Route)}${queryString(query)}`;
}

export function routeHref(key: string, query: Query = {}): string {
  return `#/routes/${encodeURIComponent(key)}${queryString(query)}`;
}

function queryString(query: Query): string {
  const entries = Object.entries(query).filter(([, v]) => v !== "" && v !== undefined);
  return entries.length ? `?${new URLSearchParams(entries).toString()}` : "";
}

const QUERY_EVENT = "transit:query";

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    let path = pathOf(parseHash(window.location.hash));
    const onChange = () => {
      const next = parseHash(window.location.hash);
      setRoute(next);
      if (pathOf(next) !== path) window.scrollTo(0, 0); // a new page, not a control change
      path = pathOf(next);
    };
    window.addEventListener("hashchange", onChange);
    window.addEventListener(QUERY_EVENT, onChange);
    return () => {
      window.removeEventListener("hashchange", onChange);
      window.removeEventListener(QUERY_EVENT, onChange);
    };
  }, []);
  return route;
}

/** Changes the current page's query in place (no history entry per click, no scroll). */
export function useSetQuery(route: Route): (patch: Query) => void {
  return useCallback(
    (patch: Query) => {
      const next = `#${pathOf(route)}${queryString({ ...route.query, ...patch })}`;
      window.history.replaceState(null, "", next);
      window.dispatchEvent(new Event(QUERY_EVENT));
    },
    [route],
  );
}

/** Reads one of a fixed set of values from the query, falling back to the default. */
export function pick<T extends string>(query: Query, key: string, allowed: readonly T[], fallback: T): T {
  const v = query[key];
  return v !== undefined && (allowed as readonly string[]).includes(v) ? (v as T) : fallback;
}
