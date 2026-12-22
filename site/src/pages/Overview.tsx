// The light page: one mode at a time, four headline figures, and one trend chart that follows the selected
// figure. Everything else lives in Explore, Routes and the route pages.
import { ControlBar, Explain, Info, Panel, Segmented, Tile, ViewSwitch, type Option, type View } from "../components/controls";
import { PeriodPicker } from "../components/DayPicker";
import { MetricDescription, MetricInfo, MetricResult } from "../components/MetricResult";
import { MeterList, WINDOW_KEYS } from "../components/ui";
import { buildResult } from "../explore";
import { count, dateLabel, pct, plural, rangeLabel } from "../format";
import { basisOf, formatMetric, METRIC, NO_ON_TIME_MORE, NO_ON_TIME_PLAIN, NO_ON_TIME_SHORT, type MetricId } from "../metrics";
import { isDay, periodLabel, readPeriod, windowOf } from "../period";
import { href, pick, routeHref, type Query } from "../router";
import type { AggregateKey, DayKey, Overview, SiteIndex, TripDetailSummary, UnderReview, WindowKey } from "../types";
import { CoverageBadge, routeMap, routeTitle } from "./common";
import { exploreQuery } from "./Explore";

const MODES: Option<AggregateKey>[] = [
  { value: "ALL_BUS", label: "Metrobus" },
  { value: "ALL_RAIL", label: "Metrorail" },
  { value: "ALL_MOVER", label: "Metromover" },
  { value: "ALL", label: "All" },
];
const TILE_METRICS: MetricId[] = ["unobserved_rate", "canceled_rate", "on_time_rate", "judged_share"];
const WATCH = 5;

export function UnderReviewNotice(props: { review: UnderReview }) {
  const r = props.review;
  const list = r.routes.join(", ");
  const one = r.routes.length === 1;
  return (
    <div className="notice">
      On {dateLabel(r.service_date, true)}, {one ? `route ${list}` : `routes ${list}`} had no trips observed at all and{" "}
      {one ? "is" : "are"} under review: the feed may not carry {one ? "it" : "them"}, or the service may not have run.
      Until checked, {one ? "its" : "their"} {count(r.trips)} trips count as unobserved. Without them, that day's
      unobserved rate was {pct(r.unobserved_rate_without)}.
    </div>
  );
}

export function OverviewView(props: { index: SiteIndex; overview: Overview; query?: Query; setQuery?: (q: Query) => void }) {
  const { index, overview } = props;
  const query = props.query ?? {};
  const setQuery = props.setQuery ?? (() => undefined);
  const mode = pick(query, "mode", MODES.map((m) => m.value), "ALL_BUS");
  const win = readPeriod(query, index, WINDOW_KEYS, "7d");
  const busOnly = mode === "ALL_RAIL" || mode === "ALL_MOVER";
  let metric = pick<MetricId>(query, "metric", TILE_METRICS, "unobserved_rate");
  if (busOnly && METRIC[metric].busOnly) metric = "unobserved_rate";
  const view: View = query.view === "table" ? "table" : "chart";
  const set = (patch: Query) => setQuery({ mode, period: win, metric, view, ...patch });

  const w = windowOf(overview, win);
  const summary = w.modes[mode];
  const detail = overview.trip_detail[win]?.[mode]?.totals;
  const m = METRIC[metric];
  const trend = buildResult(
    { metric, scope: mode, routes: ["", "", ""], period: "30d", by: "day" },
    { index, overview, routeFiles: {} },
  );
  const modeName = MODES.find((x) => x.value === mode)?.label ?? "";

  return (
    <>
      <div className="page-head">
        <h1>Is Miami-Dade transit running as scheduled?</h1>
        <p className="muted">
          Every scheduled trip compared with the county's public real-time feed. Latest service day:{" "}
          {dateLabel(overview.latest_date, true)}.
        </p>
      </div>

      <ControlBar>
        <Segmented label="Mode" value={mode} options={MODES} onChange={(v) => set({ mode: v })} />
        <PeriodPicker value={win} presets={WINDOW_KEYS} dates={index.dates} onChange={(v) => set({ period: v })} />
      </ControlBar>

      <div className="status-strip">
        <span className="muted small">{rangeLabel(w.start, w.end)}</span>
        <CoverageBadge summary={summary} index={index} daysWithData={w.days_with_data} daysExpected={w.days_expected} />
      </div>
      {overview.under_review && w.end === overview.latest_date && <UnderReviewNotice review={overview.under_review} />}

      <div className="tiles">
        {TILE_METRICS.map((id) => {
          const t = METRIC[id];
          return (
            <Tile
              key={id}
              label={t.label}
              value={formatMetric(t, summary?.[id as keyof typeof summary] as number | null | undefined)}
              detail={basisOf(t, summary) ?? "No data in this period"}
              disabled={busOnly && t.busOnly ? NO_ON_TIME_SHORT : undefined}
              info={
                busOnly && t.busOnly ? (
                  <Explain lead={NO_ON_TIME_PLAIN} parts={NO_ON_TIME_MORE} />
                ) : (
                  <MetricInfo metric={t} thresholds={index.thresholds} />
                )
              }
              selected={id === metric}
              onSelect={() => set({ metric: id })}
            />
          );
        })}
      </div>

      <Panel
        title={`${m.label}, ${modeName}, daily`}
        description={<MetricDescription metric={m} thresholds={index.thresholds} />}
        actions={<ViewSwitch value={view} onChange={(v) => set({ view: v })} />}
      >
        <MetricResult metric={m} data={trend} view={view} label={`${m.label}, ${modeName}, by day`} />
        <p className="small panel-links">
          <a href={href("explore", { ...exploreQuery({ metric, scope: mode, routes: ["", "", ""], period: "30d", by: "day" }) })}>
            Break this down in Explore
          </a>
        </p>
      </Panel>

      <section className="grid two">
        <CancellationPanel detail={detail} periodLabel={isDay(win) ? periodLabel(win) : periodLabel(win).toLowerCase()} days={overview.trip_detail_days} />
        <WatchList overview={overview} index={index} win={win} mode={mode} />
      </section>
    </>
  );
}

/** How much warning canceled trips gave, and trips shown canceled that ran anyway. */
export function CancellationPanel(props: { detail: TripDetailSummary | undefined; periodLabel: string; days: number }) {
  const d = props.detail;
  const rows = d
    ? [
        { id: "1h", name: "1 hour or more before", value: d.canceled_notice_1h_plus },
        { id: "15", name: "15 to 60 minutes before", value: d.canceled_notice_15_60m },
        { id: "0", name: "Under 15 minutes before", value: d.canceled_notice_under_15m },
        { id: "after", name: "After the scheduled start", value: d.canceled_after_start },
      ]
    : [];
  const total = rows.reduce((a, r) => a + r.value, 0);
  return (
    <Panel
      title="Cancellations"
      info={
        <Explain
          lead="How much warning riders got before a canceled trip."
          parts={[
            { q: "How is it measured?", a: "From when the live feed first showed the trip as canceled to its scheduled start." },
            { q: "What if it was taken back?", a: "Trips the feed restored before their start aren't counted here." },
            { q: "How far back?", a: `The last ${props.days} days at most.` },
          ]}
        />
      }
    >
      {!d ? (
        <p className="empty">No cancellation details for this period.</p>
      ) : d.canceled === 0 ? (
        <p className="empty">No canceled trips in this period.</p>
      ) : (
        <>
          <p className="small">
            {plural(d.canceled, "trip")} canceled ({pct(d.canceled_rate)} of judged trips), {props.periodLabel}. Warning
            riders got:
          </p>
          <MeterList
            label="Canceled trips by warning before the scheduled start"
            rows={rows.map((r) => ({ ...r, figure: count(r.value), sub: pct(total ? r.value / total : null, 0) }))}
          />
        </>
      )}
      {d && d.canceled_then_ran > 0 && (
        <p className="small callout">
          <strong>{plural(d.canceled_then_ran, "more trip")}</strong> {d.canceled_then_ran === 1 ? "was" : "were"} shown as
          canceled in the feed but ran anyway. {d.canceled_then_ran === 1 ? "It counts as a normal trip." : "They count as normal trips."}
          <Info>
            <Explain
              lead="A rider who checked an app at the wrong moment would have expected no bus."
              parts={[{ q: "Where are they?", a: "In each route's trip list." }]}
            />
          </Info>
        </p>
      )}
    </Panel>
  );
}

function WatchList(props: { overview: Overview; index: SiteIndex; win: WindowKey | DayKey; mode: AggregateKey }) {
  const { overview, index, win, mode } = props;
  const routes = routeMap(index);
  const want = { ALL_BUS: "bus", ALL_RAIL: "rail", ALL_MOVER: "mover", ALL: undefined }[mode];
  const ranked = windowOf(overview, win)
    .routes.filter((r) => (want === undefined || routes.get(r.key)?.mode === want) && r.judged >= overview.rank_min_judged)
    .filter((r) => r.unobserved_rate !== null)
    .sort((a, b) => (b.unobserved_rate ?? 0) - (a.unobserved_rate ?? 0) || a.key.localeCompare(b.key))
    .slice(0, WATCH);
  return (
    <Panel title="Most trips unobserved" info={`Routes with at least ${overview.rank_min_judged} judged trips in the period.`}>
      <MeterList
        label="Routes with the highest unobserved rate"
        rows={ranked.map((r) => ({
          id: r.key,
          name: <a href={routeHref(r.key, { period: win })}>{routeTitle(routes.get(r.key), r.key)}</a>,
          value: r.unobserved_rate,
          figure: pct(r.unobserved_rate),
          sub: `${count(r.unobserved)} of ${count(r.judged)}`,
        }))}
        empty="No route has enough judged trips yet."
      />
      <p className="small panel-links">
        <a href={href("explore", { metric: "unobserved_rate", scope: mode, period: win, by: "ranking" })}>
          Rank every route
        </a>
        {" · "}
        <a href={href("routes")}>All routes</a>
      </p>
    </Panel>
  );
}
