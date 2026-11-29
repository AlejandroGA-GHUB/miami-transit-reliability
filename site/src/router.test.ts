import { describe, expect, it } from "vitest";
import { href, parseHash, routeHref } from "./router";

describe("router", () => {
  it("parses every page", () => {
    expect(parseHash("")).toEqual({ page: "overview", query: {} });
    expect(parseHash("#/")).toEqual({ page: "overview", query: {} });
    expect(parseHash("#/routes")).toEqual({ page: "routes", query: {} });
    expect(parseHash("#/routes/77/")).toEqual({ page: "route", key: "77", query: {} });
    expect(parseHash("#/quality")).toEqual({ page: "quality", query: {} });
    expect(parseHash("#/downloads")).toEqual({ page: "downloads", query: {} });
    expect(parseHash("#/nope")).toEqual({ page: "not-found", path: "/nope", query: {} });
  });

  it("keeps each view's controls in the query", () => {
    expect(parseHash("#/explore?metric=late_rate&by=ranking")).toEqual({
      page: "explore",
      query: { metric: "late_rate", by: "ranking" },
    });
    expect(parseHash(href("explore", { metric: "late_rate", r1: "" }))).toEqual({ page: "explore", query: { metric: "late_rate" } });
  });

  it("sends old links to their new places", () => {
    expect(parseHash("#/health")).toEqual({ page: "quality", query: {} });
    expect(parseHash("#/frequent")).toEqual({ page: "routes", query: { frequent: "1" } });
  });

  it("round-trips route keys that need escaping", () => {
    expect(parseHash(routeHref("A/B 1", { tab: "list" }))).toEqual({ page: "route", key: "A/B 1", query: { tab: "list" } });
  });
});
