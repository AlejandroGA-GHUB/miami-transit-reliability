// How far to trust the numbers: what the collector captured, what the pipeline flagged, and how accurate the
// estimated stop times are. One tab per question.
import type { ReactNode } from "react";
import { ControlBar, Explain, Info, Panel, Tabs, ViewSwitch, type Tab, type View } from "../components/controls";
import { DayPicker } from "../components/DayPicker";
import { LineChart } from "../components/LineChart";
import { DataTable, WarningBadge } from "../components/ui";
import { compareRouteKeys, count, dateLabel, duration, pct } from "../format";
import { pick, routeHref, type Query } from "../router";
import type { AccuracyStat, CollectorFeed, FeedHealth, PipelineAlert, SiteIndex } from "../types";
import { serviceName } from "./common";

type TabId = "collection" | "checks" | "accuracy";
const TABS: Tab<TabId>[] = [
  { id: "collection", label: "Collection" },
  { id: "checks", label: "Checks & alerts" },
  { id: "accuracy", label: "Accuracy" },
];

/** Alerts not already listed (a tracked route with no observations is in routes_needing_review). */
export function alertText(a: PipelineAlert): string[] {
  switch (a.alert) {
    case "not_tracked_route_reporting":
      return [`Route ${a.route} (not counted) started reporting: ${pct(a.observed_share ?? null)} of trips observed`];
    case "route_auto_tracked":
      return [`Route ${a.route} now counted: reporting reliably`];
    case "route_list_added":
      return [`Route ${a.route} added to the feed's route list`];
    case "route_list_removed":
      return [`Route ${a.route} removed from the feed's route list`];
    case "route_list_stale":
    case "route_list_missing":
      return ["The feed's route list is out of date"];
    default:
      return [];
  }
}

function feedCell(f: CollectorFeed | undefined) {
  if (!f) return "–";
  return `${pct(f.coverage)} (${count(f.captured)} of ${count(f.expected)})`;
}

export function QualityView(props: { index: SiteIndex; health: FeedHealth; query?: Query; setQuery?: (q: Query) => void }) {
  const query = props.query ?? {};
  const setQuery = props.setQuery ?? (() => undefined);
  const tab = pick<TabId>(query, "tab", TABS.map((t) => t.id), "collection");
  return (
    <>
      <div className="page-head">
        <h1>Data quality</h1>
        <p className="muted">
          How far to trust the figures: how complete our recording is, what looked unusual, and how accurate the estimated
          stop times are.
        </p>
      </div>
      <Tabs label="Data quality views" tabs={TABS} value={tab} onChange={(t) => setQuery({ tab: t })} />
      <div role="tabpanel">
        {tab === "collection" && <CollectionTab {...props} query={query} setQuery={setQuery} />}
        {tab === "checks" && <ChecksTab {...props} />}
        {tab === "accuracy" && <AccuracyTab {...props} query={query} setQuery={setQuery} />}
      </div>
    </>
  );
}

function CollectionTab(props: { index: SiteIndex; health: FeedHealth; query: Query; setQuery: (q: Query) => void }) {
  const { index, health, query, setQuery } = props;
  const view: View = query.view === "table" ? "table" : "chart";
  const min = index.thresholds.min_day_coverage;
  const dates = health.daily.map((d) => d.service_date);
  return (
    <>
      <ControlBar>
        <ViewSwitch value={view} onChange={(v) => setQuery({ tab: "collection", view: v })} />
      </ControlBar>
      <Panel
        title="How complete is our recording?"
        description={<p>The share of planned recordings of the live feed that we got, and of trips we could judge from them.</p>}
        info={
          <Explain
            parts={[
              { q: "Vehicle positions", a: "Where every bus and train is. Saved every 20 seconds (every minute before Nov 27, 2026)." },
              { q: "Trip updates", a: "Which trips are canceled. Saved every 5 minutes." },
              { q: "Trips judged", a: "Trips we recorded enough of to say whether they showed up." },
              { q: "When?", a: "From an hour before the day's first trip to an hour after its last. A failed attempt is retried once." },
            ]}
          />
        }
      >
        {view === "chart" ? (
          <LineChart
            dates={dates}
            series={[
              { id: "vp", label: "Vehicle positions", color: "--series-1", values: health.daily.map((d) => d.collector?.["vehicle-positions"]?.coverage ?? null) },
              { id: "tu", label: "Trip updates", color: "--series-2", values: health.daily.map((d) => d.collector?.["trip-updates"]?.coverage ?? null) },
              { id: "judged", label: "Trips judged", color: "--series-3", values: health.daily.map((d) => d.judged_share) },
            ]}
            format={(v) => pct(v, 0)}
            yMax={1}
            label="Share of scheduled snapshots captured, and of trips judged, by day"
          />
        ) : (
          <DataTable
            caption="Per service day"
            rows={[...health.daily].reverse()}
            rowKey={(d) => d.service_date}
            columns={[
              { label: "Date", render: (d) => dateLabel(d.service_date) },
              { label: "Vehicle positions", num: true, render: (d) => feedCell(d.collector?.["vehicle-positions"]) },
              { label: "Trip updates", num: true, render: (d) => feedCell(d.collector?.["trip-updates"]) },
              {
                label: "Failed fetches",
                num: true,
                render: (d) => (d.collector ? count(Object.values(d.collector).reduce((n, f) => n + f.failed, 0)) : "–"),
              },
              {
                label: "Trips judged",
                num: true,
                render: (d) =>
                  d.judged_share !== null && d.judged_share < min ? <WarningBadge>{pct(d.judged_share)}</WarningBadge> : pct(d.judged_share),
              },
              { label: "Unreadable snapshots", num: true, render: (d) => count(d.decode_failures) },
            ]}
          />
        )}
      </Panel>
    </>
  );
}

interface Item {
  /** The route or mode it's about; routes link to their page. */
  key?: string;
  text: string;
  note?: string;
}

function ItemText(props: { item: Item }): ReactNode {
  const { key, text, note } = props.item;
  return (
    <>
      {key !== undefined && (
        <>{key.startsWith("ALL") ? <strong>{serviceName(key)}</strong> : <a href={routeHref(key)}>{serviceName(key)}</a>}: </>
      )}
      {text}
      {note && <span className="muted small"> ({note})</span>}
    </>
  );
}

function ChecksTab(props: { health: FeedHealth }) {
  const days = [...props.health.daily].reverse().map((d) => ({
    d,
    items: [
      ...d.routes_needing_review.map((r): Item => ({ key: r, text: "no trips observed (counted as unobserved until checked)" })),
      ...d.flags
        .map((f): Item & { key: string } => ({
          key: f.key,
          text: `trips unobserved went ${f.today > f.previous ? "up" : "down"} from ${pct(f.previous)} to ${pct(f.today)}`,
          note: f.previous_date ? `compared with ${dateLabel(f.previous_date)}` : undefined,
        }))
        .sort((a, b) => compareRouteKeys(a.key, b.key)),
      ...(d.alerts ?? []).flatMap(alertText).map((text): Item => ({ text })),
    ],
  }));
  const withItems = days.filter((x) => x.items.length > 0);
  const quiet = days.length - withItems.length;
  return (
    <Panel
      title="Checks & alerts"
      description={<p>Days when something looked unusual. These are signals to check, not conclusions.</p>}
      info={
        <Explain
          parts={[
            { q: "Sharp changes", a: "A route's unobserved trips moved a lot from the last day with the same kind of service: weekday, Saturday or Sunday." },
            { q: "No trips observed", a: "A route that had none of its trips in the live feed all day." },
            { q: "Route changes", a: "A route joined or left the live feed." },
          ]}
        />
      }
    >
      {withItems.length === 0 ? (
        <p className="empty">Nothing flagged on any day.</p>
      ) : (
        <ul className="day-list">
          {withItems.map(({ d, items }) => (
            <li key={d.service_date}>
              <h3>{dateLabel(d.service_date, true)}</h3>
              <ul>
                {items.map((t) => (
                  <li key={`${t.key} ${t.text}`}>
                    <ItemText item={t} />
                  </li>
                ))}
              </ul>
              {(d.unmatched_trip_ids ?? 0) > 0 && (
                <p className="muted small">
                  {count(d.unmatched_trip_ids)} trips in the live feed weren't in that day's schedule.
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
      {quiet > 0 && withItems.length > 0 && <p className="muted small">Nothing flagged on the other {quiet} days.</p>}
    </Panel>
  );
}

function AccuracyTab(props: { health: FeedHealth; query: Query; setQuery: (q: Query) => void }) {
  const { health, query, setQuery } = props;
  const checked = health.daily.filter((d) => (d.accuracy?.leave_one_out.n ?? 0) > 0);
  const view: View = query.view === "table" ? "table" : "chart";
  const latest = checked.at(-1);
  const day = checked.find((d) => d.service_date === query.date) ?? latest;
  if (!day?.accuracy) return <p className="empty">No accuracy checks yet.</p>;
  const acc = day.accuracy;
  const rows = [
    { id: "loo", name: "Hidden report: hide one GPS report, then estimate when the vehicle was there", a: acc.leave_one_out },
    { id: "stop", name: 'Stop arrival: our estimated arrival against the vehicle\'s own "stopped here" report', a: acc.stopped_at_events },
  ].filter((r) => r.a && r.a.n > 0);
  const dates = checked.map((d) => d.service_date);
  const series = (pick_: (a: AccuracyStat) => number | undefined, k: "leave_one_out" | "stopped_at_events") =>
    checked.map((d) => pick_(d.accuracy![k]) ?? null);
  return (
    <>
      <ControlBar>
        <div className="control">
          <span className="control-label">Day</span>
          <DayPicker label="Pick a day" dates={dates} value={day.service_date} onPick={(v) => setQuery({ tab: "accuracy", date: v, view })} />
        </div>
        <ViewSwitch value={view} onChange={(v) => setQuery({ tab: "accuracy", date: query.date ?? "", view: v })} />
      </ControlBar>
      <Panel
        title="How accurate are the estimated stop times?"
        description={
          <p>
            Two checks on {dateLabel(day.service_date, true)}. Both compare our estimates with the vehicles' own GPS, so they
            aren't independent field observations.
            <Info>
              <Explain
                parts={[
                  { q: "What can't they show?", a: "GPS that is always off the same way, or a vehicle logged into the wrong trip. No one timed buses at stops." },
                  { q: "Median error", a: "Half the estimates were closer than this." },
                  { q: "90% within", a: "Nine in ten estimates were closer than this." },
                ]}
              />
            </Info>
          </p>
        }
      >
        <DataTable
          rows={rows}
          rowKey={(r) => r.id}
          columns={[
            { label: "Check", render: (r) => r.name },
            { label: "Comparisons", num: true, render: (r) => count(r.a.n) },
            { label: "Median error", num: true, render: (r) => duration(r.a.median_abs_s) },
            { label: "90% within", num: true, render: (r) => duration(r.a.p90_abs_s) },
          ]}
        />
      </Panel>
      <Panel title="Median error by day">
        {view === "chart" ? (
          <LineChart
            dates={dates}
            series={[
              { id: "loo", label: "Hidden report", color: "--series-1", values: series((a) => a.median_abs_s, "leave_one_out") },
              { id: "stop", label: "Stop arrival", color: "--series-2", values: series((a) => a.median_abs_s, "stopped_at_events") },
            ]}
            format={(v) => duration(v)}
            label="Median error of estimated times, by day"
          />
        ) : (
          <DataTable
            rows={[...checked].reverse()}
            rowKey={(d) => d.service_date}
            columns={[
              { label: "Date", render: (d) => dateLabel(d.service_date) },
              { label: "Hidden report: median", num: true, render: (d) => duration(d.accuracy?.leave_one_out.median_abs_s) },
              { label: "Hidden report: 90% within", num: true, render: (d) => duration(d.accuracy?.leave_one_out.p90_abs_s) },
              { label: "Stop arrival: median", num: true, render: (d) => duration(d.accuracy?.stopped_at_events.median_abs_s) },
              { label: "Stop arrival: 90% within", num: true, render: (d) => duration(d.accuracy?.stopped_at_events.p90_abs_s) },
            ]}
          />
        )}
      </Panel>
    </>
  );
}
