import { describe, expect, it } from "vitest";
import { staticLatestKey } from "../src/keys";
import { archiveStaticGtfs } from "../src/static-gtfs";
import { T0, bytes, makeEnv, steppingClock, stubFetch } from "./helpers";

const zip = (n: number, etag = '"v1"') =>
  new Response(bytes(n), {
    status: 200,
    headers: { etag, "last-modified": "Tue, 17 Nov 2026 15:59:15 GMT", "content-length": String(n) },
  });

describe("archiveStaticGtfs", () => {
  it("stores the first download and records its validators", async () => {
    const { env, bucket } = makeEnv();
    const { fn, calls } = stubFetch(() => zip(2048));
    const result = await archiveStaticGtfs(env, fn, steppingClock(T0));

    expect(result).toEqual({ outcome: "stored", key: "gtfs/miami/fetched/2026-11-17T150000Z.zip", bytes: 2048 });
    expect(calls[0]!.init?.headers).toEqual({ "User-Agent": "transit-reliability-collector/0.1" });
    expect(JSON.parse(bucket.text(staticLatestKey("miami"))!)).toMatchObject({
      etag: '"v1"',
      lastModified: "Tue, 17 Nov 2026 15:59:15 GMT",
      bytes: 2048,
    });
  });

  it("sends conditional headers next time and stores nothing on 304", async () => {
    const { env, bucket } = makeEnv();
    await archiveStaticGtfs(env, stubFetch(() => zip(2048)).fn, steppingClock(T0));
    const objectsBefore = bucket.objects.size;

    const { fn, calls } = stubFetch(() => new Response(null, { status: 304 }));
    const result = await archiveStaticGtfs(env, fn, steppingClock(T0 + 86_400_000));
    expect(result.outcome).toBe("unchanged");
    expect(calls[0]!.init?.headers).toEqual({
      "User-Agent": "transit-reliability-collector/0.1",
      "If-None-Match": '"v1"',
      "If-Modified-Since": "Tue, 17 Nov 2026 15:59:15 GMT",
    });
    expect(bucket.objects.size).toBe(objectsBefore);
  });

  it("skips the download when the server ignores conditionals but ETag and size match", async () => {
    const { env, bucket } = makeEnv();
    await archiveStaticGtfs(env, stubFetch(() => zip(2048)).fn, steppingClock(T0));
    const objectsBefore = bucket.objects.size;
    const result = await archiveStaticGtfs(env, stubFetch(() => zip(2048)).fn, steppingClock(T0 + 86_400_000));
    expect(result).toEqual({ outcome: "unchanged", reason: "same ETag and size" });
    expect(bucket.objects.size).toBe(objectsBefore);
  });

  it("stores a new copy when the ETag changes", async () => {
    const { env, bucket } = makeEnv();
    await archiveStaticGtfs(env, stubFetch(() => zip(2048)).fn, steppingClock(T0));
    const result = await archiveStaticGtfs(env, stubFetch(() => zip(4096, '"v2"')).fn, steppingClock(T0 + 86_400_000));
    expect(result.outcome).toBe("stored");
    expect([...bucket.objects.keys()].filter((k) => k.endsWith(".zip"))).toHaveLength(2);
  });

  it("reports HTTP errors without storing anything", async () => {
    const { env, bucket } = makeEnv();
    const result = await archiveStaticGtfs(env, stubFetch(() => new Response("down", { status: 503 })).fn, steppingClock(T0));
    expect(result).toEqual({ outcome: "error", error: "HTTP 503" });
    expect(bucket.objects.size).toBe(0);
  });
});
