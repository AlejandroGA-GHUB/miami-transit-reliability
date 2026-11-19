import { DataTable, WarningBadge } from "../components/ui";
import { compareRouteKeys, count, dateLabel, directionLabel, duration, MODE_LABEL, pct } from "../format";
import { routeHref } from "../router";
import type { Frequent, SiteIndex } from "../types";
import { routeMap } from "./common";

export function FrequentView(props: { index: SiteIndex; frequent: Frequent }) {
  const { index, frequent } = props;
  const refs = routeMap(index);
  const th = index.thresholds;
  const rows = [...frequent.route_directions].sort(
    (a, b) => compareRouteKeys(a.key, b.key) || (a.direction_id ?? "").localeCompare(b.direction_id ?? ""),
  );
  const latest = (r: (typeof rows)[number]) => r.daily.at(-1);
  const hour = (s: number) => `${((s / 3600 + 11) % 12) + 1} ${s / 3600 < 12 ? "AM" : "PM"}`;

  return (
    <>
      <div className="page-head">
        <h1>Frequent routes</h1>
        <p className="muted">
          Routes scheduled every {th.frequent_max_headway_s / 60} minutes or better between{" "}
          {hour(th.frequent_window_start_s)} and {hour(th.frequent_window_end_s)}. For these, how evenly vehicles are
          spaced matters more than the timetable. Latest service day: {dateLabel(frequent.latest_date, true)}.
        </p>
      </div>
      <div className="card">
        <DataTable
          caption="Bunching and gaps over the last 7 days; headway and excess wait on the latest day"
          rows={rows}
          rowKey={(r) => `${r.key}-${r.direction_id}`}
          empty="No frequent routes in the published data."
          columns={[
            { label: "Route", render: (r) => <a href={routeHref(r.key)}>{r.key}</a> },
            { label: "Name", render: (r) => refs.get(r.key)?.long_name ?? "–" },
            { label: "Mode", render: (r) => MODE_LABEL[r.mode] },
            { label: "Direction", render: (r) => directionLabel(r.direction_id) },
            { label: "Headways (7 days)", num: true, render: (r) => count(r.window_7d.headways) },
            { label: "Bunched", num: true, render: (r) => pct(r.window_7d.bunching_rate) },
            { label: "Gaps", num: true, render: (r) => pct(r.window_7d.gap_rate) },
            { label: "Scheduled headway", num: true, render: (r) => duration(latest(r)?.scheduled_headway_median_s) },
            { label: "Observed median", num: true, render: (r) => duration(latest(r)?.observed_headway_median_s) },
            { label: "Excess wait", num: true, render: (r) => duration(latest(r)?.excess_wait_s) },
            {
              label: "Coverage",
              render: (r) =>
                r.window_7d.low_coverage_days > 0 ? (
                  <WarningBadge title={`Fewer than ${pct(th.headway_min_observed_share, 0)} of trips observed`}>
                    Low on {r.window_7d.low_coverage_days} of {r.window_7d.days} days
                  </WarningBadge>
                ) : (
                  "OK"
                ),
            },
          ]}
        />
      </div>
      <section className="card">
        <h2>How to read this</h2>
        <dl className="defs">
          <dt>Headway</dt>
          <dd>Time between consecutive departures from the same timepoint, same route and direction.</dd>
          <dt>Bunched</dt>
          <dd>A headway under {th.bunch_ratio * 100}% of the scheduled one: two vehicles arriving nearly together.</dd>
          <dt>Gap</dt>
          <dd>A headway over {th.gap_ratio}× the scheduled one.</dd>
          <dt>Excess wait</dt>
          <dd>
            How much longer a rider arriving at a random time waits on average than the schedule implies (from Σh² /
            2Σh). Shown per day; it can't be added up across days.
          </dd>
          <dt>Low coverage</dt>
          <dd>
            Fewer than {pct(th.headway_min_observed_share, 0)} of the scheduled trips were observed, so many gaps may be
            the feed missing vehicles rather than service missing.
          </dd>
        </dl>
      </section>
    </>
  );
}
