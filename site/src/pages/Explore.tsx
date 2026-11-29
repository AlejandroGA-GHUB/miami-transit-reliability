// Full control: any metric, for any scope, broken down any supported way, as a chart or a table. The state is
// in the URL, so every view can be linked.
import { ControlBar, Segmented, ViewSwitch, type Option, type View } from "../components/controls";
import { PeriodPicker } from "../components/DayPicker";
import { MetricDescription, MetricResult } from "../components/MetricResult";
import { Select } from "../components/Select";
import { useJson } from "../data";
import {
  buildResult,
  BY_LABEL,
  BYS,
  byUnavailable,
  choose,
  headlines,
  MAX_ROUTES,
  metricUnavailable,
  normalize,
  periodUnavailable,
  RANK_SORTS,
  rankDir,
  SCOPE_LABEL,
  SCOPES,
  SLOT_COLOR,
  type By,
  type ExploreState,
  type RankSort,
  type ScopeKey,
  type SortDir,
} from "../explore";
import { compareRouteKeys, MODE_LABEL } from "../format";
import {
  countNames,
  formatMetric,
  GROUP_LABEL,
  METRIC,
  METRIC_IDS,
  METRICS,
  type MetricDef,
  type MetricGroup,
  type MetricId,
} from "../metrics";
import { pick, routeHref, type Query } from "../router";
import { hasTripDetail, isDay, PERIODS, periodLabel, readPeriod, routeWithDay } from "../period";
import type { DayRoutes, Frequent, Mode, Overview, RouteDetail, SiteIndex } from "../types";

export function readExploreState(q: Query, index: SiteIndex): ExploreState {
  return normalize(
    {
      metric: pick(q, "metric", METRIC_IDS, "unobserved_rate"),
      scope: pick(q, "scope", SCOPES, "ALL_BUS"),
      routes: [q.r1 ?? "", q.r2 ?? "", q.r3 ?? ""].map((k) => (index.routes.some((r) => r.key === k && r.tracked) ? k : "")),
      period: readPeriod(q, index, PERIODS, "30d"),
      by: pick(q, "by", BYS, "day"),
      sort: pick<RankSort>(q, "sort", RANK_SORTS, "rate"),
      dir: q.dir === "asc" || q.dir === "desc" ? q.dir : undefined,
    },
    index,
  );
}

export function exploreQuery(s: ExploreState): Query {
  return {
    metric: s.metric,
    scope: s.scope,
    r1: s.routes[0] ?? "",
    r2: s.routes[1] ?? "",
    r3: s.routes[2] ?? "",
    period: s.period,
    by: s.by,
    sort: s.sort && s.sort !== "rate" ? s.sort : "",
    dir: s.dir ?? "",
  };
}

/** "Sort by" choices for a ranking: the rate, then the count and total behind it when the metric has them. */
function sortOptions(m: MetricDef): Option<RankSort>[] {
  const names = countNames(m);
  return [
    { value: "rate", label: `${m.label} (%)` },
    ...(names
      ? [
          { value: "count" as const, label: names.n },
          { value: "total" as const, label: names.of },
        ]
      : []),
  ];
}

export function ExploreView(props: {
  index: SiteIndex;
  overview: Overview;
  query: Query;
  setQuery: (q: Query) => void;
  /** Loaded files, for tests; the page loads them itself otherwise. */
  frequent?: Frequent | null;
  routeFiles?: Record<string, RouteDetail | undefined>;
}) {
  const { index, overview, query } = props;
  const s = readExploreState(query, index);
  const view: View = query.view === "table" ? "table" : "chart";
  const m = METRIC[s.metric];
  const set = (next: Partial<ExploreState>) => props.setQuery(exploreQuery(normalize(choose(s, next), index)));

  const files = useRouteFiles(index, s.scope === "routes" ? s.routes : [], props.routeFiles);
  // A picked day's breakdowns are in their own file; its totals are in the route files already.
  const day = isDay(s.period) ? s.period : null;
  const needDay = day !== null && s.scope === "routes" && hasTripDetail(day, index) && !props.routeFiles;
  const dayRoutes = useJson<DayRoutes>(needDay ? `days/${day}-routes.json` : null);
  const loaded = day
    ? Object.fromEntries(
        Object.entries(files).map(([k, r]) => [k, r && routeWithDay(r, day, dayRoutes.status === "ok" ? dayRoutes.data : null)]),
      )
    : files;
  const freq = useJson<Frequent>(props.frequent === undefined && m.source === "headways" && s.by === "ranking" ? "frequent.json" : null);
  const frequent = props.frequent ?? (freq.status === "ok" ? freq.data : null);
  const data = { index, overview, frequent, routeFiles: loaded };
  const routesPicked = s.routes.some(Boolean);
  const blocked =
    s.scope === "routes" && !routesPicked
      ? "Pick up to three routes to compare."
      : byUnavailable(s.by, m, s) ?? periodUnavailable(s.period, s.by) ?? metricUnavailable(m, s, index);
  const waiting = (s.scope === "routes" && s.routes.some((k) => k && !loaded[k])) || (needDay && dayRoutes.status === "loading");

  const groups = Object.keys(GROUP_LABEL) as MetricGroup[];
  const metricOptions = groups.map((g) => ({
    group: GROUP_LABEL[g],
    options: METRICS.filter((x) => x.group === g).map((x): Option<MetricId> => ({
      value: x.id,
      label: x.label,
      disabled: metricUnavailable(x, s, index),
    })),
  }));
  const title = `${m.label}, ${BY_LABEL[s.by].toLowerCase()}`;
  const lines = blocked || waiting ? [] : headlines(s, data);

  return (
    <>
      <div className="page-head">
        <h1>Explore</h1>
        <p className="muted">
          Choose a figure and how to break it down. Choices that don't apply are greyed out and say why. To share a view,
          copy the link in your address bar.
        </p>
      </div>

      <ControlBar>
        <Select label="Figure" value={s.metric} options={metricOptions} onChange={(metric) => set({ metric })} />
        <Select
          label="Service"
          value={s.scope}
          options={SCOPES.map((k): Option<ScopeKey> => ({ value: k, label: SCOPE_LABEL[k] }))}
          onChange={(scope) => set({ scope })}
        />
        <Select
          label="Break down"
          value={s.by}
          options={BYS.map((b): Option<By> => ({ value: b, label: BY_LABEL[b], disabled: byUnavailable(b, m, s) }))}
          onChange={(by) => set({ by })}
        />
        <PeriodPicker
          value={s.period}
          presets={PERIODS}
          dates={index.dates}
          unavailable={(p) => periodUnavailable(p, s.by)}
          onChange={(period) => set({ period })}
        />
        <ViewSwitch value={view} onChange={(v) => props.setQuery({ ...exploreQuery(s), view: v })} />
      </ControlBar>

      {s.by === "ranking" && !blocked && (
        <ControlBar>
          <Select label="Sort by" value={s.sort ?? "rate"} options={sortOptions(m)} onChange={(sort) => set({ sort })} />
          <Segmented
            label="Order"
            value={rankDir(s, m)}
            options={[
              { value: "desc" as SortDir, label: "Highest first" },
              { value: "asc" as SortDir, label: "Lowest first" },
            ]}
            onChange={(dir) => set({ dir })}
          />
        </ControlBar>
      )}

      {s.scope === "routes" && <RoutePicker index={index} routes={s.routes} onChange={(routes) => set({ routes })} />}

      <section className="card panel">
        <div className="panel-head">
          <h2>{title}</h2>
        </div>
        <div className="panel-about">
          <MetricDescription metric={m} thresholds={index.thresholds} />
        </div>
        {lines.length > 0 && (
          <ul className="headlines">
            {lines.map((h) => (
              <li key={h.id}>
                <span className="headline-label">
                  {h.label}, {isDay(s.period) ? periodLabel(s.period) : periodLabel(s.period).toLowerCase()}
                </span>
                <strong>{formatMetric(m, h.value)}</strong>
                {h.basis && <span className="muted small">{h.basis}</span>}
              </li>
            ))}
          </ul>
        )}
        {blocked ? (
          <p className="empty">{blocked.charAt(0).toUpperCase() + blocked.slice(1)}.</p>
        ) : waiting ? (
          <p className="muted">Loading…</p>
        ) : (
          <MetricResult metric={m} data={buildResult(s, data)} view={view} label={title} />
        )}
        <Footnote metric={s.metric} by={s.by} overview={overview} />
      </section>
    </>
  );
}

function Footnote(props: { metric: MetricId; by: By; overview: Overview }) {
  const m = METRIC[props.metric];
  const notes: string[] = [];
  if (m.source === "trip_detail" || props.by === "time_of_day" || props.by === "direction") {
    notes.push(`These details cover the last ${props.overview.trip_detail_days} days at most.`);
  }
  if (props.by === "ranking") notes.push("Select a route to open its page.");
  if (props.by === "ranking" && m.source !== "headways") {
    notes.push(`Routes with fewer than ${props.overview.rank_min_judged} judged trips aren't ranked.`);
  }
  if (props.by === "ranking" && m.source === "headways") {
    notes.push(
      "Frequent routes only. Days when too few of a route's vehicles were in the feed are left out, and a route with no other days isn't ranked.",
    );
  }
  if (props.by === "day" && m.source === "headways") {
    notes.push("Days when too few of the route's vehicles were in the feed aren't drawn (marked low coverage in the table).");
  }
  return notes.length ? <p className="muted small footnote">{notes.join(" ")}</p> : null;
}

/** Up to three routes, each keeping its color slot. */
function RoutePicker(props: { index: SiteIndex; routes: string[]; onChange: (r: string[]) => void }) {
  const tracked = props.index.routes.filter((r) => r.tracked);
  const free = props.routes.findIndex((k) => !k);
  const byMode = (["bus", "rail", "mover", "other"] as Mode[])
    .map((mode) => ({
      group: MODE_LABEL[mode],
      options: tracked
        .filter((r) => r.mode === mode && !props.routes.includes(r.key))
        .sort((a, b) => compareRouteKeys(a.key, b.key))
        .map((r) => ({ value: r.key, label: r.long_name ? `${r.key} · ${r.long_name}` : r.key })),
    }))
    .filter((g) => g.options.length > 0);
  return (
    <div className="route-picker">
      <ul className="chips" aria-label="Selected routes">
        {props.routes.map((k, slot) =>
          k ? (
            <li key={k}>
              <span className="key-line" style={{ background: `var(${SLOT_COLOR[slot]})` }} aria-hidden="true" />
              <a href={routeHref(k)}>Route {k}</a>
              <button
                type="button"
                aria-label={`Remove route ${k}`}
                onClick={() => props.onChange(props.routes.map((x, i) => (i === slot ? "" : x)))}
              >
                ×
              </button>
            </li>
          ) : null,
        )}
      </ul>
      {free >= 0 ? (
        <Select
          label="Add a route"
          value=""
          placeholder="Choose…"
          options={byMode}
          onChange={(k) => props.onChange(props.routes.map((x, i) => (i === free ? k : x)))}
        />
      ) : (
        <span className="muted small">Up to {MAX_ROUTES} routes. Remove one to add another.</span>
      )}
    </div>
  );
}

/** Loads the selected routes' files (a fixed number of hooks, one per slot). */
function useRouteFiles(index: SiteIndex, keys: string[], given?: Record<string, RouteDetail | undefined>) {
  const file = (k: string | undefined) => (given || !k ? null : (index.routes.find((r) => r.key === k)?.file ?? null));
  const a = useJson<RouteDetail>(file(keys[0]));
  const b = useJson<RouteDetail>(file(keys[1]));
  const c = useJson<RouteDetail>(file(keys[2]));
  if (given) return given;
  const out: Record<string, RouteDetail | undefined> = {};
  [a, b, c].forEach((st, i) => {
    const k = keys[i];
    if (k && st.status === "ok") out[k] = st.data;
  });
  return out;
}
