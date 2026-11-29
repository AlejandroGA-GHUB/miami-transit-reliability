import type { ReactNode } from "react";
import { LoadError, Loading } from "./components/ui";
import { useJson, type Loaded } from "./data";
import { REPO_URL, SITE_NAME } from "./format";
import { AboutView } from "./pages/About";
import { DownloadsView } from "./pages/Downloads";
import { ExploreView } from "./pages/Explore";
import { MethodologyView } from "./pages/Methodology";
import { OverviewView } from "./pages/Overview";
import { QualityView } from "./pages/Quality";
import { RouteView } from "./pages/Route";
import { RoutesView } from "./pages/Routes";
import { hasTripDetail, isDay, routeWithDay, withDay } from "./period";
import { useRoute, useSetQuery, type Query, type Route } from "./router";
import type { DayFile, DayKey, DayRoutes, Downloads, FeedHealth, Frequent, Overview, RouteDetail, SiteIndex } from "./types";

const NAV: { href: string; label: string; pages: Route["page"][] }[] = [
  { href: "#/", label: "Overview", pages: ["overview"] },
  { href: "#/explore", label: "Explore", pages: ["explore"] },
  { href: "#/routes", label: "Routes", pages: ["routes", "route"] },
  { href: "#/quality", label: "Data quality", pages: ["quality"] },
  { href: "#/downloads", label: "Downloads", pages: ["downloads"] },
  { href: "#/methodology", label: "Methodology", pages: ["methodology"] },
  { href: "#/about", label: "About", pages: ["about"] },
];

/** Renders `ready` once every file has loaded; otherwise a loading line or the first error. */
function whenLoaded<T extends unknown[]>(states: { [K in keyof T]: Loaded<T[K]> }, ready: (...data: T) => ReactNode) {
  const failed = states.find((s) => s.status === "error");
  if (failed && failed.status === "error") return <LoadError error={failed.error} />;
  if (states.some((s) => s.status !== "ok")) return <Loading />;
  return ready(...(states.map((s) => (s as { data: unknown }).data) as T));
}

/** The single date in the link, when it's a published one. */
function pickedDay(q: Query, index: SiteIndex): DayKey | null {
  return isDay(q.period) && index.dates.includes(q.period) ? q.period : null;
}

function RoutePage(props: { index: SiteIndex; routeKey: string; query: Query; setQuery: (q: Query) => void }) {
  const ref = props.index.routes.find((r) => r.key === props.routeKey);
  const route = useJson<RouteDetail>(ref ? ref.file : null);
  const day = pickedDay(props.query, props.index);
  const detail = useJson<DayRoutes>(day && hasTripDetail(day, props.index) ? `days/${day}-routes.json` : null);
  if (!ref) return <NotFound what={`Route ${props.routeKey}`} />;
  const view = (r: RouteDetail) => <RouteView index={props.index} route={r} query={props.query} setQuery={props.setQuery} />;
  if (day && hasTripDetail(day, props.index)) {
    return whenLoaded<[RouteDetail, DayRoutes]>([route, detail], (r, d) => view(routeWithDay(r, day, d)));
  }
  return whenLoaded<[RouteDetail]>([route], (r) => view(day ? routeWithDay(r, day) : r));
}

function NotFound(props: { what: string }) {
  return (
    <>
      <h1>Not found</h1>
      <p>
        {props.what} isn't in the published data. <a href="#/">Go to the overview</a>.
      </p>
    </>
  );
}

function Page(props: { route: Route; index: SiteIndex }) {
  const { route, index } = props;
  const setQuery = useSetQuery(route);
  const q = route.query;
  const needsOverview = route.page === "overview" || route.page === "routes" || route.page === "explore";
  const overview = useJson<Overview>(needsOverview ? "overview.json" : null);
  const day = needsOverview ? pickedDay(q, index) : null;
  const dayFile = useJson<DayFile>(day ? `days/${day}.json` : null);
  /** Pages on the overview get it with the picked day added. */
  const withOverview = (ready: (o: Overview) => ReactNode) =>
    day
      ? whenLoaded<[Overview, DayFile]>([overview, dayFile], (o, d) => ready(withDay(o, d)))
      : whenLoaded<[Overview]>([overview], ready);
  const frequent = useJson<Frequent>(route.page === "routes" && q.frequent === "1" ? "frequent.json" : null);
  const health = useJson<FeedHealth>(route.page === "quality" ? "feed-health.json" : null);
  const downloads = useJson<Downloads>(route.page === "downloads" ? "downloads.json" : null);
  switch (route.page) {
    case "overview":
      return withOverview((o) => <OverviewView index={index} overview={o} query={q} setQuery={setQuery} />);
    case "explore":
      return withOverview((o) => <ExploreView index={index} overview={o} query={q} setQuery={setQuery} />);
    case "routes":
      if (q.frequent === "1") {
        return withOverview((o) =>
          whenLoaded<[Frequent]>([frequent], (f) => <RoutesView index={index} overview={o} frequent={f} query={q} setQuery={setQuery} />),
        );
      }
      return withOverview((o) => <RoutesView index={index} overview={o} query={q} setQuery={setQuery} />);
    case "route":
      return <RoutePage key={route.key} index={index} routeKey={route.key} query={q} setQuery={setQuery} />;
    case "quality":
      return whenLoaded<[FeedHealth]>([health], (h) => <QualityView index={index} health={h} query={q} setQuery={setQuery} />);
    case "downloads":
      return whenLoaded<[Downloads]>([downloads], (d) => <DownloadsView index={index} downloads={d} query={q} setQuery={setQuery} />);
    case "methodology":
      return <MethodologyView index={index} />;
    case "about":
      return <AboutView />;
    case "not-found":
      return <NotFound what={`The page "${route.path}"`} />;
  }
}

export function App() {
  const route = useRoute();
  const index = useJson<SiteIndex>("index.json");
  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="site">
        <div className="wrap">
          <a className="brand" href="#/">
            {SITE_NAME}
          </a>
          <nav className="main" aria-label="Main">
            <ul>
              {NAV.map((n) => (
                <li key={n.href}>
                  <a href={n.href} aria-current={n.pages.includes(route.page) ? "page" : undefined}>
                    {n.label}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
          <a className="github-link" href={REPO_URL} target="_blank" rel="noreferrer">
            <svg width="18" height="18" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
              <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
            </svg>
            GitHub
          </a>
        </div>
      </header>
      <main id="main" className="wrap" tabIndex={-1}>
        {whenLoaded<[SiteIndex]>([index], (i) => <Page route={route} index={i} />)}
      </main>
      <footer className="site">
        <div className="wrap">
          Independent project, not affiliated with Miami-Dade County, DTPW or Swiftly. Estimates from the public
          real-time feed, according to that feed.{" "}
          {index.status === "ok" && `Data through ${index.data.latest_date}.`}
        </div>
      </footer>
    </>
  );
}
