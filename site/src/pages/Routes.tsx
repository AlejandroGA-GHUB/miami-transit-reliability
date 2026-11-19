import { useState } from "react";
import { DataTable, WarningBadge, WindowPicker } from "../components/ui";
import { compareRouteKeys, count, MODE_LABEL, pct, rangeLabel } from "../format";
import { routeHref } from "../router";
import type { Overview, SiteIndex, WindowKey } from "../types";
import { measuresOnTime, routeMap } from "./common";

export function RoutesView(props: { index: SiteIndex; overview: Overview; initialWindow?: WindowKey }) {
  const { index, overview } = props;
  const [win, setWin] = useState<WindowKey>(props.initialWindow ?? "7d");
  const w = overview.windows[win];
  const refs = routeMap(index);
  const rows = [...w.routes].sort((a, b) => compareRouteKeys(a.key, b.key));
  const untracked = index.routes.filter((r) => !r.tracked).sort((a, b) => compareRouteKeys(a.key, b.key));
  const min = index.thresholds.min_day_coverage;

  return (
    <>
      <div className="page-head">
        <h1>Routes</h1>
        <p className="muted">
          Every route the real-time feed carries, {rangeLabel(w.start, w.end)} ({w.days_with_data} of {w.days_expected} days
          with data).
        </p>
      </div>
      <div className="filters">
        <WindowPicker value={win} onChange={setWin} />
      </div>
      <div className="card">
        <DataTable
          caption="Unobserved and canceled trips, and bus on-time departures, per route"
          rows={rows}
          rowKey={(r) => r.key}
          columns={[
            { label: "Route", render: (r) => <a href={routeHref(r.key)}>{r.key}</a> },
            { label: "Name", render: (r) => refs.get(r.key)?.long_name ?? "–" },
            { label: "Mode", render: (r) => MODE_LABEL[refs.get(r.key)?.mode ?? "other"] },
            { label: "Trips judged", num: true, render: (r) => count(r.judged) },
            { label: "Unobserved", num: true, render: (r) => pct(r.unobserved_rate) },
            { label: "Canceled", num: true, render: (r) => pct(r.canceled_rate) },
            {
              label: "On time",
              num: true,
              render: (r) => (measuresOnTime(index, refs.get(r.key)?.route_type) ? pct(r.on_time_rate) : "n/a"),
            },
            {
              label: "Coverage",
              render: (r) =>
                r.judged_share !== null && r.judged_share < min ? (
                  <WarningBadge>{pct(r.judged_share, 0)} judged</WarningBadge>
                ) : (
                  pct(r.judged_share, 0)
                ),
            },
          ]}
        />
        <p className="muted small">
          On time applies to buses only; Metrorail and Metromover are measured by headways. "–" means too few trips or
          timepoints to compute a rate.
        </p>
      </div>
      <section className="card">
        <h2>Not in the real-time feed</h2>
        <p className="muted small">
          These routes are in the county's schedule but the real-time feed doesn't carry them (mostly city-run
          trolleys and circulators), so they can't be measured here.
        </p>
        <p>{untracked.map((r) => (r.long_name ? `${r.key} (${r.long_name})` : r.key)).join(", ") || "None."}</p>
      </section>
    </>
  );
}
