import type { ReactNode } from "react";
import type { WindowKey } from "../types";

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
  /** Present on sortable columns. */
  sortKey?: string;
}

export interface SortState {
  key: string;
  dir: "asc" | "desc";
}

export function DataTable<T>(props: {
  caption?: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  empty?: string;
  /** Sortable headers: the caller sorts the rows; the table shows the state and reports clicks. */
  sort?: SortState;
  onSort?: (key: string) => void;
}) {
  if (props.rows.length === 0) return <p className="empty">{props.empty ?? "Nothing to show."}</p>;
  return (
    <div className="table-scroll">
      <table>
        {props.caption && <caption>{props.caption}</caption>}
        <thead>
          <tr>
            {props.columns.map((c) => {
              const active = c.sortKey !== undefined && props.sort?.key === c.sortKey;
              return (
                <th
                  key={c.label}
                  scope="col"
                  className={c.num ? "num" : undefined}
                  aria-sort={active ? (props.sort?.dir === "asc" ? "ascending" : "descending") : undefined}
                >
                  {c.sortKey !== undefined && props.onSort ? (
                    <button type="button" className="sort" onClick={() => props.onSort?.(c.sortKey!)}>
                      {c.label}
                      <span aria-hidden="true">{active ? (props.sort?.dir === "asc" ? " ▲" : " ▼") : ""}</span>
                    </button>
                  ) : (
                    c.label
                  )}
                </th>
              );
            })}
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

export const WINDOW_LABEL: Record<WindowKey, string> = { "1d": "Latest day", "7d": "7 days", "30d": "30 days" };
export const WINDOW_KEYS: WindowKey[] = ["1d", "7d", "30d"];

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
