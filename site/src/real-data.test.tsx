// Smoke test on the real site data, when it's present (public/data is built by `transit-pipeline site-data`
// before each deploy; it isn't in git). Every page and every route file must render without throwing and
// without NaN / undefined / Infinity in the output. Skipped when there's no data (normal local runs and CI).
import { existsSync, readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { FrequentView } from "./pages/Frequent";
import { HealthView } from "./pages/Health";
import { MethodologyView } from "./pages/Methodology";
import { OverviewView } from "./pages/Overview";
import { RouteView } from "./pages/Route";
import { RoutesView } from "./pages/Routes";
import type { FeedHealth, Frequent, Overview, RouteDetail, SiteIndex, WindowKey } from "./types";

const base = new URL("../public/data/miami/", import.meta.url);
const present = existsSync(new URL("index.json", base));
const read = <T,>(file: string): T => JSON.parse(readFileSync(new URL(file, base), "utf8")) as T;
const BAD = /\bNaN\b|\bundefined\b|\bInfinity\b|\[object Object\]/;
const WINDOWS: WindowKey[] = ["1d", "7d", "30d"];

describe.skipIf(!present)("real site data", () => {
  it("renders every page cleanly", () => {
    const index = read<SiteIndex>("index.json");
    const overview = read<Overview>("overview.json");
    const pages = [
      ...WINDOWS.map((w) => <OverviewView index={index} overview={overview} initialWindow={w} />),
      ...WINDOWS.map((w) => <RoutesView index={index} overview={overview} initialWindow={w} />),
      <FrequentView index={index} frequent={read<Frequent>("frequent.json")} />,
      <HealthView index={index} health={read<FeedHealth>("feed-health.json")} />,
      <MethodologyView index={index} />,
    ];
    for (const page of pages) expect(renderToStaticMarkup(page)).not.toMatch(BAD);
  });

  it("renders every route file cleanly", () => {
    const index = read<SiteIndex>("index.json");
    expect(index.routes.length).toBeGreaterThan(0);
    for (const ref of index.routes) {
      const route = read<RouteDetail>(ref.file);
      for (const w of WINDOWS) {
        const html = renderToStaticMarkup(<RouteView index={index} route={route} initialWindow={w} />);
        expect(html, `${ref.key} ${w}`).not.toMatch(BAD);
      }
    }
  });
});
