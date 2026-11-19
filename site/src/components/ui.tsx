import { useState, type ReactNode } from "react";
import type { WindowKey } from "../types";

export function StatTile(props: { label: string; value: string; detail?: ReactNode; badge?: ReactNode }) {
  return (
    <div className="card tile">
      <div className="label">{props.label}</div>
      <div className="value">{props.value}</div>
      {props.detail && <div className="detail">{props.detail}</div>}
      {props.badge}
    </div>
  );
}

/** Status cue: an icon and a label, never color alone. */
export function WarningBadge(props: { children: ReactNode; title?: string }) {
  return (
    <span className="badge" title={props.title}>
      <span aria-hidden="true">⚠</span>
      {props.children}
    </span>
  );
}

export interface Column<T> {
  label: string;
  render: (row: T) => ReactNode;
  num?: boolean;
}

export function DataTable<T>(props: {
  caption?: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  empty?: string;
}) {
  if (props.rows.length === 0) return <p className="empty">{props.empty ?? "Nothing to show."}</p>;
  return (
    <div className="table-scroll">
      <table>
        {props.caption && <caption>{props.caption}</caption>}
        <thead>
          <tr>
            {props.columns.map((c) => (
              <th key={c.label} scope="col" className={c.num ? "num" : undefined}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {props.rows.map((r) => (
            <tr key={props.rowKey(r)}>
              {props.columns.map((c) => (
                <td key={c.label} className={c.num ? "num" : undefined}>
                  {c.render(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A chart with its title, an optional note, and a table view (the accessible twin of every chart). */
export function ChartFigure(props: { title: string; note?: ReactNode; chart: ReactNode; table: ReactNode }) {
  const [showTable, setShowTable] = useState(false);
  return (
    <figure className="chart">
      <figcaption>
        <h3>{props.title}</h3>
        <button type="button" className="toggle" aria-pressed={showTable} onClick={() => setShowTable((v) => !v)}>
          {showTable ? "Show chart" : "Show table"}
        </button>
      </figcaption>
      {props.note && <p className="muted small">{props.note}</p>}
      {showTable ? props.table : props.chart}
    </figure>
  );
}

export const WINDOW_LABEL: Record<WindowKey, string> = { "1d": "Latest day", "7d": "7 days", "30d": "30 days" };

export function WindowPicker(props: { value: WindowKey; onChange: (w: WindowKey) => void }) {
  return (
    <div className="segmented" role="group" aria-label="Time period">
      {(Object.keys(WINDOW_LABEL) as WindowKey[]).map((w) => (
        <button key={w} type="button" aria-pressed={props.value === w} onClick={() => props.onChange(w)}>
          {WINDOW_LABEL[w]}
        </button>
      ))}
    </div>
  );
}

export interface Meter {
  id: string;
  name: ReactNode;
  value: number | null;
  figure: string;
  sub?: string;
}

/** Ranked rows: a name, a bar and a figure. Bar length is relative to the largest value in the list. */
export function MeterList(props: { rows: Meter[]; label: string; empty?: string }) {
  const max = Math.max(0, ...props.rows.map((r) => r.value ?? 0));
  if (props.rows.length === 0) return <p className="empty">{props.empty ?? "Nothing to show."}</p>;
  return (
    <ul className="meters" aria-label={props.label}>
      {props.rows.map((r) => (
        <li key={r.id}>
          <span className="name">{r.name}</span>
          <span className="bar" aria-hidden="true">
            <span style={{ width: `${max > 0 && r.value !== null ? Math.max((r.value / max) * 100, 1) : 0}%` }} />
          </span>
          <span className="figure">
            {r.figure}
            {r.sub && <small>{r.sub}</small>}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function Loading() {
  return <p className="muted">Loading…</p>;
}

export function LoadError(props: { error: string }) {
  return (
    <div className="notice" role="alert">
      Couldn't load this data ({props.error}). Try reloading the page.
    </div>
  );
}
