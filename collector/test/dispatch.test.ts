import { describe, expect, it } from "vitest";
import { dispatchCompaction } from "../src/dispatch";
import { dispatchStatusKey } from "../src/keys";
import { GH_TOKEN, T0, makeEnv, steppingClock, stubFetch } from "./helpers";

const ok = (expires?: string) =>
  new Response(null, { status: 204, headers: expires ? { "github-authentication-token-expiration": expires } : {} });

describe("dispatchCompaction", () => {
  it("posts a workflow_dispatch for main and records the result", async () => {
    const { env, bucket } = makeEnv();
    const { fn, calls } = stubFetch(() => ok("2027-02-16 17:23:41 UTC"));
    const result = await dispatchCompaction(env, fn, steppingClock(T0));

    expect(result).toEqual({
      outcome: "dispatched",
      at: "2026-11-17T15:00:00.000Z",
      status: 204,
      tokenExpires: "2027-02-16 17:23:41 UTC",
    });
    expect(calls[0]!.url).toBe("https://api.github.com/repos/owner/repo/actions/workflows/compact.yml/dispatches");
    expect(calls[0]!.init?.method).toBe("POST");
    expect(JSON.parse(String(calls[0]!.init?.body))).toEqual({ ref: "main" });
    expect((calls[0]!.init?.headers as Record<string, string>).Authorization).toBe(`Bearer ${GH_TOKEN}`);
    expect(JSON.parse(bucket.text(dispatchStatusKey("miami"))!)).toEqual(result);
  });

  it("warns when the token is close to expiring", async () => {
    const { env } = makeEnv();
    const result = await dispatchCompaction(env, stubFetch(() => ok("2026-11-27 00:00:00 UTC")).fn, steppingClock(T0));
    expect(result.tokenWarning).toBe("GitHub token expires in 9 days");
  });

  it("reports HTTP errors", async () => {
    const { env, bucket } = makeEnv();
    const result = await dispatchCompaction(env, stubFetch(() => new Response("bad creds", { status: 401 })).fn, steppingClock(T0));
    expect(result).toMatchObject({ outcome: "error", status: 401, error: "HTTP 401" });
    expect(bucket.text(dispatchStatusKey("miami"))).toBeDefined();
  });

  it("never records the token, even inside an error message", async () => {
    const { env, bucket } = makeEnv();
    const fn = stubFetch(() => {
      throw new TypeError(`connection failed for ${GH_TOKEN}`);
    }).fn;
    const result = await dispatchCompaction(env, fn, steppingClock(T0));
    expect(result.error).toBe("TypeError: connection failed for <redacted>");
    expect(bucket.text(dispatchStatusKey("miami"))).not.toContain(GH_TOKEN);
  });

  it("skips without a token and makes no request", async () => {
    const { env } = makeEnv();
    delete env.GITHUB_TOKEN;
    const { fn, calls } = stubFetch(() => ok());
    const result = await dispatchCompaction(env, fn, steppingClock(T0));
    expect(result.outcome).toBe("skipped");
    expect(calls).toHaveLength(0);
  });
});
