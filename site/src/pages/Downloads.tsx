// The tables behind the figures, free to download. The list comes from downloads.json, built with the site data.
import { DayPicker } from "../components/DayPicker";
import { Explain } from "../components/controls";
import { dataUrl } from "../data";
import { dateLabel, fileSize, plural, rangeLabel, REPO_URL, SITE_NAME } from "../format";
import type { Query } from "../router";
import type { DownloadFile, Downloads, SiteIndex } from "../types";

const DICTIONARY = `${REPO_URL}/blob/main/docs/data-dictionary.md`;
const LICENSE = "https://creativecommons.org/licenses/by/4.0/";

function DownloadLink(props: { file: DownloadFile; label: string; kind: string; plain?: boolean }) {
  const { file, label, kind } = props;
  return (
    <a className={`download${props.plain ? " plain" : ""}`} href={dataUrl(file.file)} download>
      {label}
      <small>
        {kind}, {fileSize(file.bytes)}
      </small>
    </a>
  );
}

export function DownloadsView(props: { index: SiteIndex; downloads: Downloads; query?: Query; setQuery?: (q: Query) => void }) {
  const { downloads: d, index } = props;
  const dates = d.days.map((x) => x.date);
  const picked = d.days.find((x) => x.date === props.query?.date) ?? d.days.at(-1);
  const range = rangeLabel(d.first_date, d.latest_date);
  const days = plural(dates.length, "day");
  return (
    <>
      <div className="page-head">
        <h1>Downloads</h1>
        <p className="muted">
          The data behind this site, free to use. Updated every morning.
          <br />
          <span className="small">
            {range} ({days})
          </span>
        </p>
      </div>

      <section className="card">
        <h2>Spreadsheets</h2>
        <p className="muted small">Every day so far, in one file each. Open them in Excel or Google Sheets. A second sheet explains every column.</p>
        <div className="download-list">
          <div>
            <h3>Daily figures</h3>
            <p>
              One row per route and day: trips scheduled, observed, canceled and unobserved, and on time, early and late. Each
              day starts with totals.
            </p>
            <div className="download-row">
              <DownloadLink file={d.tables.daily_figures.excel} label="Download daily figures" kind="Excel" />
              <DownloadLink file={d.tables.daily_figures.csv} label="For analysis" kind="CSV" plain />
            </div>
          </div>
          <div>
            <h3>Bunching and gaps</h3>
            <p>
              One row per frequent route, direction and day: the scheduled and observed wait, and how often vehicles came bunched
              or after a long gap.
            </p>
            <div className="download-row">
              <DownloadLink file={d.tables.bunching_and_gaps.excel} label="Download bunching and gaps" kind="Excel" />
              <DownloadLink file={d.tables.bunching_and_gaps.csv} label="For analysis" kind="CSV" plain />
            </div>
          </div>
        </div>
      </section>

      <section className="card">
        <h2>Detailed tables, one day at a time</h2>
        <p className="muted small">
          For analysis in Python, R or DuckDB. Parquet is a compact table format that spreadsheets don't open directly.
        </p>
        {picked && (
          <>
            <div className="control download-day">
              <span className="control-label">Day</span>
              <DayPicker label="Pick a day" dates={dates} value={picked.date} onPick={(v) => props.setQuery?.({ date: v })} />
            </div>
            <div className="download-list">
              <div>
                <h3>Trips</h3>
                <p>Every scheduled trip that day, and whether it was observed, canceled or unobserved.</p>
                {picked.trips && <DownloadLink file={picked.trips} label={`Download trips, ${dateLabel(picked.date)}`} kind="Parquet" />}
              </div>
              <div>
                <h3>Stop times</h3>
                <p>When each observed trip reached each stop. These are estimates from GPS reports.</p>
                {picked.stop_times ? (
                  <DownloadLink file={picked.stop_times} label={`Download stop times, ${dateLabel(picked.date)}`} kind="Parquet" />
                ) : (
                  <p className="empty">Only the last {index.trip_detail_days} days are available.</p>
                )}
              </div>
            </div>
          </>
        )}
      </section>

      <section className="card">
        <h2>Before you use it</h2>
        <Explain
          parts={[
            {
              q: "Unobserved doesn't mean it didn't run",
              a: "The vehicle may have had a broken tracker, or been logged into the wrong trip.",
            },
            {
              q: "Stop times are estimates",
              a: "They were checked against the vehicles' own GPS, not against people timing buses at stops.",
            },
            { q: "Add up counts, not rates", a: "For a rate over several days, add the counts first. Averaging daily rates gives a wrong answer." },
            { q: "Some days are missing vehicles", a: "Rows marked low coverage measure gaps in the live feed more than the service." },
          ]}
        />
        <p className="footnote">
          What every CSV and Parquet column means: <a href={DICTIONARY}>data dictionary</a>. How it's made: <a href="#/methodology">Methodology</a>.
        </p>
      </section>

      <section className="card">
        <h2>License</h2>
        <p>
          <a href={LICENSE}>Creative Commons Attribution 4.0</a>: use, share and adapt it, for any purpose, as long as you give
          credit. For example:
        </p>
        <p className="callout">{SITE_NAME} (miamitransitrecord.com), CC BY 4.0</p>
        <p className="muted small">
          Measured from Miami-Dade's public live feed and schedule, and offered as is. Not affiliated with or endorsed by
          Miami-Dade County, its Department of Transportation and Public Works, or Swiftly. The raw feed isn't included.
        </p>
      </section>
    </>
  );
}
