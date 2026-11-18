import { FEEDS, FETCH_ATTEMPTS, FETCH_TIMEOUT_MS, type FeedConfig, TRIP_UPDATES_FEED, USER_AGENT } from "./config";
import { readControlState } from "./control";
import type { Clock, Env, FetchFn } from "./env";
import { errorKey, rawKey } from "./keys";

export interface FeedResult {
  feed: string;
  key: string;
  ok: boolean;
  status: number;
  bytes: number;
  latencyMs: number;
  attempts: number;
  error?: string;
}

export interface MinuteResult {
  scheduledAt: string;
  paused: string[];
  note?: string;
  feeds: FeedResult[];
}

export function dueFeeds(scheduledMs: number): FeedConfig[] {
  const minute = Math.floor(scheduledMs / 60_000);
  return FEEDS.filter((f) => minute % f.everyMinutes === 0);
}

function describeError(e: unknown, secret: string): string {
  const msg = e instanceof Error ? `${e.name}: ${e.message}` : String(e);
  return secret ? msg.replaceAll(secret, "<redacted>") : msg;
}

/**
 * Fetches one feed and stores the body byte-for-byte. Nothing is parsed (CPU budget).
 * On failure it writes a small `.err.json` object instead, so every scheduled fetch
 * leaves exactly one object behind, and that object is the heartbeat.
 */
export async function collectFeed(
  env: Env,
  feed: FeedConfig,
  scheduledMs: number,
  fetchFn: FetchFn,
  now: Clock,
): Promise<FeedResult> {
  const url = `${env.SWIFTLY_BASE_URL}/${env.AGENCY}/${feed.path}`;
  const started = now();
  let status = 0;
  let bytes = 0;
  let contentType = "";
  let body: ArrayBuffer | undefined;
  let error: string | undefined;
  let attempts = 0;

  while (attempts < FETCH_ATTEMPTS) {
    attempts++;
    status = 0;
    bytes = 0;
    contentType = "";
    error = undefined;
    let retryable = false;
    try {
      const res = await fetchFn(url, {
        headers: { Authorization: env.SWIFTLY_API_KEY, Accept: "application/x-protobuf", "User-Agent": USER_AGENT },
        signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
      });
      status = res.status;
      contentType = res.headers.get("content-type") ?? "";
      const declared = Number(res.headers.get("content-length"));
      if (Number.isFinite(declared) && declared > feed.maxBytes) {
        error = `declared size ${declared} exceeds cap ${feed.maxBytes}`;
        await res.body?.cancel();
      } else {
        const buf = await res.arrayBuffer();
        bytes = buf.byteLength;
        // Error bodies are not stored or logged: they could echo request details.
        if (!res.ok) {
          error = `HTTP ${status}`;
          retryable = status >= 500;
        } else if (bytes === 0) error = "empty body";
        else if (bytes > feed.maxBytes) error = `size ${bytes} exceeds cap ${feed.maxBytes}`;
        else body = buf;
      }
    } catch (e) {
      error = describeError(e, env.SWIFTLY_API_KEY);
      retryable = true; // timeouts and network errors, including a body that stalls mid-download
    }
    if (body || !retryable) break;
  }

  const latencyMs = now() - started;
  const meta = {
    scheduledAt: new Date(scheduledMs).toISOString(),
    fetchedAt: new Date(started).toISOString(),
    status: String(status),
    latencyMs: String(latencyMs),
    bytes: String(bytes),
    contentType,
    attempts: String(attempts),
  };

  const key = body ? rawKey(env.AGENCY, feed.name, scheduledMs) : errorKey(env.AGENCY, feed.name, scheduledMs);
  try {
    if (body) {
      await env.BUCKET.put(key, body, {
        httpMetadata: { contentType: "application/x-protobuf" },
        customMetadata: meta,
      });
    } else {
      await env.BUCKET.put(key, JSON.stringify({ feed: feed.name, ...meta, error }), {
        httpMetadata: { contentType: "application/json" },
      });
    }
  } catch (e) {
    error = `${error ? `${error}; ` : ""}R2 put failed: ${describeError(e, env.SWIFTLY_API_KEY)}`;
    return { feed: feed.name, key, ok: false, status, bytes, latencyMs, attempts, error };
  }

  return { feed: feed.name, key, ok: body !== undefined, status, bytes, latencyMs, attempts, ...(error && { error }) };
}

/** Cron times should already be on the minute; flooring guarantees one object per feed per minute. */
export function floorToMinute(ms: number): number {
  return Math.floor(ms / 60_000) * 60_000;
}

export async function runMinute(env: Env, scheduledTime: number, fetchFn: FetchFn, now: Clock): Promise<MinuteResult> {
  const scheduledMs = floorToMinute(scheduledTime);
  const state = await readControlState(env.BUCKET, env.AGENCY);
  const due = dueFeeds(scheduledMs);
  const paused: string[] = [];
  const toFetch = due.filter((f) => {
    const skip = state.pauseAll || (state.pauseTripUpdates && f.name === TRIP_UPDATES_FEED);
    if (skip) paused.push(f.name);
    return !skip;
  });
  const feeds = await Promise.all(toFetch.map((f) => collectFeed(env, f, scheduledMs, fetchFn, now)));
  return { scheduledAt: new Date(scheduledMs).toISOString(), paused, feeds, ...(state.note && { note: state.note }) };
}
