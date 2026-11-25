import { useState } from "react";
import { LineChart } from "../components/LineChart";
import { ChartFigure, DataTable, MeterList, StatTile, WindowPicker } from "../components/ui";
import { count, dateLabel, MODE_LABEL, pct, rangeLabel } from "../format";
import type { AggregateKey, Overview, SiteIndex, Summary, UnderReview, WindowKey } from "../types";
import { CoverageBadge, judgedDetail, MODE_AGGREGATE, MODE_COLOR, routeMap, routeTitle } from "./common";

const RANKED = 8;

function UnderReviewNotice(props: { review: UnderReview }) {
  const r = props.review;
  const list = r.routes.join(", ");
  return (
    <div className="notice">
      On {dateLabel(r.service_date, true)}, {r.routes.length === 1 ? `route ${list}` : `routes ${list}`} had no trips
      observed at all and {r.routes.length === 1 ? "is" : "are"} under review: the feed may not carry{" "}
      {r.routes.length === 1 ? "it" : "them"}, or the service may not have run. Until checked,{" "}
      {r.routes.length === 1 ? "its" : "their"} {count(r.trips)} trips count as unobserved. Without them, that day's
      unobserved rate was {pct(r.unobserved_rate_without)}.
    </div>
  );
}

export function OverviewView(props: { index: SiteIndex; overview: Overview; initialWindow?: WindowKey }) {
  const { index, overview } = props;
  const [win, setWin] = useState<WindowKey>(props.initialWindow ?? "7d");
  const w = overview.windows[win];
  const routes = routeMap(index);
  const mode = (k: AggregateKey): Summary | undefined => w.modes[k];
  const bus = mode("ALL_BUS");

  const ranked = w.routes
    .filter((r) => r.judged >= overview.rank_min_judged && r.unobserved_rate !== null)
    .sort((a, b) => (b.unobserved_rate ?? 0) - (a.unobserved_rate ?? 0) || a.key.localeCompare(b.key));
  const meter = (r: (typeof ranked)[number]) => ({
    id: r.key,
    name: <a href={`#/routes/${encodeURIComponent(r.key)}`}>{routeTitle(routes.get(r.key), r.key)}</a>,
    value: r.unobserved_rate,
    figure: pct(r.unobserved_rate),
    sub: `${count(r.unobserved)} of ${count(r.judged)}`,
  });
  const worst = ranked.slice(0, RANKED);
  const best = ranked.slice(-RANKED).reverse().filter((r) => !worst.includes(r));

  const dates = overview.daily.map((d) => d.service_date);
  const modeSeries = (Object.keys(MODE_AGGREGATE) as (keyof typeof MODE_AGGREGATE)[]).map((k) => ({
    id: k,
    label: MODE_LABEL[MODE_AGGREGATE[k]],
    color: MODE_COLOR[MODE_AGGREGATE[k]],
    values: overview.daily.map((d) => d.modes[k]?.unobserved_rate ?? null),
  }));
  const otp = overview.daily.map((d) => d.modes.ALL_BUS?.on_time_rate ?? null);

  return (
    <>
      <div className="page-head">
        <h1>Overview</h1>
        <p className="muted">
          Scheduled trips compared with the public real-time feed, {rangeLabel(w.start, w.end)}. Latest service day:{" "}
          {dateLabel(overview.latest_date, true)}.
        </p>
      </div>
      {overview.under_review && <UnderReviewNotice review={overview.under_review} />}
      <div className="filters">
        <WindowPicker value={win} onChange={setWin} />
        <CoverageBadge summary={mode("ALL")} index={index} daysWithData={w.days_with_data} daysExpected={w.days_expected} />
      </div>

      <div className="tiles">
        <StatTile label="Bus trips unobserved" value={pct(bus?.unobserved_rate)} detail={judgedDetail(bus)} />
        <StatTile
          label="Buses on time at timepoints"
          value={pct(bus?.on_time_rate)}
          detail={bus ? `${count(bus.timepoints_judged)} timepoint departures judged` : undefined}
        />
        <StatTile label="Metrorail trips unobserved" value={pct(mode("ALL_RAIL")?.unobserved_rate)} detail={judgedDetail(mode("ALL_RAIL"))} />
        <StatTile label="Metromover trips unobserved" value={pct(mode("ALL_MOVER")?.unobserved_rate)} detail={judgedDetail(mode("ALL_MOVER"))} />
      </div>
      <p className="muted small">
        Unobserved means a scheduled trip that never appeared in the real-time feed and wasn't marked canceled. It
        doesn't prove the trip didn't run: a vehicle with a broken tracker looks the same. Bus trips canceled in the
        feed: {pct(bus?.canceled_rate)} ({count(bus?.canceled)}).
      </p>

      <section className="grid two">
        <div className="card">
          <ChartFigure
            title="Unobserved trips by mode, daily"
            chart={<LineChart dates={dates} series={modeSeries} format={(v) => pct(v, 0)} label="Daily share of trips unobserved, by mode" />}
            table={
              <DataTable
                caption="Daily share of trips unobserved, by mode"
                rows={overview.daily}
                rowKey={(d) => d.service_date}
                columns={[
                  { label: "Date", render: (d) => dateLabel(d.service_date) },
                  ...modeSeries.map((s) => ({
                    label: s.label,
                    num: true,
                    render: (d: Overview["daily"][number]) => pct(d.modes[s.id]?.unobserved_rate),
                  })),
                ]}
              />
            }
          />
        </div>
        <div className="card">
          <ChartFigure
            title="Buses on time at timepoints, daily"
            note={`Departures from ${index.thresholds.on_time_early_s / 60} min early to ${index.thresholds.on_time_late_s / 60} min late, estimated from vehicle positions.`}
            chart={
              <LineChart
                dates={dates}
                series={[{ id: "otp", label: "On time", color: "--series-1", values: otp }]}
                format={(v) => pct(v, 0)}
                yMax={1}
                label="Daily share of bus timepoint departures on time"
              />
            }
            table={
              <DataTable
                caption="Bus timepoint departures, daily"
                rows={overview.daily}
                rowKey={(d) => d.service_date}
                columns={[
                  { label: "Date", render: (d) => dateLabel(d.service_date) },
                  { label: "On time", num: true, render: (d) => pct(d.modes.ALL_BUS?.on_time_rate) },
                  { label: "Early", num: true, render: (d) => pct(d.modes.ALL_BUS?.early_rate) },
                  { label: "Late", num: true, render: (d) => pct(d.modes.ALL_BUS?.late_rate) },
                  { label: "Judged", num: true, render: (d) => count(d.modes.ALL_BUS?.timepoints_judged) },
                ]}
              />
            }
          />
        </div>
      </section>

      <section className="grid two">
        <div className="card">
          <h2>Most trips unobserved</h2>
          <p className="muted small">Routes with at least {overview.rank_min_judged} judged trips in this period.</p>
          <MeterList label="Routes with the highest unobserved rate" rows={worst.map(meter)} empty="No route has enough judged trips yet." />
        </div>
        <div className="card">
          <h2>Fewest trips unobserved</h2>
          <p className="muted small">Same routes, from the lowest rate.</p>
          <MeterList label="Routes with the lowest unobserved rate" rows={best.map(meter)} empty="No other route has enough judged trips yet." />
        </div>
      </section>
      <p>
        <a href="#/routes">All routes</a>
      </p>
    </>
  );
}
