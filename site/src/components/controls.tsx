// The controls every view is built from. A view's controls sit in one row above what they change, and every
// option is either selectable or shown disabled with the reason.
import { useId, type ReactNode } from "react";

export interface Option<T extends string> {
  value: T;
  label: string;
  /** Why the option can't be chosen here; the option is shown disabled with this reason. */
  disabled?: string;
}

/** A row of buttons for a few mutually exclusive choices. */
export function Segmented<T extends string>(props: {
  label: string;
  value: T;
  options: Option<T>[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="control">
      <span className="control-label">{props.label}</span>
      <div className="segmented" role="group" aria-label={props.label}>
        {props.options.map((o) => (
          <button
            key={o.value}
            type="button"
            aria-pressed={props.value === o.value}
            disabled={o.disabled !== undefined}
            title={o.disabled}
            onClick={() => props.onChange(o.value)}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/** A labeled dropdown for longer lists; disabled options carry their reason in the label. */
export function Select<T extends string>(props: {
  label: string;
  value: T;
  options: (Option<T> | { group: string; options: Option<T>[] })[];
  onChange: (v: T) => void;
}) {
  const id = useId();
  const render = (o: Option<T>) => (
    <option key={o.value} value={o.value} disabled={o.disabled !== undefined}>
      {o.disabled ? `${o.label} (${o.disabled})` : o.label}
    </option>
  );
  return (
    <div className="control">
      <label className="control-label" htmlFor={id}>
        {props.label}
      </label>
      <select id={id} value={props.value} onChange={(e) => props.onChange(e.target.value as T)}>
        {props.options.map((o) =>
          "group" in o ? (
            <optgroup key={o.group} label={o.group}>
              {o.options.map(render)}
            </optgroup>
          ) : (
            render(o)
          ),
        )}
      </select>
    </div>
  );
}

/** One row of controls above the content they scope. */
export function ControlBar(props: { children: ReactNode }) {
  return <div className="control-bar">{props.children}</div>;
}

/** An ⓘ marker that opens a short explanation. Works without JavaScript state (details/summary). */
export function Info(props: { children: ReactNode; label?: string }) {
  return (
    <details className="info">
      <summary aria-label={props.label ?? "What does this mean?"}>
        <span aria-hidden="true">i</span>
      </summary>
      <div className="info-pop" role="note">
        {props.children}
      </div>
    </details>
  );
}

export interface Tab<T extends string> {
  id: T;
  label: string;
  disabled?: string;
}

/** Tabs whose selection lives in the URL; the panel below shows the selected tab only. */
export function Tabs<T extends string>(props: { label: string; tabs: Tab<T>[]; value: T; onChange: (t: T) => void }) {
  return (
    <div className="tabs" role="tablist" aria-label={props.label}>
      {props.tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          aria-selected={props.value === t.id}
          disabled={t.disabled !== undefined}
          title={t.disabled}
          onClick={() => props.onChange(t.id)}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export type View = "chart" | "table";

/** Chart or table, never both stacked. The table is the accessible twin of every chart. */
export function ViewSwitch(props: { value: View; onChange: (v: View) => void }) {
  return (
    <Segmented
      label="Show as"
      value={props.value}
      options={[
        { value: "chart", label: "Chart" },
        { value: "table", label: "Table" },
      ]}
      onChange={props.onChange}
    />
  );
}

/** A headline figure. When `onSelect` is given the tile is a button that picks what the chart below shows. */
export function Tile(props: {
  label: string;
  value: string;
  detail?: ReactNode;
  info?: ReactNode;
  selected?: boolean;
  disabled?: string;
  onSelect?: () => void;
}) {
  const body = (
    <>
      <span className="label">{props.label}</span>
      <span className="value">{props.disabled ? "n/a" : props.value}</span>
      <span className="detail">{props.disabled ?? props.detail}</span>
    </>
  );
  return (
    <div className={`card tile${props.selected ? " selected" : ""}`}>
      {props.onSelect && !props.disabled ? (
        <button type="button" className="tile-button" aria-pressed={props.selected} onClick={props.onSelect}>
          {body}
        </button>
      ) : (
        <div className="tile-body">{body}</div>
      )}
      {props.info && <Info label={`About ${props.label.toLowerCase()}`}>{props.info}</Info>}
    </div>
  );
}

/** A titled card holding one view. */
export function Panel(props: {
  title: ReactNode;
  info?: ReactNode;
  /** Shown in plain sight under the title: what the figure means. */
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="card panel">
      <div className="panel-head">
        <h2>
          {props.title}
          {props.info && <Info>{props.info}</Info>}
        </h2>
        {props.actions}
      </div>
      {props.description && <div className="panel-about">{props.description}</div>}
      {props.children}
    </section>
  );
}
