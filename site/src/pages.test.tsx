// Renders every page from the golden fixture (built by the pipeline from two hand-built days with known
// answers; see pipeline/tests/test_site_fixture.py) and checks the figures the pipeline tests prove.
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Calendar, monthWeeks } from "./components/DayPicker";
import { LineChart } from "./components/LineChart";
import { Select } from "./components/Select";
import { excludedRoutes } from "./excluded";
import { choose, normalize, type ExploreState } from "./explore";
import { AboutView } from "./pages/About";
import { DownloadsView } from "./pages/Downloads";
import { ExploreView } from "./pages/Explore";
import { MethodologyView } from "./pages/Methodology";
import { OverviewView } from "./pages/Overview";
import { QualityView } from "./pages/Quality";
import { RouteView } from "./pages/Route";
import { ExcludedList, RoutesView } from "./pages/Routes";
import { routeWithDay, withDay } from "./period";
import type { DayFile, DayRoutes, Downloads, FeedHealth, Frequent, Overview, RouteDetail, SiteIndex } from "./types";

const fixture = <T,>(file: string): T =>
  JSON.parse(readFileSync(new URL(`./fixtures/golden/miami/${file}`, import.meta.url), "utf8")) as T;
const index = fixture<SiteIndex>("index.json");
const overview = fixture<Overview>("overview.json");
const frequent = fixture<Frequent>("frequent.json");
const health = fixture<FeedHealth>("feed-health.json");
const BASE: ExploreState = { metric: "unobserved_rate", scope: "ALL_BUS", routes: [], period: "30d", by: "day" };
const day17 = fixture<DayFile>("days/2026-11-17.json");
const day17Routes = fixture<DayRoutes>("days/2026-11-17-routes.json");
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
    expect(rail).toContain("doesn't tie each train to one trip in the timetable"); // the ⓘ says why, in plain words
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
    expect(t).toContain("Trips unobserved (%)");
    expect(t).toContain("Highest first");
  });

  it("explains why on-time checks aren't one per observed trip", () => {
    const t = explore({ metric: "on_time_rate", scope: "ALL_BUS", by: "day", period: "7d" }, { frequent });
    expect(t).toContain("Why isn't every trip checked?");
    expect(t).toContain("What's a stop check?");
  });

  it("ranks headways without low-coverage days, and says so", () => {
    const t = explore({ metric: "gap_rate", scope: "ALL_BUS", by: "ranking", period: "7d" }, { frequent });
    expect(t).toContain("Days when too few of a route's vehicles were in the feed are left out");
  });

  it("explains bunching in plain words, in plain sight", () => {
    const t = explore({ metric: "bunching_rate", scope: "routes", r1: "3" });
    expect(t).toContain("Buses or trains that came almost together");
    expect(t).toContain("What's a headway?");
  });

  it("greys out what doesn't apply, with the reason", () => {
    const html = renderToStaticMarkup(
      <Select
        label="Figure"
        value="a"
        defaultOpen
        onChange={noop}
        options={[
          { group: "Service", options: [{ value: "a", label: "Trips observed" }] },
          { group: "Punctuality", options: [{ value: "b", label: "On time", disabled: "buses only" }] },
        ]}
      />,
    );
    expect(html).toMatch(/role="option" aria-selected="true"[^>]*><span>Trips observed/);
    expect(html).toMatch(/aria-disabled="true"[^>]*><span>On time<\/span><small>buses only/);
    expect(text(html)).toContain("Punctuality");
  });

  it("shows one picked day", () => {
    const t = explore({ metric: "unobserved_rate", scope: "ALL_BUS", by: "time_of_day", period: "2026-11-17" }, { overview: withDay(overview, day17) });
    expect(t).toContain("Metrobus, Tue, Nov 17 20.0% 2 of 10 trips");
    expect(t).not.toContain("No figures for this selection");
  });

  it("ignores a day that isn't published", () => {
    expect(explore({ period: "2026-01-01" })).toContain("Metrobus, 30 days");
  });

  it("moves between one day and a trend, which needs several", () => {
    const s: ExploreState = normalize({ ...BASE }, index);
    const day = choose(s, { period: "2026-11-17" });
    expect(day).toMatchObject({ period: "2026-11-17", by: "time_of_day" });
    expect(choose(day, { by: "day" })).toMatchObject({ period: "30d", by: "day" });
  });

  it("shows a by-day-only figure's value on a single day", () => {
    const t = explore(
      { metric: "excess_wait_s", scope: "routes", r1: "3", by: "day", period: "2026-11-17" },
      { overview: withDay(overview, day17), routeFiles: { "3": route("3") } },
    );
    expect(t).toContain("2 min 27 s");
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
    expect(text(html)).toContain("Routes we can't measure (1)");
    expect(text(html)).toContain("TROLLEY City trolley");
  });

  it("says so when the route someone looks for isn't measured", () => {
    const t = text(renderToStaticMarkup(<RoutesView index={index} overview={overview} query={{ q: "troll" }} />));
    expect(t).toContain("Not measured: TROLLEY (Other, City trolley)");
    expect(t).toContain("The live feed doesn't carry this route's own vehicles");
  });

  it("groups excluded routes by city, with readable names", () => {
    const ref = (key: string, long_name: string | null) => ({ ...index.routes[0]!, key, long_name: long_name ?? "", tracked: false });
    const list = excludedRoutes([
      ref("MIAALP", "City of Miami (Allapattah)"),
      ref("MIASPG", "Miami Springs"),
      ref("MB-COL", "Miami Bch Trolley - Collins Exp"),
      ref("MIA", "Miami International Airport"),
      ref("CGABDT", null),
      ref("500", "CUTLER BAY LOCAL"),
    ]);
    expect(list.map((r) => `${r.key}: ${r.city}`)).toEqual([
      "MIAALP: City of Miami",
      "CGABDT: Coral Gables",
      "MB-COL: Miami Beach",
      "MIA: Miami International Airport",
      "MIASPG: Miami Springs",
      "500: Miami-Dade County",
    ]);
    expect(list.map((r) => r.name)).toEqual(["Allapattah", "", "Trolley - Collins Express", "MIA Mover (airport train)", "Miami Springs", "CUTLER BAY LOCAL"]);
    const t = text(renderToStaticMarkup(<ExcludedList routes={list} search="zzz" />));
    expect(t).toContain('No route here matches "zzz"');
  });

  it("shows one picked day", () => {
    const t = text(renderToStaticMarkup(<RoutesView index={index} overview={withDay(overview, day17)} query={{ period: "2026-11-17" }} />));
    expect(t).toContain("1 of 1 day with data");
    expect(t).toMatch(/3 Three Bus 6 16\.7%/);
  });

  it("counts a route as frequent only in a period when it was", () => {
    // Nov 18 is scheduled frequent too, but low coverage: listed, without figures.
    const on = (period: string, f: Frequent) =>
      text(renderToStaticMarkup(<RoutesView index={index} overview={withDay(overview, day17)} frequent={f} query={{ frequent: "1", period }} />));
    expect(on("2026-11-17", frequent)).toMatch(/3 Three .* 25\.0% 25\.0%/);
    const only18 = {
      ...frequent,
      route_directions: frequent.route_directions.map((r) => ({ ...r, daily: r.daily.filter((d) => d.service_date !== "2026-11-17") })),
    };
    expect(on("2026-11-17", only18)).toContain("No route matches.");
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
    expect(t).toContain("come often enough to just show up");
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

  it("shows one picked day, with its breakdowns", () => {
    const r = routeWithDay(route("3"), "2026-11-17", day17Routes);
    const summary = text(renderToStaticMarkup(<RouteView index={index} route={r} query={{ period: "2026-11-17" }} />));
    expect(summary).toContain("Trips unobserved 16.7% 1 of 6 trips");
    const trips = text(renderToStaticMarkup(<RouteView index={index} route={r} query={{ tab: "trips", by: "time_of_day", period: "2026-11-17" }} />));
    expect(trips).not.toContain("No figures for this selection");
    const list = text(renderToStaticMarkup(<RouteView index={index} route={r} query={{ tab: "list", period: "2026-11-18" }} />));
    expect(list).not.toContain("Tue, Nov 17 9:30 AM");
    const waits = text(renderToStaticMarkup(<RouteView index={index} route={r} query={{ tab: "headways", period: "2026-11-17", view: "table" }} />));
    expect(waits).not.toContain("Wed, Nov 18");
  });

  it("says a day had no service instead of showing empty figures", () => {
    const r = { ...route("3"), daily: route("3").daily.filter((d) => d.service_date !== "2026-11-17") };
    for (const tab of ["summary", "trips", "headways", "list"]) {
      const t = text(renderToStaticMarkup(<RouteView index={index} route={routeWithDay(r, "2026-11-17")} query={{ tab, by: "time_of_day", period: "2026-11-17" }} />));
      expect(t).toContain("no service planned for Tue, Nov 17");
      expect(t).not.toContain("No data in this period");
    }
    const latest = { ...r, daily: r.daily.filter((d) => d.service_date !== index.latest_date) };
    expect(text(renderToStaticMarkup(<RouteView index={index} route={latest} query={{ period: "1d" }} />))).toContain("no service planned for");
    // A day with service, and periods of several days, keep their figures.
    expect(text(renderToStaticMarkup(<RouteView index={index} route={r} query={{ period: "2026-11-18" }} />))).not.toContain("no service planned");
    expect(text(renderToStaticMarkup(<RouteView index={index} route={r} query={{ period: "7d" }} />))).not.toContain("no service planned");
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
    expect(t).toContain("What's a headway? The time between one bus or train and the next");
    expect(t).toContain("On a route scheduled every 12 minutes, that's under 3 minutes");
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
    expect(t).toContain("read its unobserved rate with care");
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

  it("names flagged routes the way riders know them, not by internal ID", () => {
    const flags = [
      { check: "unobserved_rate", route_id: "14457", key: "3", previous: 0.05, previous_date: "2026-11-11", today: 0.26 },
      { check: "unobserved_rate", route_id: "ALL_RAIL", key: "ALL_RAIL", previous: 0.4, previous_date: null, today: 0.1 },
    ];
    const h = { daily: [...health.daily.slice(0, -1), { ...health.daily.at(-1)!, flags }] };
    const html = renderToStaticMarkup(<QualityView index={index} health={h} query={{ tab: "checks" }} />);
    const t = text(html);
    expect(t).toContain("Route 3 : trips unobserved went up from 5.0% to 26.0% (compared with Wed, Nov 11)");
    expect(t).toContain("All Metrorail : trips unobserved went down from 40.0% to 10.0%");
    expect(html).toContain('href="#/routes/3"');
    expect(t).not.toContain("14457");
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

describe("downloads", () => {
  const file = (name: string, bytes: number) => ({ file: `downloads/${name}`, bytes });
  const d: Downloads = {
    first_date: "2026-11-17",
    latest_date: "2026-11-18",
    tables: {
      daily_figures: { excel: file("miami-daily-figures.xlsx", 90_000), csv: file("miami-daily-figures.csv", 148_866), rows: 2 },
      bunching_and_gaps: { excel: file("miami-bunching-and-gaps.xlsx", 20_000), csv: file("miami-bunching-and-gaps.csv", 24_260), rows: 2 },
    },
    days: [
      { date: "2026-11-17", trips: file("trips/miami-trips-2026-11-17.parquet", 223_178), stop_times: null },
      {
        date: "2026-11-18",
        trips: file("trips/miami-trips-2026-11-18.parquet", 214_462),
        stop_times: file("stop-times/miami-stop-times-2026-11-18.parquet", 3_652_697),
      },
    ],
  };

  it("offers the newest day first, with sizes and the license", () => {
    const html = renderToStaticMarkup(<DownloadsView index={index} downloads={d} />);
    const t = text(html);
    expect(html).toMatch(/href="[^"]*data\/miami\/downloads\/miami-daily-figures.xlsx" download/);
    expect(t).toContain("Download daily figures Excel, 90 KB");
    expect(t).toContain("For analysis CSV, 149 KB");
    expect(t).toContain("Download stop times, Wed, Nov 18 Parquet, 3.7 MB");
    expect(t).toContain("Creative Commons Attribution 4.0");
    expect(t).toContain("not against people timing buses at stops");
  });

  it("says why an older day has no stop times", () => {
    const t = text(renderToStaticMarkup(<DownloadsView index={index} downloads={d} query={{ date: "2026-11-17" }} />));
    expect(t).toContain("Download trips, Tue, Nov 17");
    expect(t).toContain("Only the last 30 days are available.");
  });
});

describe("other pages", () => {
  it("methodology quotes the configured thresholds", () => {
    const t = text(renderToStaticMarkup(<MethodologyView index={index} />));
    expect(t).toContain("From 1 min early to 5 min late");
    expect(t).toContain("at least 3 different minutes");
    expect(t).toContain("at least 80% of its trips are observed on 3 days in a row");
  });

  it("about states the independence disclaimer", () => {
    expect(text(renderToStaticMarkup(<AboutView />))).toContain("not affiliated with Miami-Dade County");
  });
});

describe("day picker", () => {
  it("lays a month out in weeks, Sunday first", () => {
    const weeks = monthWeeks("2026-11"); // Nov 1, 2026 is a Sunday
    expect(weeks[0]![0]).toBe("2026-11-01");
    expect(weeks).toHaveLength(5);
    expect(weeks[4]!.filter(Boolean)).toEqual(["2026-11-29", "2026-11-30"]);
  });

  it("only offers published dates", () => {
    const html = renderToStaticMarkup(<Calendar dates={["2026-11-17", "2026-11-18"]} value="2026-11-17" onPick={noop} />);
    expect(html.match(/data-date/g)).toHaveLength(30);
    expect(html.match(/data-date="[^"]+" disabled/g)).toHaveLength(28);
    expect(html).toContain('data-date="2026-11-17" aria-pressed="true"');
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
