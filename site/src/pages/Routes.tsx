// Every route in one sortable table, filtered by mode, name or frequency. Each row opens the route's page.
import { useState } from "react";
import { ControlBar, Explain, Info, Segmented, type Option } from "../components/controls";
import { PeriodPicker } from "../components/DayPicker";
import { DataTable, WarningBadge, WINDOW_KEYS, type Column, type SortState } from "../components/ui";
import { excludedRoutes, matchesExcluded, type ExcludedRoute } from "../excluded";
import { periodDates, sumHeadways } from "../explore";
import { compareRouteKeys, count, MODE_LABEL, pct, plural, rangeLabel } from "../format";
import { pick, routeHref, type Query } from "../router";
import { clock } from "../metrics";
import { readPeriod, windowOf } from "../period";
import type { Frequent, Mode, Overview, Summary, SiteIndex } from "../types";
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
  const win = readPeriod(query, index, WINDOW_KEYS, "7d");
  const mode = pick<ModeFilter>(query, "mode", MODE_FILTERS.map((m) => m.value), "all");
  const onlyFrequent = query.frequent === "1";
  const search = (query.q ?? "").trim().toLowerCase();
  const sort: SortState = { key: pick<SortKey>(query, "sort", SORTS, "route"), dir: query.dir === "desc" ? "desc" : "asc" };
  const set = (patch: Query) =>
    setQuery({ period: win, mode, frequent: onlyFrequent ? "1" : "", q: query.q ?? "", sort: sort.key, dir: sort.dir, ...patch });

  const w = windowOf(overview, win);
  const refs = routeMap(index);
  // Frequent in this period: a direction was scheduled often enough on at least one of its dates.
  const dates = periodDates(index, win);
  const freq = new Map<string, { headways: number; bunched: number; gaps: number }>();
  for (const rd of props.frequent?.route_directions ?? []) {
    if (!rd.daily.some((d) => dates.includes(d.service_date))) continue;
    const f = freq.get(rd.key) ?? { headways: 0, bunched: 0, gaps: 0 };
    const h = sumHeadways(rd.daily, dates);
    freq.set(rd.key, { headways: f.headways + h.headways, bunched: f.bunched + h.bunched, gaps: f.gaps + h.gaps });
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
          { label: "Bunched", num: true, sortKey: "bunching", render: (r) => pct(r.bunching_rate) },
          { label: "Long gaps", num: true, sortKey: "gaps", render: (r) => pct(r.gap_rate) },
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
  const excluded = excludedRoutes(index.routes);
  const excludedHits = search.length >= 2 ? excluded.filter((r) => matchesExcluded(r, search)) : [];
  const th = index.thresholds;

  return (
    <>
      <div className="page-head">
        <h1>Routes</h1>
        <p className="muted">
          Every route the live feed carries. Select a column to sort, or a route to open its page.
          <br />
          <span className="small">
            {rangeLabel(w.start, w.end)}: {w.days_with_data} of {plural(w.days_expected, "day")} with data
          </span>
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
            { value: "frequent", label: `Every ${th.frequent_max_headway_s / 60} min or better` },
          ]}
          onChange={(v) => set({ frequent: v === "frequent" ? "1" : "" })}
        />
        <PeriodPicker value={win} presets={WINDOW_KEYS} dates={index.dates} onChange={(v) => set({ period: v })} />
      </ControlBar>
      {onlyFrequent && (
        <p className="small callout frequent-note">
          <strong>Routes that come often enough to just show up.</strong> Here the wait for the next one matters more than the
          timetable, so the table adds how often they came bunched together or after a long gap.
          <Info label="Which routes are listed?">
            <Explain
              lead={`Routes scheduled every ${th.frequent_max_headway_s / 60} minutes or less, in at least one direction, between ${clock(th.frequent_window_start_s)} and ${clock(th.frequent_window_end_s)}.`}
              parts={[
                {
                  q: "Why isn't a frequent route here?",
                  a: "The wait is measured at timed stops along the way. A few frequent routes, such as 601, 602 and the Coral Gables Trolley, have timed stops only at their two ends, so it can't be measured.",
                },
                { q: "Why is a figure blank?", a: "Too few of the route's vehicles were in the live feed on those days to measure the wait fairly." },
              ]}
            />
          </Info>
        </p>
      )}
      {excludedHits.length > 0 && (
        <p className="notice">
          <strong>Not measured:</strong> {excludedHits.slice(0, 5).map((r) => excludedLabel(r)).join(", ")}
          {excludedHits.length > 5 && ` and ${excludedHits.length - 5} more`}. The live feed doesn't carry{" "}
          {excludedHits.length === 1 ? "this route's" : "these routes'"} own vehicles. See the list below.
        </p>
      )}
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
        <p className="muted small footnote">
          <strong>n/a</strong>: trains aren't judged on time; see the waits on their route pages. <strong>–</strong>: too few trips or
          stop checks for a rate.
        </p>
      </div>
      <ExcludedList routes={excluded} open={excludedHits.length > 0} search={excludedHits.length > 0 ? (query.q ?? "") : ""} />
    </>
  );
}

function excludedLabel(r: ExcludedRoute): string {
  return r.name ? `${r.key} (${r.city}, ${r.name})` : `${r.key} (${r.city})`;
}

/** Routes whose vehicles the live feed doesn't carry, by city, with their own search. */
export function ExcludedList(props: { routes: ExcludedRoute[]; open?: boolean; search?: string }) {
  const [typed, setTyped] = useState("");
  const search = typed || props.search || "";
  const shown = props.routes.filter((r) => matchesExcluded(r, search));
  const cities = [...new Set(shown.map((r) => r.city))];
  return (
    <details className="card disclosure" open={props.open || undefined}>
      <summary>
        <h2>Routes we can't measure ({props.routes.length})</h2>
      </summary>
      <p className="muted small">
        These are in the county's schedule, but the live feed doesn't carry their vehicles. Most are run by cities, such as trolleys.
        <Info>
          <Explain
            lead="A route can only be measured if its vehicles report their location to the live feed."
            parts={[{ q: "Can a route be added?", a: "Yes, automatically, once it reports reliably for a few days in a row." }]}
          />
        </Info>
      </p>
      <div className="control excluded-search">
        <label className="control-label" htmlFor="excluded-search">
          Is my route here?
        </label>
        <input
          id="excluded-search"
          type="search"
          placeholder="Route, name or city"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
        />
      </div>
      {shown.length === 0 ? (
        <p className="empty">No route here matches "{search}". If it's a Miami-Dade route, look for it in the table above.</p>
      ) : (
        <div className="city-grid">
          {cities.map((city) => (
            <section key={city} className="city">
              <h3>{city}</h3>
              <ul>
                {shown
                  .filter((r) => r.city === city)
                  .map((r) => (
                    <li key={r.key}>
                      <code>{r.key}</code>
                      <span>{r.name || "No name in the schedule"}</span>
                    </li>
                  ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </details>
  );
}
