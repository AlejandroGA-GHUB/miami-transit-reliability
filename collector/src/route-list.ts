import { FETCH_ATTEMPTS, ROUTE_LIST_MAX_BYTES, ROUTE_LIST_TIMEOUT_MS, USER_AGENT } from "./config";
import type { Clock, Env, FetchFn } from "./env";
import { routeListKey } from "./keys";

export type RouteListResult =
  | { outcome: "stored"; key: string; bytes: number; routes: number; attempts: number }
  | { outcome: "error"; error: string; attempts: number };

/**
 * Saves Swiftly's list of the routes it serves for the agency (~14 KB of JSON), once a day. A route missing
 * from the list can't appear in the real-time feed, so the pipeline treats it as not tracked; a listed route
 * is tracked. The body is stored byte-for-byte, after checking it parses and holds at least one route.
 */
export async function archiveRouteList(env: Env, fetchFn: FetchFn, now: Clock): Promise<RouteListResult> {
  const url = `${env.SWIFTLY_INFO_URL}/${env.AGENCY}/routes`;
  let error = "";
  let attempts = 0;
  while (attempts < FETCH_ATTEMPTS) {
    attempts++;
    try {
      const res = await fetchFn(url, {
        headers: { Authorization: env.SWIFTLY_API_KEY, "User-Agent": USER_AGENT },
        signal: AbortSignal.timeout(ROUTE_LIST_TIMEOUT_MS),
      });
      if (!res.ok) {
        await res.body?.cancel();
        error = `HTTP ${res.status}`;
        if (res.status < 500) break; // 4xx won't change on a retry
        continue;
      }
      const text = await res.text();
      if (text.length > ROUTE_LIST_MAX_BYTES) return { outcome: "error", error: `size ${text.length} exceeds cap`, attempts };
      let routes: unknown;
      try {
        routes = (JSON.parse(text) as { data?: { routes?: unknown } }).data?.routes;
      } catch {
        return { outcome: "error", error: "response is not JSON", attempts };
      }
      if (!Array.isArray(routes) || routes.length === 0) {
        return { outcome: "error", error: "response has no routes", attempts };
      }
      const key = routeListKey(env.AGENCY, now());
      await env.BUCKET.put(key, text, { httpMetadata: { contentType: "application/json" } });
      return { outcome: "stored", key, bytes: text.length, routes: routes.length, attempts };
    } catch (e) {
      const msg = e instanceof Error ? `${e.name}: ${e.message}` : String(e);
      error = env.SWIFTLY_API_KEY ? msg.replaceAll(env.SWIFTLY_API_KEY, "<redacted>") : msg;
    }
  }
  return { outcome: "error", error, attempts };
}
