// Picks one published service date from a small month calendar. Dates without data can't be picked.
import { useRef, useState, type KeyboardEvent } from "react";
import { addDays, dateLabel, monthLabel, weekday } from "../format";
import { isDay, PERIOD_LABEL, type Period } from "../period";
import type { DayKey, WindowKey } from "../types";
import { Segmented, type Option } from "./controls";
import { useDismiss, useFit } from "./Popover";

const WEEKDAYS = ["S", "M", "T", "W", "T", "F", "S"];

/** The weeks of a "YYYY-MM" month, Sunday first, with empty cells around it. */
export function monthWeeks(month: string): (string | null)[][] {
  const first = `${month}-01`;
  const cells: (string | null)[] = Array.from({ length: weekday(first) }, () => null);
  for (let d = first; d.startsWith(month); d = addDays(d, 1)) cells.push(d);
  while (cells.length % 7) cells.push(null);
  return Array.from({ length: cells.length / 7 }, (_, i) => cells.slice(i * 7, i * 7 + 7));
}

export function Calendar(props: { dates: string[]; value: string | null; onPick: (d: DayKey) => void }) {
  const { dates } = props;
  const have = new Set(dates);
  const months = [...new Set(dates.map((d) => d.slice(0, 7)))];
  const [month, setMonth] = useState((props.value ?? dates.at(-1) ?? "").slice(0, 7));
  const at = months.indexOf(month);
  const onKey = (e: KeyboardEvent<HTMLTableElement>) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
    const from = (e.target as HTMLElement).dataset.date;
    if (step === undefined || !from) return;
    e.preventDefault();
    e.currentTarget.querySelector<HTMLButtonElement>(`button[data-date="${addDays(from, step)}"]:not(:disabled)`)?.focus();
  };
  return (
    <div className="calendar">
      <div className="calendar-head">
        <button type="button" aria-label="Previous month" disabled={at <= 0} onClick={() => setMonth(months[at - 1] ?? month)}>
          ‹
        </button>
        <strong aria-live="polite">{month ? monthLabel(`${month}-01`) : ""}</strong>
        <button type="button" aria-label="Next month" disabled={at >= months.length - 1} onClick={() => setMonth(months[at + 1] ?? month)}>
          ›
        </button>
      </div>
      <table onKeyDown={onKey}>
        <thead>
          <tr>
            {WEEKDAYS.map((w, i) => (
              <th key={i} scope="col" aria-hidden="true">
                {w}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {month &&
            monthWeeks(month).map((week, i) => (
              <tr key={i}>
                {week.map((d, j) => (
                  <td key={j}>
                    {d && (
                      <button
                        type="button"
                        data-date={d}
                        disabled={!have.has(d)}
                        aria-pressed={d === props.value}
                        aria-label={dateLabel(d, true)}
                        onClick={() => props.onPick(d as DayKey)}
                      >
                        {Number(d.slice(8))}
                      </button>
                    )}
                  </td>
                ))}
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  );
}

export function DayPicker(props: { dates: string[]; value: string | null; onPick: (d: DayKey) => void; label: string }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const close = (refocus: boolean) => {
    setOpen(false);
    if (refocus) button.current?.focus();
  };
  useDismiss(open, root, close);
  const shift = useFit(open, panel);
  return (
    <div className="day-picker" ref={root}>
      <button
        ref={button}
        type="button"
        className={`select-button${props.value ? " chosen" : ""}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <span className="select-value">{props.value ? dateLabel(props.value) : "Pick a day"}</span>
        <span className="chevron" aria-hidden="true" />
      </button>
      {open && (
        <div className="popover" role="dialog" aria-label={props.label} ref={panel} style={{ transform: `translateX(${shift}px)` }}>
          <Calendar
            dates={props.dates}
            value={props.value}
            onPick={(d) => {
              close(true);
              props.onPick(d);
            }}
          />
        </div>
      )}
    </div>
  );
}

/** The period control every page uses: preset windows, then any single day. */
export function PeriodPicker<T extends WindowKey | "all">(props: {
  value: Period;
  presets: readonly T[];
  dates: string[];
  onChange: (p: T | DayKey) => void;
  /** Why a preset can't be used here. */
  unavailable?: (p: T) => string | undefined;
}) {
  return (
    <div className="control">
      <span className="control-label">Period</span>
      <div className="control-row">
        <Segmented
          label="Period"
          hideLabel
          value={props.value as T}
          options={props.presets.map((p): Option<T> => ({ value: p, label: PERIOD_LABEL[p], disabled: props.unavailable?.(p) }))}
          onChange={props.onChange}
        />
        <DayPicker label="Pick a day" dates={props.dates} value={isDay(props.value) ? props.value : null} onPick={props.onChange} />
      </div>
    </div>
  );
}
