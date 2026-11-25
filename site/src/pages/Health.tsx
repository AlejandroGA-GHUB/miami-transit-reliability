import { DataTable, WarningBadge } from "../components/ui";
import { count, dateLabel, duration, pct } from "../format";
import type { AccuracyStat, CollectorFeed, FeedHealth, PipelineAlert, SiteIndex } from "../types";

/** Alerts not already listed (a tracked route with no observations is in routes_needing_review). */
function alertText(a: PipelineAlert): string[] {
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

function accuracyRow(name: string, a: AccuracyStat | undefined) {
  return { name, a };
}

export function HealthView(props: { index: SiteIndex; health: FeedHealth }) {
  const { index, health } = props;
  const days = [...health.daily].reverse();
  // Accuracy from the latest day that has checks (a day with no collected data has none).
  const latest = health.daily.findLast((d) => (d.accuracy?.leave_one_out.n ?? 0) > 0);
  const acc = latest?.accuracy;
  const min = index.thresholds.min_day_coverage;

  return (
    <>
      <div className="page-head">
        <h1>Feed health</h1>
        <p className="muted">
          How complete the data behind each day is. The collector saves vehicle positions every 20 seconds (every
          minute before Nov 27, 2026) and trip updates every 5 minutes; a day's numbers are only as good as what it captured.
        </p>
      </div>
      <div className="card">
        <DataTable
          caption="Per service day: collector runs captured in the day's observation window, and data checks"
          rows={days}
          rowKey={(d) => d.service_date}
          columns={[
            { label: "Date", render: (d) => dateLabel(d.service_date) },
            { label: "Vehicle positions", num: true, render: (d) => feedCell(d.collector?.["vehicle-positions"]) },
            { label: "Trip updates", num: true, render: (d) => feedCell(d.collector?.["trip-updates"]) },
            {
              label: "Failed fetches",
              num: true,
              render: (d) =>
                d.collector ? count(Object.values(d.collector).reduce((n, f) => n + f.failed, 0)) : "–",
            },
            {
              label: "Trips judged",
              num: true,
              render: (d) =>
                d.judged_share !== null && d.judged_share < min ? (
                  <WarningBadge>{pct(d.judged_share)}</WarningBadge>
                ) : (
                  pct(d.judged_share)
                ),
            },
            { label: "Unreadable snapshots", num: true, render: (d) => count(d.decode_failures) },
            { label: "Unknown trip IDs", num: true, render: (d) => count(d.unmatched_trip_ids) },
            {
              label: "Needs review",
              render: (d) =>
                [
                  ...d.routes_needing_review.map((r) => `Route ${r}: no trips observed`),
                  ...d.flags.map((f) => `Route ${f.route_id}: unobserved ${pct(f.previous)} → ${pct(f.today)}`),
                  ...(d.alerts ?? []).flatMap(alertText),
                ].join("; ") || "–",
            },
          ]}
        />
        <p className="muted small">
          "Unknown trip IDs" are trips in the real-time feed that aren't in that day's schedule. "Needs review" lists
          routes with no observed trips, routes whose unobserved rate moved sharply from the last day with the same
          kind of service (weekday, Saturday or Sunday), and changes in which routes the feed carries. All are signals
          to check, not conclusions.
        </p>
      </div>

      {latest && acc && (
        <section className="card">
          <h2>How accurate are the estimated stop times?</h2>
          <p>
            Stop times are estimated from vehicle positions, fetched every 20 seconds (every minute before Nov 27, 2026). Two checks, on{" "}
            {dateLabel(latest.service_date, true)}:
          </p>
          <DataTable
            rows={[
              accuracyRow("Hide one position report, estimate its time from its neighbors", acc.leave_one_out),
              accuracyRow("Estimate arrival at a stop, compared with the vehicle's first report of stopping there", acc.stopped_at_events),
            ].filter((r) => r.a && r.a.n > 0)}
            rowKey={(r) => r.name}
            columns={[
              { label: "Check", render: (r) => r.name },
              { label: "Comparisons", num: true, render: (r) => count(r.a?.n) },
              { label: "Median error", num: true, render: (r) => duration(r.a?.median_abs_s) },
              { label: "90% within", num: true, render: (r) => duration(r.a?.p90_abs_s) },
            ]}
          />
          <p className="muted small">{acc.source}</p>
        </section>
      )}
    </>
  );
}
