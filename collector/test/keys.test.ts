import { describe, expect, it } from "vitest";
import { errorKey, rawKey, staticFetchedKey, usageKey, utcDate, utcTime } from "../src/keys";

describe("keys", () => {
  it("formats raw keys with the UTC date and HHmmss", () => {
    expect(rawKey("miami", "vehicle-positions", Date.UTC(2026, 10, 17, 4, 5, 6))).toBe(
      "raw/miami/vehicle-positions/2026-11-17/040506.pb",
    );
  });

  it("uses UTC, not local time, across midnight", () => {
    const justBefore = Date.UTC(2026, 10, 17, 23, 59, 0);
    const justAfter = Date.UTC(2026, 10, 18, 0, 0, 0);
    expect(utcDate(justBefore)).toBe("2026-11-17");
    expect(utcTime(justBefore)).toBe("235900");
    expect(utcDate(justAfter)).toBe("2026-11-18");
    expect(utcTime(justAfter)).toBe("000000");
  });

  it("puts error markers next to the raw object they replace", () => {
    const ms = Date.UTC(2026, 0, 2, 3, 4, 0);
    expect(errorKey("miami", "trip-updates", ms)).toBe("raw/miami/trip-updates/2026-01-02/030400.err.json");
  });

  it("formats usage and static keys", () => {
    const ms = Date.UTC(2026, 10, 17, 9, 15, 0);
    expect(usageKey("miami", ms)).toBe("control/miami/usage/2026-11-17.json");
    expect(staticFetchedKey("miami", ms)).toBe("gtfs/miami/fetched/2026-11-17T091500Z.zip");
  });
});
