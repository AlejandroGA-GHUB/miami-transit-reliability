// Renders one metric as a daily line chart or as bars per category, with its table twin. Callers shape their
// data into one of these two forms; this component owns formatting, empty states and the chart/table choice.
import type { ReactNode } from "react";
import { dateLabel } from "../format";
import { aboutParts, aboutText, axisFormat, formatMetric, type MetricDef } from "../metrics";
import type { Thresholds } from "../types";
import { LineChart } from "./LineChart";
import { DataTable, MeterList } from "./ui";
import { Explain, type View } from "./controls";

/** What the figure means in plain sight, with the rest one click away. */
export function MetricDescription(props: { metric: MetricDef; thresholds: Thresholds }) {
  const parts = aboutParts(props.metric, props.thresholds);
  return (
    <>
      <p>{aboutText(props.metric, props.thresholds)}</p>
      {parts.length > 0 && (
        <details className="more">
          <summary>More about this figure</summary>
          <Explain parts={parts} />
        </details>
      )}
    </>
  );
}

/** The same explanation, for a tile's ⓘ. */
export function MetricInfo(props: { metric: MetricDef; thresholds: Thresholds }) {
  return <Explain lead={aboutText(props.metric, props.thresholds)} parts={aboutParts(props.metric, props.thresholds)} />;
}

export interface DailySeries {
  id: string;
  label: string;
  color: string;
  values: (number | null)[];
  /** "312 of 4,880 trips" per date, shown in the table. */
  basis?: (string | null)[];
}

export interface BarRow {
  id: string;
  name: ReactNode;
  /** Plain-text name for the table header and sorting. */
  text: string;
  value: number | null;
  basis?: string | null;
  /** Where the name links to (a route's page). */
  href?: string;
}

export interface BarGroup {
  id: string;
  label: string;
  rows: BarRow[];
}

export type ResultData =
  | { kind: "daily"; dates: string[]; series: DailySeries[] }
  | { kind: "bars"; groups: BarGroup[]; rowHeader: string };

export function MetricResult(props: { metric: MetricDef; data: ResultData; view: View; label: string; yMax?: number }) {
  const { metric, data, view } = props;
  const fmt = (v: number | null | undefined) => formatMetric(metric, v);

  if (data.kind === "daily") {
    const has = data.series.some((s) => s.values.some((v) => v !== null));
    if (data.dates.length === 0 || !has) return <p className="empty">No figures for this selection yet.</p>;
    if (view === "chart") {
      return (
        <LineChart
          dates={data.dates}
          series={data.series}
          format={axisFormat(metric)}
          label={props.label}
          yMax={props.yMax ?? (metric.kind === "rate" && metric.better === "higher" ? 1 : undefined)}
        />
      );
    }
    const rows = data.dates.map((d, i) => ({ d, i })).reverse(); // newest first in tables
    return (
      <DataTable
        caption={props.label}
        rows={rows}
        rowKey={(r) => r.d}
        columns={[
          { label: "Date", render: (r) => dateLabel(r.d) },
          ...data.series.map((s) => ({
            label: s.label,
            num: true,
            render: (r: { i: number }) => (
              <>
                {fmt(s.values[r.i])}
                {s.basis?.[r.i] && <small className="basis">{s.basis[r.i]}</small>}
              </>
            ),
          })),
        ]}
      />
    );
  }

  const groups = data.groups.filter((g) => g.rows.length > 0);
  if (groups.length === 0) return <p className="empty">No figures for this selection yet.</p>;
  if (view === "chart") {
    return (
      <div className={groups.length > 1 ? "multiples" : undefined}>
        {groups.map((g) => (
          <div key={g.id}>
            {groups.length > 1 && <h3 className="multiple-title">{g.label}</h3>}
            <MeterList
              label={`${props.label}${groups.length > 1 ? `, ${g.label}` : ""}`}
              rows={g.rows.map((r) => ({ id: r.id, name: linked(r), value: r.value, figure: fmt(r.value), sub: r.basis ?? undefined }))}
            />
          </div>
        ))}
      </div>
    );
  }
  // Table: one row per category, one column per group.
  const ids: string[] = [];
  const names = new Map<string, ReactNode>();
  for (const g of groups) {
    for (const r of g.rows) {
      if (!names.has(r.id)) {
        ids.push(r.id);
        names.set(r.id, linked(r));
      }
    }
  }
  const cell = new Map(groups.map((g) => [g.id, new Map(g.rows.map((r) => [r.id, r]))]));
  return (
    <DataTable
      caption={props.label}
      rows={ids}
      rowKey={(id) => id}
      columns={[
        { label: data.rowHeader, render: (id) => names.get(id) },
        ...groups.map((g) => ({
          label: groups.length > 1 ? g.label : metricColumn(props.metric),
          num: true,
          render: (id: string) => {
            const r = cell.get(g.id)?.get(id);
            return (
              <>
                {fmt(r?.value)}
                {r?.basis && <small className="basis">{r.basis}</small>}
              </>
            );
          },
        })),
      ]}
    />
  );
}

function linked(r: BarRow): ReactNode {
  return r.href ? <a href={r.href}>{r.name}</a> : r.name;
}

function metricColumn(m: MetricDef): string {
  return m.label;
}
