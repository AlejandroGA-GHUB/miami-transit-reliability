// The controls every view is built from. A view's controls sit in one row above what they change, and every
// option is either selectable or shown disabled with the reason.
import { useId, useRef, useState, type ReactNode } from "react";
import { useDismiss, useFit } from "./Popover";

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
  /** The label is already shown by the control around it. */
  hideLabel?: boolean;
}) {
  return (
    <div className="control">
      {!props.hideLabel && <span className="control-label">{props.label}</span>}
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

/** One row of controls above the content they scope. */
export function ControlBar(props: { children: ReactNode }) {
  return <div className="control-bar">{props.children}</div>;
}

/** An ⓘ marker that opens a short explanation. One is open at a time: any click outside closes it. */
export function Info(props: { children: ReactNode; label?: string }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLSpanElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLSpanElement>(null);
  const id = useId();
  useDismiss(open, root, (escaped) => {
    setOpen(false);
    if (escaped) button.current?.focus();
  });
  const shift = useFit(open, pop);
  return (
    <span className="info" ref={root}>
      <button
        ref={button}
        type="button"
        aria-label={props.label ?? "What does this mean?"}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        <span aria-hidden="true">i</span>
      </button>
      <span id={id} className="info-pop" role="note" ref={pop} hidden={!open} style={{ transform: `translateX(${shift}px)` }}>
        {props.children}
      </span>
    </span>
  );
}

export interface QA {
  q: string;
  a: string;
}

/** An explanation in small parts: what it means, then one short answer per question. */
export function Explain(props: { lead?: ReactNode; parts?: QA[] }) {
  return (
    <span className="explain">
      {props.lead !== undefined && <span className="explain-lead">{props.lead}</span>}
      {props.parts?.map((p) => (
        <span className="explain-part" key={p.q}>
          <strong>{p.q}</strong>
          <span>{p.a}</span>
        </span>
      ))}
    </span>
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
