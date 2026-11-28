import { describe, expect, it, vi } from "vitest";
import { collectFeed, dueFeeds, fetchSeconds, runMinute } from "../src/collect";
import { FEEDS, FETCH_ATTEMPTS, FETCH_TIMEOUT_MS, VP_20S_FROM } from "../src/config";
import { controlStateKey } from "../src/keys";
import { SECRET, T0, bytes, makeEnv, steppingClock, stubFetch } from "./helpers";

const VP = FEEDS.find((f) => f.name === "vehicle-positions")!;
const TU = FEEDS.find((f) => f.name === "trip-updates")!;
const protobuf = (n: number) =>
  new Response(bytes(n), { status: 200, headers: { "content-type": "application/x-protobuf" } });

describe("dueFeeds", () => {
  it("fetches both feeds on 5-minute boundaries and only VP otherwise", () => {
    expect(dueFeeds(T0).map((f) => f.name)).toEqual(["vehicle-positions", "trip-updates"]);
    for (let m = 1; m < 5; m++) {
      expect(dueFeeds(T0 + m * 60_000).map((f) => f.name)).toEqual(["vehicle-positions"]);
    }
    expect(dueFeeds(T0 + 5 * 60_000)).toHaveLength(2);
  });

  it("schedules exactly 1,440 VP and 288 TU fetches per UTC day", () => {
    const counts: Record<string, number> = {};
    for (let m = 0; m < 1440; m++) {
      for (const f of dueFeeds(Date.UTC(2026, 10, 17) + m * 60_000)) counts[f.name] = (counts[f.name] ?? 0) + 1;
    }
    expect(counts).toEqual({ "vehicle-positions": 1440, "trip-updates": 288 });
  });

  it("stays within the Swiftly limit of 180 requests per 15 minutes at either cadence", () => {
    for (const [start, expected] of [
      [T0, 18],
      [VP_20S_FROM, 48],
    ] as const) {
      let requests = 0;
      for (let m = 0; m < 15; m++) {
        const minute = start + m * 60_000;
        for (const f of dueFeeds(minute)) requests += fetchSeconds(f, minute).length;
      }
      expect(requests).toBe(expected);
      expect(requests * FETCH_ATTEMPTS).toBeLessThanOrEqual(180); // every fetch retried
    }
  });

  it("fetches positions every minute before the switch and every 20 s from it", () => {
    expect(fetchSeconds(VP, VP_20S_FROM - 60_000)).toEqual([0]);
    expect(fetchSeconds(VP, VP_20S_FROM)).toEqual([0, 20, 40]);
    expect(fetchSeconds(TU, VP_20S_FROM)).toEqual([0]);
    expect(new Date(VP_20S_FROM).toISOString()).toBe("2026-11-27T05:00:00.000Z"); // pipeline agencies.py mirrors it
  });
});

describe("collectFeed", () => {
  it("stores the body unchanged with heartbeat metadata, and sends the key as Authorization", async () => {
    const { env, bucket } = makeEnv();
    const { fn, calls } = stubFetch(() => protobuf(1234));
    const result = await collectFeed(env, VP, T0, fn, steppingClock(T0 + 500, 250));

    expect(calls).toHaveLength(1);
    expect(calls[0]!.url).toBe("https://api.example.test/real-time/miami/gtfs-rt-vehicle-positions");
    const headers = calls[0]!.init?.headers as Record<string, string>;
    expect(headers.Authorization).toBe(SECRET);
    expect(headers["User-Agent"]).toBe("transit-reliability-collector/0.1");

    expect(result).toMatchObject({ ok: true, status: 200, bytes: 1234, latencyMs: 250 });
    const stored = bucket.objects.get("raw/miami/vehicle-positions/2026-11-17/150000.pb")!;
    expect(stored.body).toEqual(bytes(1234));
    expect(stored.customMetadata).toEqual({
      scheduledAt: "2026-11-17T15:00:00.000Z",
      fetchedAt: "2026-11-17T15:00:00.500Z",
      status: "200",
      latencyMs: "250",
      bytes: "1234",
      contentType: "application/x-protobuf",
      attempts: "1",
    });
    expect(bucket.ops.put).toBe(1);
  });

  it("writes an error marker instead of the body on HTTP errors, without leaking the key", async () => {
    const { env, bucket } = makeEnv();
    const { fn } = stubFetch(() => new Response(`bad key ${SECRET}`, { status: 401 }));
    const result = await collectFeed(env, TU, T0, fn, steppingClock(T0));

    expect(result).toMatchObject({ ok: false, status: 401, error: "HTTP 401", attempts: 1 }); // 4xx: no retry
    expect(bucket.objects.has("raw/miami/trip-updates/2026-11-17/150000.pb")).toBe(false);
    const marker = bucket.text("raw/miami/trip-updates/2026-11-17/150000.err.json")!;
    expect(JSON.parse(marker)).toMatchObject({ feed: "trip-updates", status: "401", error: "HTTP 401" });
    expect(marker).not.toContain(SECRET);
  });

  it("records network errors and timeouts, redacting the key from the message", async () => {
    const { env, bucket } = makeEnv();
    const { fn } = stubFetch(() => {
      throw new Error(`connect failed for ${SECRET}`);
    });
    const result = await collectFeed(env, VP, T0, fn, steppingClock(T0));

    expect(result).toMatchObject({ ok: false, attempts: 2 });
    expect(result.error).toContain("<redacted>");
    expect(result.error).not.toContain(SECRET);
    expect(bucket.text("raw/miami/vehicle-positions/2026-11-17/150000.err.json")).not.toContain(SECRET);
  });

  it("gives trip updates (about 1 MB) twice as long as vehicle positions per attempt", async () => {
    const limits: number[] = [];
    const real = AbortSignal.timeout.bind(AbortSignal);
    const spy = vi.spyOn(AbortSignal, "timeout").mockImplementation((ms: number) => {
      limits.push(ms);
      return real(ms);
    });
    try {
      for (const feed of [VP, TU]) {
        const { env } = makeEnv();
        const { fn } = stubFetch(() => protobuf(500));
        await collectFeed(env, feed, T0, fn, steppingClock(T0));
      }
    } finally {
      spy.mockRestore();
    }
    expect(limits).toEqual([FETCH_TIMEOUT_MS, 20_000]);
  });

  it("retries once after a timeout and stores the second response", async () => {
    const { env, bucket } = makeEnv();
    let n = 0;
    const { fn, calls } = stubFetch(() => {
      if (n++ === 0) throw new DOMException("The operation was aborted due to timeout", "TimeoutError");
      return protobuf(500);
    });
    const result = await collectFeed(env, VP, T0, fn, steppingClock(T0));
    expect(calls).toHaveLength(2);
    expect(result).toMatchObject({ ok: true, bytes: 500, attempts: 2 });
    expect(result.error).toBeUndefined();
    expect(bucket.objects.get("raw/miami/vehicle-positions/2026-11-17/150000.pb")!.customMetadata?.attempts).toBe("2");
    expect(bucket.ops.put).toBe(1);
  });

  it("retries a 5xx once, then writes one error marker", async () => {
    const { env, bucket } = makeEnv();
    const { fn, calls } = stubFetch(() => new Response("busy", { status: 503 }));
    const result = await collectFeed(env, VP, T0, fn, steppingClock(T0));
    expect(calls).toHaveLength(2);
    expect(result).toMatchObject({ ok: false, status: 503, attempts: 2 });
    expect([...bucket.objects.keys()]).toEqual(["raw/miami/vehicle-positions/2026-11-17/150000.err.json"]);
  });

  it("rejects empty bodies", async () => {
    const { env } = makeEnv();
    const { fn } = stubFetch(() => new Response(new Uint8Array(0), { status: 200 }));
    expect((await collectFeed(env, VP, T0, fn, steppingClock(T0))).error).toBe("empty body");
  });

  it("rejects bodies over the per-feed cap, whether or not content-length is declared", async () => {
    const { env, bucket } = makeEnv();
    const over = VP.maxBytes + 1;

    const undeclared = stubFetch(() => protobuf(over));
    const r1 = await collectFeed(env, VP, T0, undeclared.fn, steppingClock(T0));
    expect(r1.error).toMatch(/exceeds cap/);

    const declared = stubFetch(
      () => new Response(bytes(10), { status: 200, headers: { "content-length": String(over) } }),
    );
    const r2 = await collectFeed(env, VP, T0 + 60_000, declared.fn, steppingClock(T0));
    expect(r2.error).toMatch(/declared size/);

    expect([...bucket.objects.keys()].every((k) => k.endsWith(".err.json"))).toBe(true);
  });

  it("reports R2 write failures instead of throwing", async () => {
    const { env, bucket } = makeEnv();
    bucket.failPuts = true;
    const { fn } = stubFetch(() => protobuf(10));
    const result = await collectFeed(env, VP, T0, fn, steppingClock(T0));
    expect(result.ok).toBe(false);
    expect(result.error).toMatch(/R2 put failed/);
  });
});

describe("runMinute", () => {
  const ok = () => stubFetch(() => protobuf(100));

  it("from the switch, fetches positions at :00, :20 and :40, waiting for each slot", async () => {
    const { env, bucket } = makeEnv();
    const { fn, calls } = ok();
    let t = VP_20S_FROM + 1_000; // the cron run starts a second late
    const waits: number[] = [];
    const sleep = async (ms: number) => {
      const until = t + ms;
      waits.push(ms);
      await Promise.resolve(); // every slot computes its wait before the clock moves
      t = Math.max(t, until);
    };
    const result = await runMinute(env, VP_20S_FROM, fn, () => t, sleep);
    expect(calls).toHaveLength(4); // 3 positions + trip updates (a 5-minute boundary)
    expect(waits.sort((a, b) => a - b)).toEqual([20_000, 40_000]); // spaced from the actual start
    expect(result.feeds.every((f) => f.ok)).toBe(true);
    expect([...bucket.objects.keys()].filter((k) => k.startsWith("raw/")).sort()).toEqual([
      "raw/miami/trip-updates/2026-11-27/050000.pb",
      "raw/miami/vehicle-positions/2026-11-27/050000.pb",
      "raw/miami/vehicle-positions/2026-11-27/050020.pb",
      "raw/miami/vehicle-positions/2026-11-27/050040.pb",
    ]);
    expect(bucket.ops).toEqual({ get: 1, put: 4, list: 0 });
  });

  it("when the run starts late, shifts every slot by the delay so fetches stay 20 s apart", async () => {
    const { env, bucket } = makeEnv();
    const { fn, calls } = ok();
    const minute = VP_20S_FROM + 60_000;
    const start = minute + 28_000; // measured: cron runs start ~28 s after the minute
    const waits: number[] = [];
    await runMinute(env, minute, fn, () => start, async (ms) => {
      waits.push(ms);
    });
    expect(calls).toHaveLength(3);
    // Fetches at :28 (no wait), :48 and :08 of the next minute. Unshifted, :00 and :20 would both run at :28.
    expect(waits.sort((a, b) => a - b)).toEqual([20_000, 40_000]);
    expect([...bucket.objects.keys()].filter((k) => k.startsWith("raw/")).sort()).toEqual([
      "raw/miami/vehicle-positions/2026-11-27/050100.pb",
      "raw/miami/vehicle-positions/2026-11-27/050120.pb",
      "raw/miami/vehicle-positions/2026-11-27/050140.pb",
    ]); // keys still name the slots
  });

  it("does not shift slots when the run starts on time", async () => {
    const { env } = makeEnv();
    const { fn } = ok();
    const waits: number[] = [];
    await runMinute(env, VP_20S_FROM + 60_000, fn, () => VP_20S_FROM + 60_000, async (ms) => {
      waits.push(ms);
    });
    expect(waits.sort((a, b) => a - b)).toEqual([20_000, 40_000]);
  });

  it("fetches both feeds in parallel on a 5-minute boundary", async () => {
    const { env, bucket } = makeEnv();
    const { fn, calls } = ok();
    const result = await runMinute(env, T0, fn, steppingClock(T0));
    expect(calls).toHaveLength(2);
    expect(result.feeds.every((f) => f.ok)).toBe(true);
    expect(result.paused).toEqual([]);
    // 1 control-state read + 2 writes per run: the per-minute op budget.
    expect(bucket.ops).toEqual({ get: 1, put: 2, list: 0 });
  });

  it("skips trip updates when the budget check paused them", async () => {
    const { env, bucket } = makeEnv();
    await bucket.put(controlStateKey("miami"), JSON.stringify({ pauseTripUpdates: true, pauseAll: false }));
    const { fn, calls } = ok();
    const result = await runMinute(env, T0, fn, steppingClock(T0));
    expect(calls.map((c) => c.url)).toEqual(["https://api.example.test/real-time/miami/gtfs-rt-vehicle-positions"]);
    expect(result.paused).toEqual(["trip-updates"]);
  });

  it("rounds an off-minute scheduled time down to the minute for keys and due feeds", async () => {
    const { env, bucket } = makeEnv();
    const { fn } = ok();
    const result = await runMinute(env, T0 + 21_585, fn, steppingClock(T0));
    expect(result.scheduledAt).toBe("2026-11-17T15:00:00.000Z");
    expect([...bucket.objects.keys()].sort()).toEqual([
      "raw/miami/trip-updates/2026-11-17/150000.pb",
      "raw/miami/vehicle-positions/2026-11-17/150000.pb",
    ]);
  });

  it("fetches and stores nothing when everything is paused", async () => {
    const { env, bucket } = makeEnv();
    await bucket.put(controlStateKey("miami"), JSON.stringify({ pauseTripUpdates: true, pauseAll: true }));
    const putsBefore = bucket.ops.put;
    const { fn, calls } = ok();
    const result = await runMinute(env, T0, fn, steppingClock(T0));
    expect(calls).toHaveLength(0);
    expect(bucket.ops.put).toBe(putsBefore);
    expect(result.paused).toEqual(["vehicle-positions", "trip-updates"]);
  });

  it("still collects vehicle positions when the control-state read throws", async () => {
    const { env, bucket } = makeEnv();
    bucket.failGets = true;
    const { fn } = ok();
    const result = await runMinute(env, T0, fn, steppingClock(T0));
    expect(result.feeds.map((f) => [f.feed, f.ok])).toEqual([["vehicle-positions", true]]);
    expect(result.paused).toEqual(["trip-updates"]);
    expect(result.note).toMatch(/simulated R2 read outage/);
    expect(bucket.objects.has("raw/miami/vehicle-positions/2026-11-17/150000.pb")).toBe(true);
  });

  it("pauses trip updates when the control state is unreadable", async () => {
    const { env, bucket } = makeEnv();
    await bucket.put(controlStateKey("miami"), "{not json");
    const { fn } = ok();
    const result = await runMinute(env, T0, fn, steppingClock(T0));
    expect(result.paused).toEqual(["trip-updates"]);
    expect(result.feeds.map((f) => f.feed)).toEqual(["vehicle-positions"]);
  });
});
