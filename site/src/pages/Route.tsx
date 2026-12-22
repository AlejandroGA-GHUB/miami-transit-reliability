// One route, in tabs: a summary, then one view per question (did trips run, were they on time, how even were
// the gaps), and the list of trips behind the numbers.
import { ControlBar, Explain, Panel, Segmented, Tabs, Tile, ViewSwitch, type Option, type Tab, type View } from "../components/controls";
import { PeriodPicker } from "../components/DayPicker";
import { MetricDescription, MetricInfo, MetricResult } from "../components/MetricResult";
import { DataTable, WarningBadge } from "../components/ui";
import { buildResult, BY_LABEL, periodDates, periodUnavailable, type By } from "../explore";
import { count, dateLabel, datesInWindow, directionLabel, duration, localTime, MODE_LABEL, pct, ROUTE_NOTES } from "../format";
import { basisOf, formatMetric, METRIC, NO_ON_TIME_MORE, NO_ON_TIME_PLAIN, NO_ON_TIME_SHORT, type MetricId } from "../metrics";
import { dayWithoutService, isDay, isSingleDay, periodLabel, PERIODS, readPeriod } from "../period";
import { href, pick, routeHref, type Query } from "../router";
import type { DayKey, RouteDetail, SiteIndex, TripKind, WindowKey } from "../types";
import { CoverageBadge, measuresOnTime } from "./common";
import { exploreQuery } from "./Explore";
import { CancellationPanel } from "./Overview";

type TabId = "summary" | "trips" | "ontime" | "headways" | "list";
const TABS: TabId[] = ["summary", "trips", "ontime", "headways", "list"];
const TRIP_METRICS: MetricId[] = ["unobserved_rate", "canceled_rate", "observed_rate", "canceled_then_ran"];
const OTP_METRICS: MetricId[] = ["on_time_rate", "late_rate", "early_rate", "median_delay_s"];
const HEADWAY_METRICS: MetricId[] = ["bunching_rate", "gap_rate", "excess_wait_s"];
const ROUTE_BYS: By[] = ["day", "time_of_day", "direction"];
const HEADWAY_PERIODS: ("7d" | "30d" | "all")[] = ["7d", "30d", "all"];
const TRIP_LIST_LIMIT = 300;
const KIND_LABEL: Record<TripKind, string> = {
  unobserved: "Unobserved",
  canceled: "Canceled",
  canceled_then_ran: "Shown canceled, ran",
};

export function RouteView(props: { index: SiteIndex; route: RouteDetail; query?: Query; setQuery?: (q: Query) => void }) {
  const { index, route } = props;
  const query = props.query ?? {};
  const setQuery = props.setQuery ?? (() => undefined);
  const onTime = measuresOnTime(index, route.route_type);
  const hasHeadways = route.headways.length > 0;
  const tabs: Tab<TabId>[] = [
    { id: "summary", label: "Summary" },
    { id: "trips", label: "Trips" },
    { id: "ontime", label: "On time", disabled: onTime ? undefined : "Buses only: trains are judged by the time between them" },
    { id: "headways", label: "Headways", disabled: hasHeadways ? undefined : "Frequent routes only" },
    { id: "list", label: "Trip list" },
  ];
  let tab = pick<TabId>(query, "tab", TABS, "summary");
  if (tabs.find((t) => t.id === tab)?.disabled) tab = "summary";
  const set = (patch: Query) => setQuery({ ...query, tab, ...patch });
  const title = route.long_name ? `Route ${route.key} · ${route.long_name}` : `Route ${route.key}`;

  if (!route.tracked) {
    return (
      <>
        <h1>{title}</h1>
        <div className="notice">
          The live feed doesn't carry this route's own vehicles, so it can't be measured. It's listed because it's in the county's schedule.
        </div>
      </>
    );
  }

  return (
    <>
      <div className="page-head">
        <p className="small">
          <a href={href("routes")}>All routes</a>
        </p>
        <h1>{title}</h1>
        <p className="muted">
          {MODE_LABEL[route.mode]}.{" "}
          <a href={href("explore", exploreQuery({ metric: "unobserved_rate", scope: "routes", routes: [route.key, "", ""], period: "30d", by: "day" }))}>
            Compare with other routes
          </a>
        </p>
        {ROUTE_NOTES[route.key] && <p className="small callout">{ROUTE_NOTES[route.key]}</p>}
      </div>
      <Tabs label="Route views" tabs={tabs} value={tab} onChange={(t) => setQuery({ tab: t, period: query.period ?? "" })} />
      <div role="tabpanel">
        {tab === "summary" && <SummaryTab index={index} route={route} query={query} set={set} onTime={onTime} />}
        {tab === "trips" && <MetricTab index={index} route={route} query={query} set={set} metrics={TRIP_METRICS} />}
        {tab === "ontime" && <MetricTab index={index} route={route} query={query} set={set} metrics={OTP_METRICS} />}
        {tab === "headways" && <HeadwaysTab index={index} route={route} query={query} set={set} />}
        {tab === "list" && <TripListTab index={index} route={route} query={query} set={set} names={index.routes.find((r) => r.key === route.key)?.directions} />}
      </div>
    </>
  );
}

interface TabProps {
  index: SiteIndex;
  route: RouteDetail;
  query: Query;
  set: (q: Query) => void;
}

const PRESETS: WindowKey[] = ["1d", "7d", "30d"];

function NoService(props: { day: DayKey }) {
  return (
    <div className="notice">
      This route had no service planned for {dateLabel(props.day, true)}, so there's nothing to measure. Pick another period.
    </div>
  );
}

function SummaryTab(props: TabProps & { onTime: boolean }) {
  const { index, route, query, set } = props;
  const win = readPeriod(query, index, PRESETS, "7d");
  const days = isDay(win) ? 1 : index.windows[win];
  const s = route.windows[win];
  const detail = route.trip_detail[win]?.totals;
  const noService = dayWithoutService(route, index, win);
  const tile = (id: MetricId, target: TabId, disabled?: string) => (
    <Tile
      key={id}
      label={METRIC[id].label}
      value={formatMetric(METRIC[id], s?.[id as keyof typeof s] as number | null | undefined)}
      detail={basisOf(METRIC[id], s) ?? "No data in this period"}
      info={
        disabled ? (
          <Explain lead={NO_ON_TIME_PLAIN} parts={NO_ON_TIME_MORE} />
        ) : (
          <MetricInfo metric={METRIC[id]} thresholds={index.thresholds} />
        )
      }
      disabled={disabled}
      onSelect={() => set({ tab: target, metric: id, period: win })}
    />
  );
  return (
    <>
      <ControlBar>
        <PeriodPicker value={win} presets={PRESETS} dates={index.dates} onChange={(v) => set({ period: v })} />
        <CoverageBadge
          summary={s}
          index={index}
          daysWithData={isDay(win) ? 1 : datesInWindow(index.dates, index.latest_date, days)}
          daysExpected={days}
        />
      </ControlBar>
      {noService ? (
        <NoService day={noService} />
      ) : (
        <>
          <div className="tiles">
            {tile("unobserved_rate", "trips")}
            {tile("canceled_rate", "trips")}
            {tile("on_time_rate", "ontime", props.onTime ? undefined : NO_ON_TIME_SHORT)}
            {tile("judged_share", "trips")}
          </div>
          <p className="muted small">Select a figure to see it by day, time of day or direction.</p>
          <section className="grid two">
            <CancellationPanel detail={detail ?? undefined} periodLabel={isDay(win) ? periodLabel(win) : periodLabel(win).toLowerCase()} days={route.trip_detail_days} />
            <Panel
              title="Seen briefly"
              info={
                <Explain lead="Unobserved trips where the live feed showed a vehicle for a moment: too few reports, or not moving enough, to count." />
              }
            >
              {s && s.unobserved > 0 ? (
                <p className="small">
                  {count(s.unobserved_seen_briefly)} of the {count(s.unobserved)} unobserved trips were seen briefly. The rest never
                  appeared.
                </p>
              ) : (
                <p className="empty">No unobserved trips in this period.</p>
              )}
              <p className="small panel-links">
                <a href={routeHref(route.key, { tab: "list", period: win })}>See the trips</a>
              </p>
            </Panel>
          </section>
        </>
      )}
    </>
  );
}

/** One metric family (trips or on-time) with its own figure, breakdown and period controls. */
function MetricTab(props: TabProps & { metrics: MetricId[] }) {
  const { index, route, query, set, metrics } = props;
  const metric = pick<MetricId>(query, "metric", metrics, metrics[0]!);
  const m = METRIC[metric];
  const byUnavailable = (b: By) =>
    m.source === "trip_detail" && b === "day"
      ? "no daily figures"
      : m.source === "route_daily" && b !== "day"
        ? "by day only"
        : undefined;
  let by = pick<By>(query, "by", ROUTE_BYS, "day");
  if (byUnavailable(by)) by = ROUTE_BYS.find((b) => !byUnavailable(b)) ?? "day";
  let period = readPeriod(query, index, PERIODS, by === "day" ? "30d" : "7d");
  if (periodUnavailable(period, by)) period = "7d";
  // One day has no trend: picking a day moves "By day" to another breakdown, and "By day" widens a day to 30.
  const pickBy = (b: By) => set({ metric, by: b, period: b === "day" && isSingleDay(period) ? "30d" : period });
  const pickPeriod = (p: typeof period) => {
    const other = by === "day" && isSingleDay(p) ? ROUTE_BYS.find((b) => b !== "day" && !byUnavailable(b)) : undefined;
    set({ metric, by: other ?? by, period: p });
  };
  const view: View = query.view === "table" ? "table" : "chart";
  const state = { metric, scope: "routes" as const, routes: [route.key, "", ""], period, by };
  const data = buildResult(state, { index, overview: undefined as never, routeFiles: { [route.key]: route } });
  const title = `${m.label}, ${BY_LABEL[by].toLowerCase()}`;
  const noService = dayWithoutService(route, index, period);
  return (
    <>
      <ControlBar>
        <Segmented
          label="Figure"
          value={metric}
          options={metrics.map((id): Option<MetricId> => ({ value: id, label: METRIC[id].label }))}
          onChange={(v) => set({ metric: v, by, period })}
        />
        <Segmented
          label="Break down"
          value={by}
          options={ROUTE_BYS.map((b): Option<By> => ({ value: b, label: BY_LABEL[b], disabled: byUnavailable(b) }))}
          onChange={pickBy}
        />
        <PeriodPicker value={period} presets={PERIODS} dates={index.dates} unavailable={(p) => periodUnavailable(p, by)} onChange={pickPeriod} />
        <ViewSwitch value={view} onChange={(v) => set({ metric, by, period, view: v })} />
      </ControlBar>
      {noService ? (
        <NoService day={noService} />
      ) : (
        <Panel title={title} description={<MetricDescription metric={m} thresholds={index.thresholds} />}>
          <MetricResult metric={m} data={data} view={view} label={`Route ${route.key}: ${title}`} />
          {by !== "day" && (
            <p className="muted small footnote">These details cover the last {route.trip_detail_days} days at most.</p>
          )}
        </Panel>
      )}
    </>
  );
}

function HeadwaysTab(props: TabProps) {
  const { index, route, query, set } = props;
  const metric = pick<MetricId>(query, "metric", HEADWAY_METRICS, "bunching_rate");
  const m = METRIC[metric];
  const period = readPeriod(query, index, HEADWAY_PERIODS, "30d");
  const view: View = query.view === "table" ? "table" : "chart";
  const data = buildResult(
    { metric, scope: "routes", routes: [route.key, "", ""], period, by: "day" },
    { index, overview: undefined as never, routeFiles: { [route.key]: route } },
  );
  const dates = periodDates(index, period);
  const rows = route.headways.filter((h) => dates.includes(h.service_date)).reverse();
  const names = index.routes.find((r) => r.key === route.key)?.directions;
  const noService = dayWithoutService(route, index, period);
  return (
    <>
      <ControlBar>
        <Segmented
          label="Figure"
          value={metric}
          options={HEADWAY_METRICS.map((id): Option<MetricId> => ({ value: id, label: METRIC[id].label }))}
          onChange={(v) => set({ metric: v, period })}
        />
        <PeriodPicker value={period} presets={HEADWAY_PERIODS} dates={index.dates} onChange={(v) => set({ metric, period: v })} />
        <ViewSwitch value={view} onChange={(v) => set({ metric, period, view: v })} />
      </ControlBar>
      {noService ? (
        <NoService day={noService} />
      ) : (
        <Panel
          title={view === "chart" ? `${m.label}, by day and direction` : "Every headway figure, by day and direction"}
          description={<MetricDescription metric={m} thresholds={index.thresholds} />}
        >
          {view === "chart" ? (
            <MetricResult metric={m} data={data} view="chart" label={`Route ${route.key}: ${m.label} by day`} />
          ) : (
            <DataTable
              caption="Headways by day and direction"
              rows={rows}
              rowKey={(h) => `${h.service_date}-${h.direction_id}`}
              columns={[
                { label: "Date", render: (h) => dateLabel(h.service_date) },
                { label: "Direction", render: (h) => directionLabel(h.direction_id, names) },
                { label: "Scheduled", num: true, render: (h) => duration(h.scheduled_headway_median_s) },
                { label: "Observed median", num: true, render: (h) => duration(h.observed_headway_median_s) },
                { label: "Gaps measured", num: true, render: (h) => count(h.headways) },
                { label: "Bunched", num: true, render: (h) => pct(h.bunching_rate) },
                { label: "Long gaps", num: true, render: (h) => pct(h.gap_rate) },
                { label: "Excess wait", num: true, render: (h) => duration(h.excess_wait_s) },
                { label: "", render: (h) => (h.low_coverage ? <WarningBadge>Low coverage</WarningBadge> : null) },
              ]}
            />
          )}
          <p className="muted small footnote">
            <strong>Low coverage</strong> days had fewer than {pct(index.thresholds.headway_min_observed_share, 0)} of trips
            observed, so the gaps look longer than they were. They aren't drawn on the chart or counted in rankings.
          </p>
        </Panel>
      )}
    </>
  );
}

function TripListTab(props: { index: SiteIndex; route: RouteDetail; query: Query; set: (q: Query) => void; names?: Record<string, string> }) {
  const { index, route, query, set } = props;
  const period = readPeriod(query, index, PRESETS, "30d");
  const dates = periodDates(index, period);
  const listed = route.trip_list.filter((t) => dates.includes(t.service_date));
  const kinds: ("all" | TripKind)[] = ["all", "unobserved", "canceled", "canceled_then_ran"];
  const kind = pick(query, "kind", kinds, "all");
  const counts = Object.fromEntries(kinds.map((k) => [k, listed.filter((t) => k === "all" || t.kind === k).length]));
  const trips = listed.filter((t) => kind === "all" || t.kind === kind).reverse(); // newest first
  const observed = route.trip_detail[period]?.totals.observed;
  const noService = dayWithoutService(route, index, period);
  return (
    <>
      <ControlBar>
        <Segmented
          label="Show"
          value={kind}
          options={kinds.map((k) => ({ value: k, label: `${k === "all" ? "All listed" : KIND_LABEL[k]} (${counts[k]})` }))}
          onChange={(v) => set({ kind: v, period })}
        />
        <PeriodPicker value={period} presets={PRESETS} dates={index.dates} onChange={(v) => set({ period: v })} />
      </ControlBar>
      {noService ? (
        <NoService day={noService} />
      ) : (
        <Panel
          title="Trips behind the numbers"
          description={
            <p>
              Only trips that need a look are listed: unobserved, canceled, or shown canceled before running.
              {observed !== undefined &&
                ` The other ${count(observed - counts.canceled_then_ran!)} trips in this period were seen running normally and aren't listed.`}
            </p>
          }
          info={
            <Explain
              parts={[
                { q: "Unobserved", a: "Didn't appear in the live feed, or too little to count. \"Seen briefly\" means a vehicle showed for a moment." },
                { q: "Canceled", a: "Marked canceled, not restored before its start, and not seen running." },
                { q: "Shown canceled, ran", a: "Marked canceled and not restored before its start, but ran. Counts as a normal trip." },
                { q: "How far back?", a: `The last ${route.trip_detail_days} days.` },
              ]}
            />
          }
        >
          <DataTable
            rows={trips.slice(0, TRIP_LIST_LIMIT)}
            rowKey={(t) => `${t.service_date}-${t.trip_id}`}
            empty="No trips of this kind in the period."
            columns={[
              { label: "Date", render: (t) => dateLabel(t.service_date) },
              { label: "Scheduled start", render: (t) => localTime(t.start_local, t.service_date) },
              { label: "Direction", render: (t) => directionLabel(t.direction_id, props.names) },
              { label: "What happened", render: (t) => KIND_LABEL[t.kind] + (t.seen_briefly ? ", seen briefly" : "") },
              { label: "Cancellation shown", render: (t) => noticeLabel(t.notice_s) },
              { label: "Trip ID", render: (t) => <code>{t.trip_id}</code> },
            ]}
          />
          {trips.length > TRIP_LIST_LIMIT && (
            <p className="muted small">
              Showing the latest {TRIP_LIST_LIMIT} of {count(trips.length)}.
            </p>
          )}
        </Panel>
      )}
    </>
  );
}

function noticeLabel(s: number | null): string {
  if (s === null) return "";
  if (s < 0) return `${duration(-s)} after the start`;
  if (s >= 3600) return `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min before`;
  return `${duration(s)} before`;
}

