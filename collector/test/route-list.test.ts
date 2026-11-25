import { describe, expect, it } from "vitest";
import { archiveRouteList } from "../src/route-list";
import { SECRET, T0, makeEnv, steppingClock, stubFetch } from "./helpers";

const LIST = JSON.stringify({
  success: true,
  route: "/info/miami/routes GET",
  data: { agencyKey: "miami", routes: [{ id: "31381", shortName: "2", type: "3" }] },
});

describe("archiveRouteList", () => {
  it("stores the response byte-for-byte under the fetch time", async () => {
    const { env, bucket } = makeEnv();
    const { fn, calls } = stubFetch(() => new Response(LIST, { status: 200 }));
    const result = await archiveRouteList(env, fn, steppingClock(T0));

    expect(result).toEqual({
      outcome: "stored",
      key: "swiftly/miami/routes/2026-11-17T150000Z.json",
      bytes: LIST.length,
      routes: 1,
      attempts: 1,
    });
    expect(calls[0]!.url).toBe("https://api.example.test/info/miami/routes");
    expect(calls[0]!.init?.headers).toMatchObject({ Authorization: SECRET });
    expect(bucket.text("swiftly/miami/routes/2026-11-17T150000Z.json")).toBe(LIST);
  });

  it("retries a server error once", async () => {
    const { env } = makeEnv();
    let n = 0;
    const { fn } = stubFetch(() => (n++ === 0 ? new Response("busy", { status: 503 }) : new Response(LIST)));
    expect(await archiveRouteList(env, fn, steppingClock(T0))).toMatchObject({ outcome: "stored", attempts: 2 });
  });

  it("stores nothing for a client error, a non-JSON body or an empty list", async () => {
    for (const res of [
      () => new Response("no", { status: 403 }),
      () => new Response("<html>"),
      () => new Response(JSON.stringify({ data: { routes: [] } })),
    ]) {
      const { env, bucket } = makeEnv();
      const result = await archiveRouteList(env, stubFetch(res).fn, steppingClock(T0));
      expect(result.outcome).toBe("error");
      expect(bucket.objects.size).toBe(0);
    }
  });

  it("never puts the API key in an error", async () => {
    const { env } = makeEnv();
    const { fn } = stubFetch(() => {
      throw new Error(`connect failed for key ${SECRET}`);
    });
    const result = await archiveRouteList(env, fn, steppingClock(T0));
    expect(result).toMatchObject({ outcome: "error", attempts: 2 });
    expect(JSON.stringify(result)).not.toContain(SECRET);
  });
});
