import { STATIC_FETCH_TIMEOUT_MS, STATIC_MAX_BYTES, USER_AGENT } from "./config";
import type { Clock, Env, FetchFn } from "./env";
import { staticFetchedKey, staticLatestKey } from "./keys";

interface LatestStatic {
  key: string;
  etag: string | null;
  lastModified: string | null;
  bytes: number;
  fetchedAt: string;
}

export type StaticResult =
  | { outcome: "stored"; key: string; bytes: number }
  | { outcome: "unchanged"; reason: string }
  | { outcome: "error"; error: string };

/**
 * Archives the static GTFS zip when the server says it changed (ETag / Last-Modified).
 * Hashing an ~9 MB zip could exceed the 10 ms CPU limit, so the daily pipeline deduplicates
 * stored copies by SHA-256 instead.
 */
export async function archiveStaticGtfs(env: Env, fetchFn: FetchFn, now: Clock): Promise<StaticResult> {
  const latestKey = staticLatestKey(env.AGENCY);
  const prevObj = await env.BUCKET.get(latestKey);
  let prev: LatestStatic | null = null;
  if (prevObj) {
    try {
      prev = JSON.parse(await prevObj.text()) as LatestStatic;
    } catch {
      prev = null;
    }
  }

  const headers: Record<string, string> = { "User-Agent": USER_AGENT };
  if (prev?.etag) headers["If-None-Match"] = prev.etag;
  if (prev?.lastModified) headers["If-Modified-Since"] = prev.lastModified;

  try {
    const res = await fetchFn(env.STATIC_GTFS_URL, { headers, signal: AbortSignal.timeout(STATIC_FETCH_TIMEOUT_MS) });
    if (res.status === 304) return { outcome: "unchanged", reason: "304 Not Modified" };
    if (!res.ok) {
      await res.body?.cancel();
      return { outcome: "error", error: `HTTP ${res.status}` };
    }
    const etag = res.headers.get("etag");
    const lastModified = res.headers.get("last-modified");
    const declared = Number(res.headers.get("content-length"));
    // Some servers ignore conditional headers; compare validators ourselves.
    if (prev && etag && prev.etag === etag && Number.isFinite(declared) && declared === prev.bytes) {
      await res.body?.cancel();
      return { outcome: "unchanged", reason: "same ETag and size" };
    }
    if (Number.isFinite(declared) && declared > STATIC_MAX_BYTES) {
      await res.body?.cancel();
      return { outcome: "error", error: `declared size ${declared} exceeds cap` };
    }
    const body = await res.arrayBuffer();
    if (body.byteLength > STATIC_MAX_BYTES) return { outcome: "error", error: `size ${body.byteLength} exceeds cap` };

    const fetchedMs = now();
    const key = staticFetchedKey(env.AGENCY, fetchedMs);
    await env.BUCKET.put(key, body, {
      httpMetadata: { contentType: "application/zip" },
      customMetadata: { etag: etag ?? "", lastModified: lastModified ?? "", sourceUrl: env.STATIC_GTFS_URL },
    });
    const latest: LatestStatic = { key, etag, lastModified, bytes: body.byteLength, fetchedAt: new Date(fetchedMs).toISOString() };
    await env.BUCKET.put(latestKey, JSON.stringify(latest), { httpMetadata: { contentType: "application/json" } });
    return { outcome: "stored", key, bytes: body.byteLength };
  } catch (e) {
    return { outcome: "error", error: e instanceof Error ? `${e.name}: ${e.message}` : String(e) };
  }
}
