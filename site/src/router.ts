import { useEffect, useState } from "react";

// Hash routes work on any static host without rewrite rules:
//   #/  #/routes  #/routes/{key}  #/frequent  #/health  #/methodology  #/about
export type Route =
  | { page: "overview" }
  | { page: "routes" }
  | { page: "route"; key: string }
  | { page: "frequent" }
  | { page: "health" }
  | { page: "methodology" }
  | { page: "about" }
  | { page: "not-found"; path: string };

export function parseHash(hash: string): Route {
  const path = hash.replace(/^#/, "").replace(/\/+$/, "") || "/";
  const parts = path.split("/").filter(Boolean);
  if (parts.length === 0) return { page: "overview" };
  const [first, second] = parts;
  if (first === "routes" && parts.length === 1) return { page: "routes" };
  if (first === "routes" && second !== undefined && parts.length === 2) {
    return { page: "route", key: decodeURIComponent(second) };
  }
  if (parts.length === 1 && (first === "frequent" || first === "health" || first === "methodology" || first === "about")) {
    return { page: first };
  }
  return { page: "not-found", path };
}

export function routeHref(key: string): string {
  return `#/routes/${encodeURIComponent(key)}`;
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => {
      setRoute(parseHash(window.location.hash));
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
