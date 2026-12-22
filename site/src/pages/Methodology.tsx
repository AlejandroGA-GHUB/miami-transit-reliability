import { duration, pct, plural } from "../format";
import { clock } from "../metrics";
import type { SiteIndex } from "../types";

/** Definitions and thresholds; every number here comes from the pipeline's config via index.json. */
export function MethodologyView(props: { index: SiteIndex }) {
  const th = props.index.thresholds;
  return (
    <>
      <div className="page-head">
        <h1>Methodology</h1>
        <p className="muted">How each figure is made, and what it can't tell you.</p>
      </div>

      <section className="card">
        <h2>Where the data comes from</h2>
        <dl className="defs">
          <dt>The live feed</dt>
          <dd>
            The county's public real-time feed, served by Swiftly. We save where every vehicle is every 20 seconds (every
            minute before Nov 27, 2026) and which trips are canceled every 5 minutes.
          </dd>
          <dt>The schedule</dt>
          <dd>
            The county's published timetable, saved every day. Each day is compared with the version in effect that day.
          </dd>
          <dt>A service day</dt>
          <dd>
            From the first scheduled trip to the last, so a 1:10 AM trip can belong to the day before. Times are Eastern.
          </dd>
        </dl>
      </section>

      <section className="card">
        <h2>Did the trip run?</h2>
        <p>Every scheduled trip gets one label:</p>
        <dl className="defs">
          <dt>Observed</dt>
          <dd>
            Its vehicle reported in at least {th.min_reports} different minutes and made progress: it moved at least{" "}
            {plural(Number(th.min_stop_sequence_advance), "stop")} or {th.min_straight_line_m} m.
            It may not have run the whole way: a bus seen for only part of its trip counts too.
          </dd>
          <dt>Canceled</dt>
          <dd>
            The feed marked it canceled, and it wasn't seen running. If the feed restored the trip before its scheduled
            start, which often happens overnight, it doesn't count as canceled.
          </dd>
          <dt>Unobserved</dt>
          <dd>
            Neither. It doesn't prove the trip didn't run: a vehicle with a broken tracker, or logged into the wrong trip,
            looks the same.
          </dd>
          <dt>No data</dt>
          <dd>
            We recorded less than {pct(th.min_trip_collector_coverage, 0)} of its scheduled time, so it's left out of every
            rate rather than counted against the service.
          </dd>
          <dt>Not tracked</dt>
          <dd>
            The live feed doesn't carry its route's vehicles, so it's left out: routes missing from the feed provider's list, and{" "}
            {th.not_in_realtime_feed.length} set by hand, mostly city trolleys. A route counts fully or not at all.
            {th.auto_track_days !== undefined && th.auto_track_min_observed_share !== undefined && (
              <>
                {" "}
                One joins by itself once at least {pct(th.auto_track_min_observed_share, 0)} of its trips are observed on{" "}
                {th.auto_track_days} days in a row that it runs.
              </>
            )}
          </dd>
        </dl>
        <p>
          <strong>Unobserved rate</strong> = unobserved trips ÷ judged trips. Judged trips are all scheduled trips except "no
          data" and "not tracked". When under {pct(th.min_day_coverage, 0)} of tracked trips could be judged, the period is
          marked as partial. Rates over several days add up the counts; they never average the daily rates.
        </p>
      </section>

      <section className="card">
        <h2>When did it reach each stop?</h2>
        <p>The feed gives positions, not stop times, so stop times are estimated:</p>
        <ul>
          <li>Each position is placed along the route's path.</li>
          <li>
            Positions over {th.off_shape_m} m off the path, going backward, or faster than{" "}
            {Math.round(Number(th.max_speed_mps) * 3.6)} km/h are dropped as errors.
          </li>
          <li>
            Some buses cross their route on the way to the first stop. Then the stretch where the bus gets farthest along
            the route is used.
          </li>
          <li>
            A vehicle arrives when it comes within {th.stop_radius_m} m of a stop and departs when it leaves. The last stop
            counts from {th.last_stop_radius_m ?? th.stop_radius_m} m, because buses often wait in the terminal short of it.
          </li>
          <li>
            The feed often moves a bus to its next trip just before the last stop. Then the arrival comes from the same
            bus's next reports
            {th.continue_max_short_m !== undefined && (
              <>, as long as it was already within {Number(th.continue_max_short_m)} m</>
            )}
            .
          </li>
          <li>
            The time is worked out between the report before and the report after. If they're over{" "}
            {duration(th.max_interp_gap_s)} apart, it isn't used.
          </li>
        </ul>
      </section>

      <section className="card">
        <h2>Was it on time?</h2>
        <dl className="defs">
          <dt>What counts</dt>
          <dd>
            From {duration(th.on_time_early_s)} early to {duration(th.on_time_late_s)} late. This is a common US rule.
            Miami-Dade's own definition hasn't been confirmed, so don't compare these rates with the county's.
          </dd>
          <dt>Where it's checked</dt>
          <dd>
            Buses only, at timed stops: the stops where the schedule sets a time. One trip is checked several times on most
            routes. Routes with timed stops only at their two ends get one check per trip at most.
          </dd>
          <dt>First and last stop</dt>
          <dd>
            The first isn't checked, because buses wait and move around there before leaving. The last is judged by arrival,
            and early is on time: everyone is getting off.
          </dd>
          <dt>Small numbers</dt>
          <dd>
            A rate needs at least {th.on_time_min_timepoints_for_rate} stop checks. Below that, only the counts are shown.
          </dd>
          <dt>Trains</dt>
          <dd>
            Metrorail and Metromover aren't judged on time, because their trip labels in the feed don't follow the timetable.
            They're measured by unobserved trips and waits instead.
          </dd>
        </dl>
      </section>

      <section className="card">
        <h2>How long was the wait?</h2>
        <dl className="defs">
          <dt>Headway</dt>
          <dd>
            The time between one departure and the next at the same timed stop, leaving out each trip's first and last stops.
          </dd>
          <dt>Frequent routes</dt>
          <dd>
            Headways are measured on routes scheduled every {th.frequent_max_headway_s / 60} minutes or less between{" "}
            {clock(th.frequent_window_start_s)} and {clock(th.frequent_window_end_s)}, with a timed stop between their two
            ends.
          </dd>
          <dt>Bunched</dt>
          <dd>Under {pct(th.bunch_ratio, 0)} of the scheduled headway.</dd>
          <dt>Long gap</dt>
          <dd>Over {th.gap_ratio} times the scheduled headway.</dd>
          <dt>Excess wait</dt>
          <dd>
            The average wait of a rider who shows up at a random moment, minus what the schedule promises. Average wait is
            Σh² ÷ 2Σh, where h is each headway.
          </dd>
          <dt>What's left out</dt>
          <dd>
            Headways across a gap in our recording, or next to a trip with no usable data. Train cars that report within{" "}
            {th.coupled_window_s} seconds of each other count as one train. Days with under{" "}
            {pct(th.headway_min_observed_share, 0)} of trips observed are marked low coverage and left out of rankings.
          </dd>
        </dl>
      </section>

      <section className="card">
        <h2>How accurate is it?</h2>
        <p>
          Estimated stop times are checked two ways every day. One hides a GPS report and estimates when the vehicle was
          there. The other compares estimated arrivals with the vehicle's own "stopped here" reports.{" "}
          {props.index.accuracy_source} Results are on <a href="#/quality?tab=accuracy">Data quality</a>.
        </p>
      </section>

      <section className="card">
        <h2>Known limits</h2>
        <ul>
          <li>
            Unobserved isn't the same as "didn't run", and observed isn't the same as "ran in full".
          </li>
          <li>
            <strong>Metromover inner loop:</strong> the feed often shows fewer cars than scheduled and can't tell a car that
            didn't run from one that didn't report. Its unobserved rate says more about the feed than the service.
          </li>
          <li>
            <strong>Coral Gables Trolley:</strong> the one city-run route in the live feed, counted with Metrobus (about 4% of
            weekday bus trips). The feed often shows fewer trolleys than scheduled and can't tell one that didn't run from
            one that didn't report, so read its unobserved rate with care.
          </li>
          <li>
            <strong>Days a route doesn't run:</strong> when the schedule wrongly lists a route on a holiday, or before a late
            start, those trips are removed, each time with a public source.
          </li>
          <li>Gaps in our recording reduce coverage. Affected trips are marked "no data".</li>
          <li>Everything depends on the public feed, which may differ from the county's internal data.</li>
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
