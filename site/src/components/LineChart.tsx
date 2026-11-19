import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { shortDate } from "../format";

export interface Series {
  id: string;
  label: string;
  color: string; // a CSS custom property name, e.g. "--series-1"
  values: (number | null)[];
}

const HEIGHT = 220;
const M = { top: 12, right: 96, bottom: 28, left: 48 };
const DOT_LIMIT = 45; // draw a dot at every point up to this many dates; past it only at the ends

/** Rounds a maximum up to 1, 2, 2.5 or 5 times a power of ten. */
export function niceMax(v: number): number {
  if (!(v > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  return ([1, 2, 2.5, 5, 10].find((m) => m * p >= v) ?? 10) * p;
}

function useWidth(fallback: number) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([entry]) => entry && setWidth(Math.max(280, Math.floor(entry.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

/**
 * Daily line chart: one shared y axis starting at zero, 2px lines broken where a day has no value, a
 * crosshair tooltip that lists every series (pointer or arrow keys), a legend for 2+ series, and direct
 * end labels when they don't collide.
 */
export function LineChart(props: {
  dates: string[];
  series: Series[];
  format: (v: number) => string;
  label: string;
  yMax?: number;
}) {
  const [ref, width] = useWidth(640);
  const [hover, setHover] = useState<number | null>(null);
  const { dates, series, format } = props;
  const all = series.flatMap((s) => s.values.filter((v): v is number => v !== null));
  const yMax = props.yMax ?? niceMax(Math.max(0, ...all));
  const plotW = width - M.left - M.right;
  const plotH = HEIGHT - M.top - M.bottom;
  const x = (i: number) => M.left + (dates.length === 1 ? plotW / 2 : (i / (dates.length - 1)) * plotW);
  const y = (v: number) => M.top + plotH - (v / yMax) * plotH;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * yMax);
  const labelEvery = Math.max(1, Math.ceil(dates.length / Math.max(2, Math.floor(plotW / 70))));

  const paths = series.map((s) => {
    let d = "";
    let pen = false;
    s.values.forEach((v, i) => {
      if (v === null) {
        pen = false;
        return;
      }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  });

  // Direct end labels at each series' last value, dropped when two would sit within 16px.
  const ends = series
    .map((s) => {
      const i = s.values.findLastIndex((v) => v !== null);
      const v = i >= 0 ? s.values[i] : null;
      return v === null || v === undefined ? null : { s, i, v, py: y(v) };
    })
    .filter((e): e is NonNullable<typeof e> => e !== null)
    .sort((a, b) => a.py - b.py);
  const endsFit = ends.every((e, k) => k === 0 || e.py - (ends[k - 1]?.py ?? 0) >= 16);

  const indexAt = (clientX: number, rect: DOMRect) => {
    if (dates.length === 1) return 0;
    const px = ((clientX - rect.left) / rect.width) * width;
    return Math.min(dates.length - 1, Math.max(0, Math.round(((px - M.left) / plotW) * (dates.length - 1))));
  };
  const onMove = (e: PointerEvent<SVGRectElement>) => {
    const svg = e.currentTarget.ownerSVGElement;
    if (svg) setHover(indexAt(e.clientX, svg.getBoundingClientRect()));
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const step = e.key === "ArrowLeft" ? -1 : 1;
    setHover((h) => Math.min(dates.length - 1, Math.max(0, (h ?? dates.length - 1) + (h === null ? 0 : step))));
  };
  const tipLeft = hover === null ? 0 : Math.min(Math.max(x(hover) + 12, 0), width - 170);

  return (
    <div>
      {series.length > 1 && (
        <ul className="legend">
          {series.map((s) => (
            <li key={s.id}>
              <span className="key-line" style={{ background: `var(${s.color})` }} aria-hidden="true" />
              {s.label}
            </li>
          ))}
        </ul>
      )}
      <div
        className="plot"
        ref={ref}
        tabIndex={0}
        role="group"
        aria-label={`${props.label}. Use the left and right arrow keys to read each day, or show the table.`}
        onKeyDown={onKey}
        onFocus={() => setHover((h) => h ?? dates.length - 1)}
        onBlur={() => setHover(null)}
      >
        <svg width={width} height={HEIGHT} role="img" aria-label={props.label}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={M.left} x2={M.left + plotW} y1={y(t)} y2={y(t)} stroke={t === 0 ? "var(--axis)" : "var(--grid)"} strokeWidth={1} />
              <text className="axis-text" x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end">
                {format(t)}
              </text>
            </g>
          ))}
          {dates.map((d, i) =>
            i % labelEvery === 0 || i === dates.length - 1 ? (
              <text key={d} className="axis-text" x={x(i)} y={HEIGHT - 8} textAnchor="middle">
                {shortDate(d)}
              </text>
            ) : null,
          )}
          {hover !== null && (
            <line x1={x(hover)} x2={x(hover)} y1={M.top} y2={M.top + plotH} stroke="var(--axis)" strokeWidth={1} />
          )}
          {series.map((s, k) => (
            <g key={s.id}>
              <path d={paths[k]} fill="none" stroke={`var(${s.color})`} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
              {s.values.map((v, i) =>
                v !== null && (dates.length <= DOT_LIMIT || i === dates.length - 1 || i === hover) ? (
                  <circle key={i} cx={x(i)} cy={y(v)} r={4} fill={`var(${s.color})`} stroke="var(--surface)" strokeWidth={2} />
                ) : null,
              )}
            </g>
          ))}
          {endsFit &&
            ends.map((e) => (
              <text key={e.s.id} className="end-label" x={x(e.i) + 10} y={e.py} dy="0.32em">
                {series.length > 1 ? `${e.s.label} ${format(e.v)}` : format(e.v)}
              </text>
            ))}
          <rect
            x={M.left - 8}
            y={M.top}
            width={plotW + 16}
            height={plotH}
            fill="transparent"
            onPointerMove={onMove}
            onPointerLeave={() => setHover(null)}
          />
        </svg>
        {hover !== null && dates[hover] !== undefined && (
          <div className="tooltip" style={{ left: tipLeft }} role="status">
            <div className="date">{shortDate(dates[hover])}</div>
            {series.map((s) => {
              const v = s.values[hover];
              return (
                <div className="row" key={s.id}>
                  <span className="key-line" style={{ background: `var(${s.color})` }} aria-hidden="true" />
                  <strong>{v === null || v === undefined ? "no data" : format(v)}</strong>
                  <span>{s.label}</span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
