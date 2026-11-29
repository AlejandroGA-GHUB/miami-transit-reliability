// Smoke test on the real site data, when it's present (public/data is built by `transit-pipeline site-data`
// before each deploy; it isn't in git). Every page, tab and Explore combination must render without throwing
// and without NaN / undefined / Infinity in the output. Skipped when there's no data (normal local runs and CI).
import { existsSync, readFileSync, statSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { BYS, PERIODS, SCOPES } from "./explore";
import { METRIC_IDS } from "./metrics";
import { DownloadsView } from "./pages/Downloads";
import { ExploreView } from "./pages/Explore";
import { MethodologyView } from "./pages/Methodology";
import { OverviewView } from "./pages/Overview";
import { QualityView } from "./pages/Quality";
import { RouteView } from "./pages/Route";
import { RoutesView } from "./pages/Routes";
import { routeWithDay, withDay } from "./period";
import type { DayFile, DayRoutes, Downloads, FeedHealth, Frequent, Overview, RouteDetail, SiteIndex } from "./types";

const base = new URL("../public/data/miami/", import.meta.url);
const present = existsSync(new URL("index.json", base));
const read = <T,>(file: string): T => JSON.parse(readFileSync(new URL(file, base), "utf8")) as T;
const BAD = /\bNaN\b|\bundefined\b|\bInfinity\b|\[object Object\]/;
const WINDOWS = ["1d", "7d", "30d"];
const noop = () => undefined;

describe.skipIf(!present)("real site data", () => {
  it("renders every page cleanly", () => {
    const index = read<SiteIndex>("index.json");
    const overview = read<Overview>("overview.json");
    const frequent = read<Frequent>("frequent.json");
    const health = read<FeedHealth>("feed-health.json");
    const pages = [
      ...WINDOWS.flatMap((period) =>
        ["ALL", "ALL_BUS", "ALL_RAIL", "ALL_MOVER"].map((mode) => <OverviewView index={index} overview={overview} query={{ period, mode }} />),
      ),
      ...WINDOWS.map((period) => <RoutesView index={index} overview={overview} frequent={frequent} query={{ period, frequent: "1" }} />),
      ...["collection", "checks", "accuracy"].map((tab) => <QualityView index={index} health={health} query={{ tab }} />),
      <MethodologyView index={index} />,
    ];
    for (const page of pages) expect(renderToStaticMarkup(page)).not.toMatch(BAD);
  });

  it("every listed download exists with its stated size, under Pages' 25 MiB limit per file", () => {
    const index = read<SiteIndex>("index.json");
    const d = read<Downloads>("downloads.json");
    expect(d.days.map((x) => x.date)).toEqual(index.dates);
    const files = [...Object.values(d.tables).flatMap((t) => [t.excel, t.csv]), ...d.days.flatMap((x) => [x.trips, x.stop_times])].filter((f) => f !== null);
    for (const f of files) {
      const { size } = statSync(new URL(f.file, base));
      expect(size, f.file).toBe(f.bytes);
      expect(size, f.file).toBeLessThan(25 * 1024 * 1024);
    }
    expect(renderToStaticMarkup(<DownloadsView index={index} downloads={d} />)).not.toMatch(BAD);
  });

  it("renders every published day cleanly", { timeout: 120_000 }, () => {
    const index = read<SiteIndex>("index.json");
    const overview = read<Overview>("overview.json");
    const frequent = read<Frequent>("frequent.json");
    const keys = index.routes.filter((r) => r.tracked).map((r) => r.key).slice(0, 2);
    for (const date of index.dates) {
      const day = read<DayFile>(`days/${date}.json`);
      const period = day.service_date;
      const o = withDay(overview, day);
      const detail = index.dates.slice(-index.trip_detail_days).includes(date) ? read<DayRoutes>(`days/${date}-routes.json`) : null;
      const files = Object.fromEntries(
        keys.map((k) => [k, routeWithDay(read<RouteDetail>(index.routes.find((r) => r.key === k)!.file), period, detail)]),
      );
      const pages = [
        ...["ALL", "ALL_BUS", "ALL_RAIL", "ALL_MOVER"].map((mode) => <OverviewView index={index} overview={o} query={{ period, mode }} />),
        <RoutesView index={index} overview={o} frequent={frequent} query={{ period, frequent: "1" }} />,
        <RoutesView index={index} overview={o} query={{ period }} />,
        ...Object.values(files).flatMap((r) =>
          ["summary", "trips", "ontime", "headways", "list"].map((tab) => <RouteView index={index} route={r} query={{ tab, period }} />),
        ),
        ...METRIC_IDS.flatMap((metric) =>
          SCOPES.flatMap((scope) =>
            BYS.map((by) => (
              <ExploreView
                index={index}
                overview={o}
                frequent={frequent}
                routeFiles={files}
                query={{ metric, scope, by, period, r1: keys[0] ?? "", r2: keys[1] ?? "" }}
                setQuery={noop}
              />
            )),
          ),
        ),
      ];
      for (const page of pages) expect(renderToStaticMarkup(page), date).not.toMatch(BAD);
    }
  });

  it("renders every Explore combination cleanly", () => {
    const index = read<SiteIndex>("index.json");
    const overview = read<Overview>("overview.json");
    const frequent = read<Frequent>("frequent.json");
    const keys = index.routes.filter((r) => r.tracked).map((r) => r.key).slice(0, 3);
    const routeFiles = Object.fromEntries(keys.map((k) => [k, read<RouteDetail>(index.routes.find((r) => r.key === k)!.file)]));
    for (const metric of METRIC_IDS)
      for (const scope of SCOPES)
        for (const by of BYS)
          for (const period of PERIODS)
            for (const view of ["chart", "table"]) {
              const query = { metric, scope, by, period, view, r1: keys[0] ?? "", r2: keys[1] ?? "", r3: keys[2] ?? "" };
              const html = renderToStaticMarkup(
                <ExploreView index={index} overview={overview} frequent={frequent} routeFiles={routeFiles} query={query} setQuery={noop} />,
              );
              expect(html, JSON.stringify(query)).not.toMatch(BAD);
            }
  }, 120_000); // ~2,300 renders: a few seconds locally, longer on CI runners

  it("renders every route file and tab cleanly", { timeout: 120_000 }, () => {
    const index = read<SiteIndex>("index.json");
    expect(index.routes.length).toBeGreaterThan(0);
    for (const ref of index.routes) {
      const route = read<RouteDetail>(ref.file);
      for (const tab of ["summary", "trips", "ontime", "headways", "list"])
        for (const view of ["chart", "table"]) {
          const html = renderToStaticMarkup(<RouteView index={index} route={route} query={{ tab, view }} />);
          expect(html, `${ref.key} ${tab} ${view}`).not.toMatch(BAD);
        }
    }
  });
});
