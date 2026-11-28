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

/** Seconds past the minute at which `feed` is fetched in the minute starting at `minuteMs`. */
export function fetchSeconds(feed: FeedConfig, minuteMs: number): readonly number[] {
  let seconds: readonly number[] = [0];
  for (const c of feed.cadence) if (c.fromMs <= minuteMs) seconds = c.seconds;
  return seconds;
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
        signal: AbortSignal.timeout(feed.timeoutMs ?? FETCH_TIMEOUT_MS),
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

/** Cron times should already be on the minute; flooring guarantees one object per feed per slot. */
export function floorToMinute(ms: number): number {
  return Math.floor(ms / 60_000) * 60_000;
}

export type Sleep = (ms: number) => Promise<void>;
const realSleep: Sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * One cron run per minute fetches every slot due in that minute, waiting for the later ones (:20, :40).
 * Waiting costs no CPU time; a scheduled run may last 15 minutes and make 50 subrequests (Cloudflare's
 * limits, read 2026-11-25), and a minute uses at most 13 (1 read, 4 slots x 2 attempts, 4 writes).
 * Each slot waits independently, so a slow fetch doesn't delay the next one.
 *
 * Cron runs start late: about 28 s after the minute, measured 2026-11-27 (8 s in the first days). Fetching
 * at the clock slots would then fetch :00 and :20 together, and both would get the same feed. So the
 * slots shift by the delay and keep their spacing (:28, :48, :08 of the next minute). Keys still name the
 * slot; `fetchedAt` records when the fetch started.
 */
export async function runMinute(
  env: Env,
  scheduledTime: number,
  fetchFn: FetchFn,
  now: Clock,
  sleep: Sleep = realSleep,
): Promise<MinuteResult> {
  const scheduledMs = floorToMinute(scheduledTime);
  const state = await readControlState(env.BUCKET, env.AGENCY);
  const due = dueFeeds(scheduledMs);
  const paused: string[] = [];
  const toFetch = due.filter((f) => {
    const skip = state.pauseAll || (state.pauseTripUpdates && f.name === TRIP_UPDATES_FEED);
    if (skip) paused.push(f.name);
    return !skip;
  });
  const started = now();
  const slots = toFetch.flatMap((f) => {
    const seconds = fetchSeconds(f, scheduledMs);
    const shift = Math.max(0, started - (scheduledMs + (seconds[0] ?? 0) * 1000));
    return seconds.map((s) => ({ f, slot: scheduledMs + s * 1000, at: scheduledMs + s * 1000 + shift }));
  });
  const feeds = await Promise.all(
    slots.map(async ({ f, slot, at }) => {
      const wait = at - now();
      if (wait > 0) await sleep(wait);
      return collectFeed(env, f, slot, fetchFn, now);
    }),
  );
  return { scheduledAt: new Date(scheduledMs).toISOString(), paused, feeds, ...(state.note && { note: state.note }) };
}
