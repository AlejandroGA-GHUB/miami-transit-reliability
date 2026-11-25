// Renders every page from the golden fixture (built by the pipeline from two hand-built days with known
// answers; see pipeline/tests/test_site_fixture.py) and checks the figures the pipeline tests prove.
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { LineChart } from "./components/LineChart";
import { AboutView } from "./pages/About";
import { FrequentView } from "./pages/Frequent";
import { HealthView } from "./pages/Health";
import { MethodologyView } from "./pages/Methodology";
import { OverviewView } from "./pages/Overview";
import { RouteView } from "./pages/Route";
import { RoutesView } from "./pages/Routes";
import type { FeedHealth, Frequent, Overview, RouteDetail, SiteIndex } from "./types";

const fixture = <T,>(file: string): T =>
  JSON.parse(readFileSync(new URL(`./fixtures/golden/miami/${file}`, import.meta.url), "utf8")) as T;
const index = fixture<SiteIndex>("index.json");
const overview = fixture<Overview>("overview.json");
const route = (key: string) => fixture<RouteDetail>(`routes/${key}.json`);
const text = (html: string) =>
  html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ");

describe("overview", () => {
  it("shows the 7-day bus figures and flags the missing days", () => {
    const t = text(renderToStaticMarkup(<OverviewView index={index} overview={overview} />));
    expect(t).toContain("Bus trips unobserved 20.0% 2 of 10 trips unobserved");
    expect(t).toContain("Buses on time at timepoints 69.2% 13 timepoint departures judged");
    expect(t).toContain("Partial data");
    expect(t).toContain("2 of 7 days have data");
  });

  it("shows nothing judged on a day without data instead of a rate", () => {
    const t = text(renderToStaticMarkup(<OverviewView index={index} overview={overview} initialWindow="1d" />));
    expect(t).toContain("Bus trips unobserved – No trips could be judged");
  });

  it("explains routes under review and the rate without them", () => {
    expect(text(renderToStaticMarkup(<OverviewView index={index} overview={overview} />))).not.toContain("under review");
    const review = { service_date: overview.latest_date, routes: ["MB-COL"], trips: 59, unobserved_rate_without: 0.0955 };
    const t = text(renderToStaticMarkup(<OverviewView index={index} overview={{ ...overview, under_review: review }} />));
    expect(t).toContain("route MB-COL had no trips observed at all and is under review");
    expect(t).toContain("its 59 trips count as unobserved. Without them, that day's unobserved rate was 9.6%.");
  });
});

describe("routes", () => {
  it("lists tracked routes in natural order and the routes the feed doesn't carry", () => {
    const html = renderToStaticMarkup(<RoutesView index={index} overview={overview} />);
    expect(html.indexOf('href="#/routes/1"')).toBeLessThan(html.indexOf('href="#/routes/3"'));
    expect(text(html)).toContain("Not in the real-time feed");
    expect(text(html)).toContain("TROLLEY (City trolley)");
  });

  it("route 3 shows its rate, ghost trip, and headways", () => {
    const t = text(renderToStaticMarkup(<RouteView index={index} route={route("3")} />));
    expect(t).toContain("Route 3 · Three");
    expect(t).toContain("Trips unobserved 16.7% 1 of 6 trips unobserved");
    expect(t).toContain("9:30 AM Direction 0 T13");
    expect(t).toContain("Bunched");
  });

  it("route 1 counts its after-midnight trip at night and has no ghost trips", () => {
    const t = text(renderToStaticMarkup(<RouteView index={index} route={route("1")} />));
    expect(t).toContain("10 PM and later");
    expect(t).toContain("No unobserved trips in this period.");
  });

  it("an untracked route says it can't be measured", () => {
    const t = text(renderToStaticMarkup(<RouteView index={index} route={route("TROLLEY")} />));
    expect(t).toContain("doesn't carry this route");
  });
});

describe("other pages", () => {
  it("frequent routes show 7-day bunching and gaps", () => {
    const t = text(renderToStaticMarkup(<FrequentView index={index} frequent={fixture<Frequent>("frequent.json")} />));
    expect(t).toMatch(/3 Three Bus Direction 0 4 25\.0% 25\.0%/);
  });

  it("feed health shows collector coverage and the accuracy checks with their caveat", () => {
    const t = text(renderToStaticMarkup(<HealthView index={index} health={fixture<FeedHealth>("feed-health.json")} />));
    expect(t).toContain("(632 of 632)");
    expect(t).toContain("Two checks, on Tue, Nov 17, 2026");
    expect(t).toContain("not independent field observations");
  });

  it("feed health lists the pipeline's alerts about routes", () => {
    const health = fixture<FeedHealth>("feed-health.json");
    const day = {
      ...health.daily.at(-1)!,
      alerts: [
        { alert: "not_tracked_route_reporting", route: "MB-COL", observed_share: 0.52 },
        { alert: "route_auto_tracked", route: "MGDRED" },
        { alert: "route_list_removed", route: "77" },
      ],
    };
    const t = text(renderToStaticMarkup(<HealthView index={index} health={{ daily: [...health.daily.slice(0, -1), day] }} />));
    expect(t).toContain("Route MB-COL (not counted) started reporting: 52.0% of trips observed");
    expect(t).toContain("Route MGDRED now counted: reporting reliably");
    expect(t).toContain("Route 77 removed from the feed's route list");
  });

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
