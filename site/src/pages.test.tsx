// Renders every page from the golden fixture (built by the pipeline from two hand-built days with known
// answers; see pipeline/tests/test_site_fixture.py) and checks the figures the pipeline tests prove.
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { LineChart } from "./components/LineChart";
import { AboutView } from "./pages/About";
import { ExploreView } from "./pages/Explore";
import { MethodologyView } from "./pages/Methodology";
import { OverviewView } from "./pages/Overview";
import { QualityView } from "./pages/Quality";
import { RouteView } from "./pages/Route";
import { RoutesView } from "./pages/Routes";
import type { FeedHealth, Frequent, Overview, RouteDetail, SiteIndex } from "./types";

const fixture = <T,>(file: string): T =>
  JSON.parse(readFileSync(new URL(`./fixtures/golden/miami/${file}`, import.meta.url), "utf8")) as T;
const index = fixture<SiteIndex>("index.json");
const overview = fixture<Overview>("overview.json");
const frequent = fixture<Frequent>("frequent.json");
const health = fixture<FeedHealth>("feed-health.json");
const route = (key: string) => fixture<RouteDetail>(`routes/${key}.json`);
const text = (html: string) =>
  html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ");
const noop = () => undefined;

describe("overview", () => {
  it("shows the 7-day bus figures and flags the missing days", () => {
    const t = text(renderToStaticMarkup(<OverviewView index={index} overview={overview} />));
    expect(t).toContain("Trips unobserved 20.0% 2 of 10 trips");
    expect(t).toContain("On time 69.2% 9 of 13 stop checks, from 7 observed trips");
    expect(t).toContain("Partial data");
    expect(t).toContain("2 of 7 days have data");
  });

  it("shows nothing judged on a day without data instead of a rate", () => {
    const t = text(renderToStaticMarkup(<OverviewView index={index} overview={overview} query={{ period: "1d" }} />));
    expect(t).toContain("Trips unobserved – 0 of 0 trips");
  });

  it("disables on-time for rail with the reason, and the chart follows the selected tile", () => {
    const rail = text(renderToStaticMarkup(<OverviewView index={index} overview={overview} query={{ mode: "ALL_RAIL" }} />));
    expect(rail).toContain("On time n/a Trains are judged by the time between them instead");
    expect(rail).toContain("riders don't plan around a timetable"); // the ⓘ says why, in plain words
    const late = text(renderToStaticMarkup(<OverviewView index={index} overview={overview} query={{ metric: "canceled_rate" }} />));
    expect(late).toContain("Trips canceled, Metrobus, daily");
  });

  it("explains the cancellation's warning and singular counts read correctly", () => {
    const t = text(renderToStaticMarkup(<OverviewView index={index} overview={overview} />));
    expect(t).toContain("1 trip canceled (10.0% of judged trips), 7 days");
    expect(t).toMatch(/1 hour or more before 1 100%/);
  });

  it("counts trips shown canceled that ran anyway, as context", () => {
    const w = overview.trip_detail["7d"];
    const bus = w.ALL_BUS!;
    const o = { ...overview, trip_detail: { ...overview.trip_detail, "7d": { ...w, ALL_BUS: { ...bus, totals: { ...bus.totals, canceled_then_ran: 3 } } } } };
    const t = text(renderToStaticMarkup(<OverviewView index={index} overview={o} />));
    expect(t).toContain("3 more trips were shown as canceled in the feed but ran anyway. They count as normal trips.");
  });

  it("explains routes under review and the rate without them", () => {
    expect(text(renderToStaticMarkup(<OverviewView index={index} overview={overview} />))).not.toContain("under review");
    const review = { service_date: overview.latest_date, routes: ["MB-COL"], trips: 59, unobserved_rate_without: 0.0955 };
    const t = text(renderToStaticMarkup(<OverviewView index={index} overview={{ ...overview, under_review: review }} />));
    expect(t).toContain("route MB-COL had no trips observed at all and is under review");
    expect(t).toContain("its 59 trips count as unobserved. Without them, that day's unobserved rate was 9.6%.");
  });
});

describe("explore", () => {
  const explore = (query: Record<string, string>, extra: Partial<Parameters<typeof ExploreView>[0]> = {}) =>
    text(renderToStaticMarkup(<ExploreView index={index} overview={overview} query={query} setQuery={noop} {...extra} />));

  it("defaults to bus trips unobserved by day, with the period's figure", () => {
    const t = explore({});
    expect(t).toContain("Trips unobserved, by day");
    expect(t).toContain("Metrobus, 30 days 20.0% 2 of 10 trips");
  });

  it("links ranked routes to their pages and sorts by rate, count or total either way", () => {
    // The golden routes have fewer judged trips than the real cut-off, so lower it to rank them.
    const ov = { ...overview, rank_min_judged: 1 };
    const order = (q: Record<string, string>) => {
      const html = renderToStaticMarkup(
        <ExploreView index={index} overview={ov} query={{ metric: "unobserved_rate", scope: "ALL_BUS", by: "ranking", period: "7d", ...q }} setQuery={noop} />,
      );
      const link = new RegExp('<a href="#/routes/([^"?]+)\\?tab=trips&amp;metric=unobserved_rate&amp;period=7d">', "g");
      return [...html.matchAll(link)].map((x) => x[1]);
    };
    // Unobserved: route 2 1 of 1 (100%), route 3 1 of 6 (16.7%), route 1 0 of 3 (0%).
    expect(order({})).toEqual(["2", "3", "1"]); // worst first by default
    expect(order({ dir: "asc" })).toEqual(["1", "3", "2"]);
    expect(order({ sort: "total" })).toEqual(["3", "1", "2"]); // most trips first
    expect(order({ sort: "count", dir: "asc" })).toEqual(["1", "2", "3"]); // fewest unobserved, ties by route
    const t = text(renderToStaticMarkup(<ExploreView index={index} overview={ov} query={{ metric: "unobserved_rate", scope: "ALL_BUS", by: "ranking" }} setQuery={noop} />));
    expect(t).toContain("Sort by");
    expect(t).toContain("Unobserved trips");
    expect(t).toContain("Highest first");
  });

  it("explains why on-time checks aren't one per observed trip", () => {
    const t = explore({ metric: "on_time_rate", scope: "ALL_BUS", by: "day", period: "7d" }, { frequent });
    expect(t).toContain("Why isn't every observed trip checked?");
    expect(t).toContain("so this counts stop checks, not trips");
  });

  it("ranks headways without low-coverage days, and says so", () => {
    const t = explore({ metric: "gap_rate", scope: "ALL_BUS", by: "ranking", period: "7d" }, { frequent });
    expect(t).toContain("Days when too few of a route's vehicles were in the feed are left out");
  });

  it("explains bunching in plain words, in plain sight", () => {
    const t = explore({ metric: "bunching_rate", scope: "routes", r1: "3" });
    expect(t).toContain("Buses or trains arriving almost together");
    expect(t).toContain("What's a headway?");
  });

  it("greys out what doesn't apply, with the reason", () => {
    const html = renderToStaticMarkup(<ExploreView index={index} overview={overview} query={{ scope: "ALL_RAIL" }} setQuery={noop} />);
    expect(html).toMatch(/<option value="on_time_rate" disabled="">On time \(buses only\)<\/option>/);
    expect(html).toMatch(/<option value="direction" disabled="">By direction \(pick a route\)<\/option>/);
  });

  it("moves an impossible choice to a possible one instead of showing nothing", () => {
    // Trips shown canceled have no daily series: the breakdown falls back to time of day.
    const t = explore({ metric: "canceled_then_ran", by: "day" });
    expect(t).toContain("Shown canceled, then ran, by time of day");
  });

  it("ranks routes worst first", () => {
    const t = explore({ metric: "unobserved_rate", scope: "ALL", by: "ranking", period: "7d" }, { frequent });
    expect(t).toContain("Trips unobserved, rank routes");
    expect(t.indexOf(" 2 ")).toBeGreaterThan(-1);
  });

  it("compares routes, each keeping its color slot", () => {
    const html = renderToStaticMarkup(
      <ExploreView
        index={index}
        overview={overview}
        query={{ scope: "routes", r2: "3", by: "time_of_day", period: "30d" }}
        setQuery={noop}
        routeFiles={{ "3": route("3") }}
      />,
    );
    expect(html).toContain("var(--series-2)"); // slot 2's color even with slot 1 empty
    expect(text(html)).toContain("Route 3, 30 days 16.7% 1 of 6 trips");
  });

  it("asks for a route before comparing routes", () => {
    expect(explore({ scope: "routes" })).toContain("Pick up to three routes to compare.");
  });
});

describe("routes", () => {
  it("lists tracked routes in natural order and the routes the feed doesn't carry", () => {
    const html = renderToStaticMarkup(<RoutesView index={index} overview={overview} />);
    expect(html.indexOf('href="#/routes/1?period=7d"')).toBeLessThan(html.indexOf('href="#/routes/3?period=7d"'));
    expect(text(html)).toContain("Not in the real-time feed (1)");
    expect(text(html)).toContain("TROLLEY (City trolley)");
  });

  it("sorts by a column and filters by search", () => {
    const sorted = renderToStaticMarkup(<RoutesView index={index} overview={overview} query={{ sort: "unobserved", dir: "desc" }} />);
    expect(sorted).toContain('aria-sort="descending"');
    const found = text(renderToStaticMarkup(<RoutesView index={index} overview={overview} query={{ q: "thr" }} />));
    expect(found).toContain("1 route ");
    expect(found).toContain("3 Three");
  });

  it("shows bunching and gaps for frequent routes", () => {
    const t = text(renderToStaticMarkup(<RoutesView index={index} overview={overview} frequent={frequent} query={{ frequent: "1" }} />));
    expect(t).toContain("Bunched (7 days)");
    expect(t).toMatch(/3 Three .* 25\.0% 25\.0%/);
  });
});

describe("route page", () => {
  it("route 3's summary shows its rate and links each figure to its tab", () => {
    const t = text(renderToStaticMarkup(<RouteView index={index} route={route("3")} />));
    expect(t).toContain("Route 3 · Three");
    expect(t).toContain("Trips unobserved 16.7% 1 of 6 trips");
    expect(t).toContain("Summary Trips On time Headways Trip list");
  });

  it("breaks trips down by time of day, counting the after-midnight trip at night", () => {
    const t = text(renderToStaticMarkup(<RouteView index={index} route={route("1")} query={{ tab: "trips", by: "time_of_day", view: "table" }} />));
    expect(t).toContain("Trips unobserved, by time of day");
    expect(t).toContain("10 PM and later");
  });

  it("lists the trips behind the numbers", () => {
    const t = text(renderToStaticMarkup(<RouteView index={index} route={route("3")} query={{ tab: "list" }} />));
    expect(t).toContain("9:30 AM Direction 1 Unobserved"); // route 3 has no direction names: numbered from 1
    expect(t).toContain("were seen running normally and aren't listed");
    expect(t).toContain("All listed (");
    expect(t).toContain("T13");
    const none = text(renderToStaticMarkup(<RouteView index={index} route={route("1")} query={{ tab: "list", kind: "unobserved" }} />));
    expect(none).toContain("No trips of this kind in the period.");
  });

  it("shows a trip shown canceled that ran, with when the cancellation appeared", () => {
    const r = route("3");
    const entry = { ...r.trip_list[0]!, trip_id: "T99", kind: "canceled_then_ran" as const, notice_s: 8 * 3600 + 600 };
    const t = text(renderToStaticMarkup(<RouteView index={index} route={{ ...r, trip_list: [entry] }} query={{ tab: "list" }} />));
    expect(t).toContain("Shown canceled, ran");
    expect(t).toContain("8 h 10 min before");
  });

  it("headways show bunching per day and direction, and say what a headway is", () => {
    const t = text(renderToStaticMarkup(<RouteView index={index} route={route("3")} query={{ tab: "headways", view: "table" }} />));
    expect(t).toContain("Bunched");
    expect(t).toContain("Low coverage");
    expect(t).toContain("What's a headway? A headway is the time between one bus or train and the next");
    expect(t).toContain("on a route scheduled every 12 minutes, under 3 minutes apart");
    expect(t).toContain("aren't drawn on the chart or counted in rankings");
  });

  it("names directions the way riders do when the schedule allows", () => {
    const named = { ...index, routes: index.routes.map((r) => (r.key === "3" ? { ...r, directions: { "0": "To Downtown Miami" } } : r)) };
    const t = text(renderToStaticMarkup(<RouteView index={named} route={route("3")} query={{ tab: "list" }} />));
    expect(t).toContain("9:30 AM To Downtown Miami Unobserved");
  });

  it("a route with a note shows it on its page, and others don't", () => {
    const r = route("3");
    const t = text(renderToStaticMarkup(<RouteView index={index} route={{ ...r, key: "CGABLE" }} />));
    expect(t).toContain("City of Coral Gables");
    expect(t).toContain("comes only from arrivals at the last stop");
    expect(text(renderToStaticMarkup(<RouteView index={index} route={r} />))).not.toContain("City of Coral Gables");
  });

  it("an untracked route says it can't be measured", () => {
    const t = text(renderToStaticMarkup(<RouteView index={index} route={route("TROLLEY")} />));
    expect(t).toContain("doesn't carry this route");
  });
});

describe("data quality", () => {
  it("shows collector coverage per day", () => {
    const t = text(renderToStaticMarkup(<QualityView index={index} health={health} query={{ view: "table" }} />));
    expect(t).toContain("(632 of 632)");
  });

  it("shows the accuracy checks with their caveat", () => {
    const t = text(renderToStaticMarkup(<QualityView index={index} health={health} query={{ tab: "accuracy" }} />));
    expect(t).toContain("Two checks on Tue, Nov 17, 2026");
    expect(t).toContain("aren't independent field observations");
  });

  it("lists the pipeline's alerts about routes", () => {
    const day = {
      ...health.daily.at(-1)!,
      alerts: [
        { alert: "not_tracked_route_reporting", route: "MB-COL", observed_share: 0.52 },
        { alert: "route_auto_tracked", route: "MGDRED" },
        { alert: "route_list_removed", route: "77" },
      ],
    };
    const t = text(
      renderToStaticMarkup(<QualityView index={index} health={{ daily: [...health.daily.slice(0, -1), day] }} query={{ tab: "checks" }} />),
    );
    expect(t).toContain("Route MB-COL (not counted) started reporting: 52.0% of trips observed");
    expect(t).toContain("Route MGDRED now counted: reporting reliably");
    expect(t).toContain("Route 77 removed from the feed's route list");
  });
});

describe("other pages", () => {
  it("methodology quotes the configured thresholds", () => {
    const t = text(renderToStaticMarkup(<MethodologyView index={index} />));
    expect(t).toContain("from 1 min early to 5 min late");
    expect(t).toContain("at least 3 positions");
    expect(t).toContain("at least 80% of its trips are observed on 3 days in a row");
  });

  it("about states the independence disclaimer", () => {
    expect(text(renderToStaticMarkup(<AboutView />))).toContain("not affiliated with Miami-Dade County");
  });
});

describe("line chart", () => {
  it("breaks the line at days without a value and labels the end", () => {
    const html = renderToStaticMarkup(
      <LineChart
        dates={["2026-11-17", "2026-11-18", "2026-11-19"]}
        series={[{ id: "a", label: "A", color: "--series-1", values: [0.1, null, 0.2] }]}
        format={(v) => `${Math.round(v * 100)}%`}
        label="test"
      />,
    );
    const d = /<path d="([^"]+)"/.exec(html)?.[1] ?? "";
    expect(d.match(/M/g)).toHaveLength(2); // two separate segments
    expect(text(html)).toContain("20%");
    expect(html).not.toContain('class="legend"'); // one series: the title names it
  });
});
