import { describe, expect, it } from "vitest";
import { checkBudget, levelFor } from "../src/budget";
import { BUDGET, R2_FREE_STORAGE_BYTES } from "../src/config";
import { readControlState } from "../src/control";
import { controlStateKey, usageKey } from "../src/keys";
import { FakeBucket } from "./fake-bucket";
import { T0 } from "./helpers";

describe("levelFor", () => {
  it("maps storage fractions to budget levels at the configured thresholds", () => {
    expect(levelFor(0)).toBe("ok");
    expect(levelFor(BUDGET.warn - 1e-9)).toBe("ok");
    expect(levelFor(BUDGET.warn)).toBe("warn");
    expect(levelFor(BUDGET.pauseTripUpdates)).toBe("pause-trip-updates");
    expect(levelFor(BUDGET.pauseAll)).toBe("pause-all");
    expect(levelFor(1.5)).toBe("pause-all");
  });

  it("keeps every pause threshold below the free-tier limit", () => {
    expect(BUDGET.warn).toBeLessThan(BUDGET.pauseTripUpdates);
    expect(BUDGET.pauseTripUpdates).toBeLessThan(BUDGET.pauseAll);
    expect(BUDGET.pauseAll).toBeLessThan(1);
  });
});

describe("checkBudget", () => {
  it("sums all objects across list pages and groups them by prefix", async () => {
    const bucket = new FakeBucket();
    for (let i = 0; i < 2500; i++) bucket.seed(`raw/miami/vehicle-positions/2026-11-17/${String(i).padStart(6, "0")}.pb`, 10);
    bucket.seed("gtfs/miami/fetched/a.zip", 5000);

    const report = await checkBudget(bucket.asR2(), "miami", T0);
    expect(report.totalObjects).toBe(2501);
    expect(report.totalBytes).toBe(30_000);
    expect(report.listPages).toBe(3);
    expect(report.byPrefix).toEqual({
      "raw/miami": { bytes: 25_000, objects: 2500 },
      "gtfs/miami": { bytes: 5000, objects: 1 },
    });
    expect(report.level).toBe("ok");
    expect(JSON.parse(bucket.text(usageKey("miami", T0))!)).toMatchObject({ totalBytes: 30_000 });
  });

  it.each([
    [0.79, { pauseTripUpdates: false, pauseAll: false, level: "ok" }],
    [0.85, { pauseTripUpdates: false, pauseAll: false, level: "warn" }],
    [0.92, { pauseTripUpdates: true, pauseAll: false, level: "pause-trip-updates" }],
    [0.96, { pauseTripUpdates: true, pauseAll: true, level: "pause-all" }],
  ])("writes control state that the collector obeys at %s of the allowance", async (fraction, expected) => {
    const bucket = new FakeBucket();
    bucket.seed("raw/miami/big.pb", Math.round(fraction * R2_FREE_STORAGE_BYTES));
    await checkBudget(bucket.asR2(), "miami", T0);

    const state = await readControlState(bucket.asR2(), "miami");
    expect(state).toMatchObject(expected);
    expect(JSON.parse(bucket.text(controlStateKey("miami"))!).checkedAt).toBe("2026-11-17T15:00:00.000Z");
  });

  it("lifts the pause once storage drops back under the threshold", async () => {
    const bucket = new FakeBucket();
    bucket.seed("raw/miami/big.pb", 0.92 * R2_FREE_STORAGE_BYTES);
    await checkBudget(bucket.asR2(), "miami", T0);
    expect((await readControlState(bucket.asR2(), "miami")).pauseTripUpdates).toBe(true);

    bucket.objects.delete("raw/miami/big.pb");
    await checkBudget(bucket.asR2(), "miami", T0 + 3_600_000);
    expect((await readControlState(bucket.asR2(), "miami")).pauseTripUpdates).toBe(false);
  });
});
