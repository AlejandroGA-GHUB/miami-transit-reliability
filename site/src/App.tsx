import type { ReactNode } from "react";
import { LoadError, Loading } from "./components/ui";
import { useJson, type Loaded } from "./data";
import { SITE_NAME } from "./format";
import { AboutView } from "./pages/About";
import { FrequentView } from "./pages/Frequent";
import { HealthView } from "./pages/Health";
import { MethodologyView } from "./pages/Methodology";
import { OverviewView } from "./pages/Overview";
import { RouteView } from "./pages/Route";
import { RoutesView } from "./pages/Routes";
import { useRoute, type Route } from "./router";
import type { FeedHealth, Frequent, Overview, RouteDetail, SiteIndex } from "./types";

const NAV: { href: string; label: string; pages: Route["page"][] }[] = [
  { href: "#/", label: "Overview", pages: ["overview"] },
  { href: "#/routes", label: "Routes", pages: ["routes", "route"] },
  { href: "#/frequent", label: "Frequent routes", pages: ["frequent"] },
  { href: "#/health", label: "Feed health", pages: ["health"] },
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

function RoutePage(props: { index: SiteIndex; routeKey: string }) {
  const ref = props.index.routes.find((r) => r.key === props.routeKey);
  const route = useJson<RouteDetail>(ref ? ref.file : null);
  if (!ref) return <NotFound what={`Route ${props.routeKey}`} />;
  return whenLoaded<[RouteDetail]>([route], (r) => <RouteView index={props.index} route={r} />);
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
  const overview = useJson<Overview>(route.page === "overview" || route.page === "routes" ? "overview.json" : null);
  const frequent = useJson<Frequent>(route.page === "frequent" ? "frequent.json" : null);
  const health = useJson<FeedHealth>(route.page === "health" ? "feed-health.json" : null);
  switch (route.page) {
    case "overview":
      return whenLoaded<[Overview]>([overview], (o) => <OverviewView index={index} overview={o} />);
    case "routes":
      return whenLoaded<[Overview]>([overview], (o) => <RoutesView index={index} overview={o} />);
    case "route":
      return <RoutePage key={route.key} index={index} routeKey={route.key} />;
    case "frequent":
      return whenLoaded<[Frequent]>([frequent], (f) => <FrequentView index={index} frequent={f} />);
    case "health":
      return whenLoaded<[FeedHealth]>([health], (h) => <HealthView index={index} health={h} />);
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
