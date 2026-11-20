import { SITE_NAME } from "../format";

export function AboutView() {
  return (
    <>
      <div className="page-head">
        <h1>About</h1>
      </div>
      <section className="card">
        <p>
          {SITE_NAME} is an independent daily record of Miami-Dade transit service. Every day it compares the county's
          published schedule with the public real-time feed to show how much scheduled service appears in that feed, how close buses run to the
          timetable, and how evenly frequent routes are spaced.
        </p>
        <p>
          <strong>It is not affiliated with Miami-Dade County, its Department of Transportation and Public Works, or
          Swiftly.</strong>{" "}
          The real-time data is provided "as is", and the numbers here are estimates from that feed, not official
          figures.
        </p>
        <p>
          What this site is: a consistent, open measurement of what the real-time feed shows, with its coverage and
          limits stated next to every number. What it isn't: proof that any particular trip did or didn't run, or a
          replacement for the county's own reporting.
        </p>
        <p className="muted">See the Methodology page for how each figure is made.</p>
      </section>
    </>
  );
}
