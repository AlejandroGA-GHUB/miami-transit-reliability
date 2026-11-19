import { describe, expect, it } from "vitest";
import { parseHash, routeHref } from "./router";

describe("router", () => {
  it("parses every page", () => {
    expect(parseHash("")).toEqual({ page: "overview" });
    expect(parseHash("#/")).toEqual({ page: "overview" });
    expect(parseHash("#/routes")).toEqual({ page: "routes" });
    expect(parseHash("#/routes/77/")).toEqual({ page: "route", key: "77" });
    expect(parseHash("#/health")).toEqual({ page: "health" });
    expect(parseHash("#/nope")).toEqual({ page: "not-found", path: "/nope" });
  });

  it("round-trips route keys that need escaping", () => {
    const href = routeHref("A/B 1");
    expect(parseHash(href)).toEqual({ page: "route", key: "A/B 1" });
  });
});
