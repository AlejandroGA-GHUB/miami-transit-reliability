import { REPO_URL, SITE_NAME } from "../format";

export function AboutView() {
  return (
    <>
      <div className="page-head">
        <h1>About</h1>
      </div>
      <section className="card">
        <h2>What it is</h2>
        <p>
          {SITE_NAME} is an independent daily record of Miami-Dade transit. Every day it compares the county's schedule
          with the public live feed, and shows three things: which trips showed up, how close buses ran to their times,
          and how evenly frequent routes came.
        </p>
      </section>
      <section className="card">
        <h2>What it isn't</h2>
        <ul>
          <li>
            <strong>Official.</strong> It is not affiliated with Miami-Dade County, its Department of Transportation and
            Public Works, or Swiftly.
          </li>
          <li>
            <strong>Proof about any one trip.</strong> The figures are estimates from the live feed, which is provided "as
            is".
          </li>
          <li>
            <strong>A replacement for the county's own reporting.</strong> The two measure differently.
          </li>
        </ul>
      </section>
      <section className="card">
        <h2>Learn more</h2>
        <ul>
          <li>
            <a href="#/methodology">Methodology</a>: how each figure is made.
          </li>
          <li>
            <a href="#/quality">Data quality</a>: how complete and accurate the data is.
          </li>
          <li>
            <a href="#/downloads">Downloads</a>: the data, free to use.
          </li>
          <li>
            <a href={REPO_URL}>GitHub</a>: the code behind it all.
          </li>
        </ul>
      </section>
    </>
  );
}
