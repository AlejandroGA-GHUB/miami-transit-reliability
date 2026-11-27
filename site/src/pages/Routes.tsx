// Every route in one sortable table, filtered by mode, name or frequency. Each row opens the route's page.
import { ControlBar, Info, Segmented, type Option } from "../components/controls";
import { DataTable, WarningBadge, WINDOW_KEYS, WINDOW_LABEL, type Column, type SortState } from "../components/ui";
import { compareRouteKeys, count, MODE_LABEL, pct, plural, rangeLabel } from "../format";
import { pick, routeHref, type Query } from "../router";
import type { Frequent, Mode, Overview, Summary, SiteIndex, WindowKey } from "../types";
import { NO_ON_TIME_PLAIN } from "../metrics";
import { measuresOnTime, routeMap } from "./common";

type ModeFilter = "all" | Mode;
const MODE_FILTERS: Option<ModeFilter>[] = [
  { value: "all", label: "All" },
  { value: "bus", label: "Metrobus" },
  { value: "rail", label: "Metrorail" },
  { value: "mover", label: "Metromover" },
];
const SORTS = ["route", "judged", "unobserved", "canceled", "on_time", "late", "judged_share", "bunching", "gaps"] as const;
type SortKey = (typeof SORTS)[number];

interface Row extends Summary {
  key: string;
  name: string;
  mode: Mode;
  frequent: boolean;
  bunching_rate: number | null;
  gap_rate: number | null;
}

export function RoutesView(props: {
  index: SiteIndex;
  overview: Overview;
  frequent?: Frequent | null;
  query?: Query;
  setQuery?: (q: Query) => void;
}) {
  const { index, overview } = props;
  const query = props.query ?? {};
  const setQuery = props.setQuery ?? (() => undefined);
  const win = pick<WindowKey>(query, "period", WINDOW_KEYS, "7d");
  const mode = pick<ModeFilter>(query, "mode", MODE_FILTERS.map((m) => m.value), "all");
  const onlyFrequent = query.frequent === "1";
  const search = (query.q ?? "").trim().toLowerCase();
  const sort: SortState = { key: pick<SortKey>(query, "sort", SORTS, "route"), dir: query.dir === "desc" ? "desc" : "asc" };
  const set = (patch: Query) =>
    setQuery({ period: win, mode, frequent: onlyFrequent ? "1" : "", q: query.q ?? "", sort: sort.key, dir: sort.dir, ...patch });

  const w = overview.windows[win];
  const refs = routeMap(index);
  const freq = new Map<string, { headways: number; bunched: number; gaps: number }>();
  for (const rd of props.frequent?.route_directions ?? []) {
    const f = freq.get(rd.key) ?? { headways: 0, bunched: 0, gaps: 0 };
    freq.set(rd.key, {
      headways: f.headways + rd.window_7d.headways,
      bunched: f.bunched + rd.window_7d.bunched,
      gaps: f.gaps + rd.window_7d.gaps,
    });
  }
  const rows: Row[] = w.routes
    .map((r) => {
      const f = freq.get(r.key);
      return {
        ...r,
        name: refs.get(r.key)?.long_name ?? "",
        mode: refs.get(r.key)?.mode ?? "other",
        frequent: f !== undefined,
        bunching_rate: f && f.headways ? f.bunched / f.headways : null,
        gap_rate: f && f.headways ? f.gaps / f.headways : null,
      };
    })
    .filter((r) => mode === "all" || r.mode === mode)
    .filter((r) => !onlyFrequent || r.frequent)
    .filter((r) => !search || r.key.toLowerCase().includes(search) || r.name.toLowerCase().includes(search));

  const value: Record<SortKey, (r: Row) => number | string | null> = {
    route: (r) => r.key,
    judged: (r) => r.judged,
    unobserved: (r) => r.unobserved_rate,
    canceled: (r) => r.canceled_rate,
    on_time: (r) => r.on_time_rate,
    late: (r) => r.late_rate,
    judged_share: (r) => r.judged_share,
    bunching: (r) => r.bunching_rate,
    gaps: (r) => r.gap_rate,
  };
  const get = value[sort.key as SortKey];
  rows.sort((a, b) => {
    const x = get(a);
    const y = get(b);
    if (x === null && y === null) return compareRouteKeys(a.key, b.key);
    if (x === null) return 1; // no figure: always last
    if (y === null) return -1;
    const c = typeof x === "string" ? compareRouteKeys(x, String(y)) : x - (y as number);
    return (sort.dir === "asc" ? c : -c) || compareRouteKeys(a.key, b.key);
  });

  const min = index.thresholds.min_day_coverage;
  const columns: Column<Row>[] = [
    {
      label: "Route",
      sortKey: "route",
      render: (r) => (
        <a href={routeHref(r.key, { period: win })}>
          <strong>{r.key}</strong>
          {r.name && <span className="route-name"> {r.name}</span>}
        </a>
      ),
    },
    { label: "Mode", render: (r) => MODE_LABEL[r.mode] },
    { label: "Trips judged", num: true, sortKey: "judged", render: (r) => count(r.judged) },
    { label: "Unobserved", num: true, sortKey: "unobserved", render: (r) => pct(r.unobserved_rate) },
    { label: "Canceled", num: true, sortKey: "canceled", render: (r) => pct(r.canceled_rate) },
    {
      label: "On time",
      num: true,
      sortKey: "on_time",
      render: (r) => (measuresOnTime(index, refs.get(r.key)?.route_type) ? pct(r.on_time_rate) : "n/a"),
    },
    {
      label: "Late",
      num: true,
      sortKey: "late",
      render: (r) => (measuresOnTime(index, refs.get(r.key)?.route_type) ? pct(r.late_rate) : "n/a"),
    },
    ...(onlyFrequent
      ? ([
          { label: "Bunched (7 days)", num: true, sortKey: "bunching", render: (r) => pct(r.bunching_rate) },
          { label: "Long gaps (7 days)", num: true, sortKey: "gaps", render: (r) => pct(r.gap_rate) },
        ] as Column<Row>[])
      : []),
    {
      label: "Judged",
      num: true,
      sortKey: "judged_share",
      render: (r) =>
        r.judged_share !== null && r.judged_share < min ? (
          <WarningBadge>{pct(r.judged_share, 0)}</WarningBadge>
        ) : (
          pct(r.judged_share, 0)
        ),
    },
  ];
  const untracked = index.routes.filter((r) => !r.tracked).sort((a, b) => compareRouteKeys(a.key, b.key));

  return (
    <>
      <div className="page-head">
        <h1>Routes</h1>
        <p className="muted">
          Every route the real-time feed carries, {rangeLabel(w.start, w.end)} ({w.days_with_data} of {w.days_expected} days
          with data). Select a column to sort; select a route for its own page.
        </p>
      </div>
      <ControlBar>
        <div className="control">
          <label className="control-label" htmlFor="route-search">
            Find a route
          </label>
          <input
            id="route-search"
            type="search"
            placeholder="Number or name"
            value={query.q ?? ""}
            onChange={(e) => set({ q: e.target.value })}
          />
        </div>
        <Segmented label="Mode" value={mode} options={MODE_FILTERS} onChange={(v) => set({ mode: v })} />
        <Segmented
          label="Routes"
          value={onlyFrequent ? "frequent" : "all"}
          options={[
            { value: "all", label: "All" },
            { value: "frequent", label: "Frequent only" },
          ]}
          onChange={(v) => set({ frequent: v === "frequent" ? "1" : "" })}
        />
        <Segmented
          label="Period"
          value={win}
          options={WINDOW_KEYS.map((k) => ({ value: k, label: WINDOW_LABEL[k] }))}
          onChange={(v) => set({ period: v })}
        />
      </ControlBar>
      <div className="card">
        <DataTable
          caption={plural(rows.length, "route")}
          rows={rows}
          rowKey={(r) => r.key}
          columns={columns}
          sort={sort}
          onSort={(key) =>
            set({
              sort: key,
              dir: sort.key === key ? (sort.dir === "asc" ? "desc" : "asc") : key === "route" ? "asc" : "desc",
            })
          }
          empty="No route matches."
        />
        <p className="muted small">
          On time is measured for buses only, so Metrorail and Metromover show n/a. {NO_ON_TIME_PLAIN} Their headway figures
          are on each route's page. "–" means too few trips or timepoints to compute a rate.
          {onlyFrequent &&
            ` Frequent routes are scheduled every ${index.thresholds.frequent_max_headway_s / 60} minutes or better; bunching and gaps cover the last 7 days.`}
        </p>
      </div>
      <details className="card disclosure">
        <summary>
          <h2>Not in the real-time feed ({untracked.length})</h2>
        </summary>
        <p className="muted small">
          These routes are in the county's schedule but the real-time feed doesn't carry them (mostly city-run trolleys and
          circulators), so they can't be measured here.
          <Info>
            The list follows Swiftly's route list and the feed itself: a route that starts reporting reliably joins
            automatically.
          </Info>
        </p>
        <p>{untracked.map((r) => (r.long_name ? `${r.key} (${r.long_name})` : r.key)).join(", ") || "None."}</p>
      </details>
    </>
  );
}
