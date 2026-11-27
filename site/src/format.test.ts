import { describe, expect, it } from "vitest";
import { basisOf, METRIC } from "./metrics";
import { addDays, compareRouteKeys, count, datesInWindow, dateLabel, delay, duration, localTime, pct } from "./format";

describe("format", () => {
  it("formats rates, counts and missing values", () => {
    expect(pct(0.0669)).toBe("6.7%");
    expect(pct(1 / 3, 0)).toBe("33%");
    expect(pct(null)).toBe("–");
    expect(count(7721)).toBe("7,721");
    expect(count(undefined)).toBe("–");
  });

  it("formats durations and signed delays", () => {
    expect(duration(175)).toBe("2 min 55 s");
    expect(duration(47.4)).toBe("47 s");
    expect(duration(300)).toBe("5 min");
    expect(delay(93.9)).toBe("+1 min 34 s");
    expect(delay(-13.5)).toBe("−14 s");
  });

  it("reads service dates as calendar dates and local times without converting zones", () => {
    expect(dateLabel("2026-11-18")).toBe("Wed, Nov 18");
    expect(localTime("2026-11-17T09:30:00-05:00", "2026-11-17")).toBe("9:30 AM");
    expect(localTime("2026-11-18T00:50:00-05:00", "2026-11-17")).toBe("12:50 AM (next day)");
    expect(localTime("2026-11-17T12:05:00-05:00", "2026-11-17")).toBe("12:05 PM");
  });

  it("does date windows across month ends", () => {
    expect(addDays("2026-12-01", -1)).toBe("2026-11-30");
    expect(datesInWindow(["2026-11-17", "2026-11-18", "2026-11-25"], "2026-11-25", 7)).toBe(1);
    expect(datesInWindow(["2026-11-19", "2026-11-25"], "2026-11-25", 7)).toBe(2);
  });

  it("sorts route keys naturally", () => {
    expect(["MMI", "100", "9", "77", "2600", "CGABLE", "11"].sort(compareRouteKeys)).toEqual([
      "9", "11", "77", "100", "2600", "CGABLE", "MMI",
    ]);
  });
});

describe("basis of a rate", () => {
  it("says why a rate is blank instead of a count that reads like 0%", () => {
    const m = METRIC.on_time_rate;
    expect(basisOf(m, { on_time: 0, timepoints_judged: 3, on_time_rate: null })).toBe("Only 3 stop checks: too few for a rate");
    expect(basisOf(m, { on_time: 0, timepoints_judged: 0, on_time_rate: null })).toBe("No stop checks");
    expect(basisOf(m, { on_time: 17, timepoints_judged: 20, on_time_rate: 0.85 })).toBe("17 of 20 stop checks");
    expect(basisOf(m, { on_time: 6, timepoints_judged: 57, observed: 1134, on_time_rate: 0.105 })).toBe("6 of 57 stop checks, from 1,134 observed trips");
  });
});
