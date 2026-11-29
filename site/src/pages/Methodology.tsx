import { duration, pct } from "../format";
import type { SiteIndex } from "../types";

/** Definitions and thresholds; every number here comes from the pipeline's config via index.json. */
export function MethodologyView(props: { index: SiteIndex }) {
  const th = props.index.thresholds;
  return (
    <>
      <div className="page-head">
        <h1>Methodology</h1>
        <p className="muted">How each number is made, the thresholds behind it, and what it can't tell you.</p>
      </div>

      <section className="card">
        <h2>Data</h2>
        <p>
          A collector saves the county's public real-time feed (GTFS-Realtime, served by Swiftly): vehicle positions
          every 20 seconds (every minute before Nov 27, 2026) and trip updates every 5 minutes. The county's published schedule (GTFS) is archived every day.
          Each service day is compared with the schedule version that was in effect that day.
        </p>
        <p>
          A service day runs from the first scheduled trip until the last, so a trip scheduled at 1:10 AM can belong
          to the previous day. Times are Eastern.
        </p>
      </section>

      <section className="card">
        <h2>Trip statuses</h2>
        <dl className="defs">
          <dt>Observed</dt>
          <dd>
            The real-time feed reported at least {th.min_reports} positions for the trip and the vehicle made progress:
            its stop sequence advanced, or it moved at least {th.min_straight_line_m} m.
          </dd>
          <dt>Canceled</dt>
          <dd>The feed's trip updates marked the trip canceled. Reported separately from unobserved trips.</dd>
          <dt>Unobserved</dt>
          <dd>
            Neither observed nor canceled, while the collector was running. This doesn't prove the trip didn't run: a
            vehicle with a broken tracker, or one reporting under the wrong trip, looks the same.
          </dd>
          <dt>No data</dt>
          <dd>
            The collector captured less than {pct(th.min_trip_collector_coverage, 0)} of the minutes in the trip's
            scheduled span. These trips are left out of every rate rather than counted as unobserved.
          </dd>
          <dt>Not tracked</dt>
          <dd>
            Routes in the schedule that the real-time feed doesn't carry: routes missing from the feed provider's list of
            the routes it serves, and {th.not_in_realtime_feed.length} routes left out by hand (mostly city-run trolleys and
            circulators, some listed by the provider but never reporting). A whole route is in or out, and these are never
            counted as unobserved.
            {th.auto_track_days !== undefined && th.auto_track_min_observed_share !== undefined && (
              <>
                {" "}
                A route left out starts counting by itself once at least {pct(th.auto_track_min_observed_share, 0)} of its
                trips are observed on {th.auto_track_days} days in a row that it runs.
              </>
            )}
          </dd>
        </dl>
        <p>
          <strong>Unobserved rate</strong> = unobserved ÷ judged trips, where judged trips are scheduled trips minus no
          data and not tracked. <strong>Judged share</strong> is how much of the tracked schedule a number speaks for;
          periods under {pct(th.min_day_coverage, 0)} are marked as partial data. Rates over several days are computed
          from the summed counts, never by averaging daily rates.
        </p>
      </section>

      <section className="card">
        <h2>Estimated stop times</h2>
        <p>
          Each observed trip's positions are placed along its route shape. Reports more than {th.off_shape_m} m off the
          shape, moving backward more than GPS jitter, or implying more than {Number(th.max_speed_mps) * 3.6} km/h are
          dropped. A vehicle arrives at a stop when it enters a {th.stop_radius_m} m radius around it and departs when it
          leaves (the last stop counts as reached {th.last_stop_radius_m ?? th.stop_radius_m} m away, because buses often wait in the terminal short of the
          stop), with times interpolated between the two reports on either side. Estimates whose bracketing reports are
          more than {duration(th.max_interp_gap_s)} apart aren't used.
        </p>
      </section>

      <section className="card">
        <h2>On time</h2>
        <p>
          Buses only, at timepoints (the stops the schedule holds buses to), judged by departure; the last stop is
          judged by arrival (arriving early there counts as on time: everyone is getting off) and the first stop is
          skipped (buses reposition at terminals). The feed often switches a bus to its next trip just before it
          reaches the last stop; then that arrival is taken from the same bus's next reports. On time means from{" "}
          {duration(th.on_time_early_s)} early to {duration(th.on_time_late_s)} late. A rate needs at least{" "}
          {th.on_time_min_timepoints_for_rate} stop checks; below that only the counts are shown. A trip is checked at each
          timed stop it passes, not once, so the number of checks differs from the number of observed trips: higher
          on most routes, and at most one per trip on routes whose schedule sets times only at the two ends.
        </p>
        <p>
          This window is a common US convention. Miami-Dade's official on-time definition hasn't been confirmed, so these
          rates shouldn't be compared with the county's published on-time figures.
        </p>
        <p>
          Metrorail and Metromover aren't judged against the timetable: in the feed their trip labels don't follow the
          timetable closely enough. They're measured by unobserved trips and headways instead.
        </p>
      </section>

      <section className="card">
        <h2>Headways</h2>
        <p>
          For routes scheduled every {th.frequent_max_headway_s / 60} minutes or better through the day: the time between
          consecutive departures at timepoints, leaving out each trip's first and last stops. Rail and Metromover cars
          that report separately within {th.coupled_window_s} s are counted as one train. Headways that span a collector
          outage, or sit next to a trip with no usable data, are left out. Bunched: under {th.bunch_ratio * 100}% of the
          scheduled headway. Gap: over {th.gap_ratio}×. Excess wait compares the average wait implied by the observed
          headways (Σh² ÷ 2Σh) with the scheduled one.
        </p>
      </section>

      <section className="card">
        <h2>Accuracy</h2>
        <p>
          Estimated stop times are checked two ways every day: hiding a position report and estimating its time from its
          neighbors, and comparing estimated arrivals with each vehicle's first report of stopping at a stop (only when the
          report before it was still short of the stop, so time spent waiting there isn't counted as error). Results
          are on the Data quality page (Accuracy tab). {props.index.accuracy_source}
        </p>
      </section>

      <section className="card">
        <h2>Known limitations</h2>
        <ul>
          <li>Unobserved is not the same as "didn't run" (see above).</li>
          <li>
            The real-time feed often shows fewer Metromover inner-loop cars than its schedule needs, and the cars that do
            report cover their trips. The feed can't tell a car that didn't run from one that ran without reporting, so
            the inner loop's unobserved rate mostly measures feed coverage. Frequent routes where that happens are flagged
            as low coverage.
          </li>
          <li>
            Metrobus figures include the Coral Gables Trolley (CGABLE), the one city-run route the real-time feed carries:
            about 4% of weekday bus trips. Days it doesn't run but the county's schedule lists it anyway, such as
            Thanksgiving, are left out, each backed by a public source.
          </li>
          <li>Collector outages and feed problems reduce coverage; affected trips are marked "no data".</li>
          <li>Everything here depends on the public feed as published; it may differ from the county's internal data.</li>
        </ul>
      </section>

      <section className="card">
        <h2>Credit</h2>
        <p>
          The unobserved-trip method follows Chi Hack Night's{" "}
          <a href="https://github.com/chihacknight/chn-ghost-buses">Ghost Buses</a> project in Chicago, including choosing
          the schedule version that was in effect on each day.
        </p>
      </section>
    </>
  );
}
