import { useState } from "react";
import { LineChart } from "../components/LineChart";
import { ChartFigure, DataTable, MeterList, StatTile, WarningBadge, WindowPicker } from "../components/ui";
import { count, dateLabel, datesInWindow, delay, directionLabel, duration, localTime, MODE_LABEL, pct } from "../format";
import type { RouteDetail, SiteIndex, WindowKey } from "../types";
import { CoverageBadge, judgedDetail, measuresOnTime } from "./common";

const TRIP_LIST_LIMIT = 200;

export function RouteView(props: { index: SiteIndex; route: RouteDetail; initialWindow?: WindowKey }) {
  const { index, route } = props;
  const [win, setWin] = useState<WindowKey>(props.initialWindow ?? "7d");
  const s = route.windows[win];
  const onTime = measuresOnTime(index, route.route_type);
  const dates = route.daily.map((d) => d.service_date);
  const bandRows = index.time_of_day_bands.map((b) => {
    const t = route.time_of_day.find((x) => x.band === b.band);
    return {
      id: b.band,
      name: b.label,
      value: t?.unobserved_rate ?? null,
      figure: pct(t?.unobserved_rate),
      sub: t ? `${count(t.unobserved)} of ${count(t.judged)}` : "no trips",
    };
  });
  const trips = [...route.unobserved_trips].reverse(); // most recent first
  const title = route.long_name ? `Route ${route.key} · ${route.long_name}` : `Route ${route.key}`;

  if (!route.tracked) {
    return (
      <>
        <h1>{title}</h1>
        <div className="notice">
          The real-time feed doesn't carry this route, so its trips can't be measured. It's listed because it's in the
          county's schedule.
        </div>
      </>
    );
  }

  return (
    <>
      <div className="page-head">
        <p className="small">
          <a href="#/routes">All routes</a>
        </p>
        <h1>{title}</h1>
        <p className="muted">{MODE_LABEL[route.mode]}, according to the real-time feed.</p>
      </div>
      <div className="filters">
        <WindowPicker value={win} onChange={setWin} />
        <CoverageBadge
          summary={s}
          index={index}
          daysWithData={datesInWindow(index.dates, index.latest_date, index.windows[win])}
          daysExpected={index.windows[win]}
        />
      </div>

      <div className="tiles">
        <StatTile label="Trips unobserved" value={pct(s?.unobserved_rate)} detail={judgedDetail(s)} />
        <StatTile label="Trips canceled in the feed" value={pct(s?.canceled_rate)} detail={s ? `${count(s.canceled)} canceled` : undefined} />
        {onTime ? (
          <StatTile
            label="On time at timepoints"
            value={pct(s?.on_time_rate)}
            detail={s ? `${count(s.timepoints_judged)} departures judged · ${pct(s.late_rate, 0)} late, ${pct(s.early_rate, 0)} early` : undefined}
          />
        ) : (
          <StatTile label="On time" value="n/a" detail="Measured by headways for this mode" />
        )}
        <StatTile
          label="Trips judged"
          value={count(s?.judged)}
          detail={s ? `${pct(s.judged_share, 0)} of tracked trips · ${s.days} day${s.days === 1 ? "" : "s"}` : "No data in this period"}
        />
      </div>

      <section className="grid two">
        <div className="card">
          <ChartFigure
            title="Unobserved trips, daily"
            chart={
              <LineChart
                dates={dates}
                series={[{ id: "u", label: "Unobserved", color: "--series-1", values: route.daily.map((d) => d.unobserved_rate) }]}
                format={(v) => pct(v, 0)}
                label={`Route ${route.key}: daily share of trips unobserved`}
              />
            }
            table={
              <DataTable
                caption="Daily trip counts"
                rows={route.daily}
                rowKey={(d) => d.service_date}
                columns={[
                  { label: "Date", render: (d) => dateLabel(d.service_date) },
                  { label: "Scheduled", num: true, render: (d) => count(d.scheduled) },
                  { label: "Judged", num: true, render: (d) => count(d.judged) },
                  { label: "Unobserved", num: true, render: (d) => `${count(d.unobserved)} (${pct(d.unobserved_rate)})` },
                  { label: "Canceled", num: true, render: (d) => count(d.canceled) },
                ]}
              />
            }
          />
        </div>
        {onTime && (
          <div className="card">
            <ChartFigure
              title="On time at timepoints, daily"
              chart={
                <LineChart
                  dates={dates}
                  series={[{ id: "o", label: "On time", color: "--series-1", values: route.daily.map((d) => d.on_time_rate) }]}
                  format={(v) => pct(v, 0)}
                  yMax={1}
                  label={`Route ${route.key}: daily share of timepoint departures on time`}
                />
              }
              table={
                <DataTable
                  caption="Timepoint departures, daily"
                  rows={route.daily}
                  rowKey={(d) => d.service_date}
                  columns={[
                    { label: "Date", render: (d) => dateLabel(d.service_date) },
                    { label: "Judged", num: true, render: (d) => count(d.timepoints_judged) },
                    { label: "On time", num: true, render: (d) => pct(d.on_time_rate) },
                    { label: "Late", num: true, render: (d) => pct(d.late_rate) },
                    { label: "Median delay", num: true, render: (d) => delay(d.median_delay_s) },
                  ]}
                />
              }
            />
          </div>
        )}
      </section>

      <section className="grid two">
        <div className="card">
          <h2>By time of day</h2>
          <p className="muted small">
            Share of judged trips unobserved, by scheduled start, over the last {route.trip_detail_days} day
            {route.trip_detail_days === 1 ? "" : "s"} with data.
          </p>
          <MeterList label="Unobserved rate by time of day" rows={bandRows} />
        </div>
        <div className="card">
          <h2>By direction</h2>
          <DataTable
            rows={route.directions}
            rowKey={(d) => d.direction_id ?? "none"}
            columns={[
              { label: "Direction", render: (d) => directionLabel(d.direction_id) },
              { label: "Judged", num: true, render: (d) => count(d.judged) },
              { label: "Unobserved", num: true, render: (d) => `${count(d.unobserved)} (${pct(d.unobserved_rate)})` },
              { label: "Canceled", num: true, render: (d) => count(d.canceled) },
            ]}
          />
        </div>
      </section>

      {route.headways.length > 0 && (
        <section className="card">
          <h2>Headways</h2>
          <p className="muted small">
            Time between consecutive departures at timepoints. Bunched: under {index.thresholds.bunch_ratio * 100}% of
            the scheduled headway; gap: over {index.thresholds.gap_ratio}×. Excess wait is the extra average wait
            compared with the schedule.
          </p>
          <DataTable
            rows={[...route.headways].reverse()}
            rowKey={(h) => `${h.service_date}-${h.direction_id}`}
            columns={[
              { label: "Date", render: (h) => dateLabel(h.service_date) },
              { label: "Direction", render: (h) => directionLabel(h.direction_id) },
              { label: "Scheduled", num: true, render: (h) => duration(h.scheduled_headway_median_s) },
              { label: "Observed median", num: true, render: (h) => duration(h.observed_headway_median_s) },
              { label: "Headways", num: true, render: (h) => count(h.headways) },
              { label: "Bunched", num: true, render: (h) => pct(h.bunching_rate) },
              { label: "Gaps", num: true, render: (h) => pct(h.gap_rate) },
              { label: "Excess wait", num: true, render: (h) => duration(h.excess_wait_s) },
              { label: "", render: (h) => (h.low_coverage ? <WarningBadge>Low coverage</WarningBadge> : null) },
            ]}
          />
        </section>
      )}

      <section className="card">
        <h2>Unobserved trips</h2>
        <p className="muted small">
          Scheduled trips that never appeared in the real-time feed, last {route.trip_detail_days} day
          {route.trip_detail_days === 1 ? "" : "s"}. "Seen briefly" trips had a few reports, too few to count as observed.
        </p>
        <DataTable
          rows={trips.slice(0, TRIP_LIST_LIMIT)}
          rowKey={(t) => `${t.service_date}-${t.trip_id}`}
          empty="No unobserved trips in this period."
          columns={[
            { label: "Date", render: (t) => dateLabel(t.service_date) },
            { label: "Scheduled start", render: (t) => localTime(t.start_local, t.service_date) },
            { label: "Direction", render: (t) => directionLabel(t.direction_id) },
            { label: "Trip ID", render: (t) => <code>{t.trip_id}</code> },
            { label: "Note", render: (t) => (t.seen_briefly ? "Seen briefly" : "") },
          ]}
        />
        {trips.length > TRIP_LIST_LIMIT && (
          <p className="muted small">
            Showing the latest {TRIP_LIST_LIMIT} of {count(trips.length)}.
          </p>
        )}
      </section>
    </>
  );
}
