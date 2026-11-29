// A labeled dropdown styled like the rest of the site. Long lists get a search box; options that don't apply are
// shown greyed out with the reason. Follows the listbox pattern: arrows, Home/End, Enter, Escape and typing work.
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import type { Option } from "./controls";
import { useDismiss, useFit } from "./Popover";

export type SelectOptions<T extends string> = (Option<T> | { group: string; options: Option<T>[] })[];

interface Group<T extends string> {
  label: string | null;
  options: Option<T>[];
}

const SEARCH_FROM = 15; // lists this long get a search box

function grouped<T extends string>(options: SelectOptions<T>): Group<T>[] {
  const out: Group<T>[] = [];
  for (const o of options) {
    if ("group" in o) out.push({ label: o.group, options: o.options });
    else if (out.at(-1)?.label === null) out.at(-1)!.options.push(o);
    else out.push({ label: null, options: [o] });
  }
  return out;
}

export function Select<T extends string>(props: {
  label: string;
  value: T | "";
  options: SelectOptions<T>;
  onChange: (v: T) => void;
  /** Shown when nothing is selected. */
  placeholder?: string;
  /** Opens the list right away (tests). */
  defaultOpen?: boolean;
}) {
  const id = useId();
  const [open, setOpen] = useState(props.defaultOpen ?? false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState<T | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const typed = useRef({ text: "", at: 0 });

  const groups = grouped(props.options);
  const all = groups.flatMap((g) => g.options);
  const searchable = all.length >= SEARCH_FROM;
  const q = query.trim().toLowerCase();
  const shown = groups
    .map((g) => ({ ...g, options: g.options.filter((o) => !q || o.label.toLowerCase().includes(q)) }))
    .filter((g) => g.options.length > 0);
  const enabled = shown.flatMap((g) => g.options).filter((o) => o.disabled === undefined);
  const current = all.find((o) => o.value === props.value);
  const focused = enabled.find((o) => o.value === active) ?? enabled.find((o) => o.value === props.value) ?? enabled[0];
  const optionId = (v: T) => `${id}-${v}`;

  const close = (refocus: boolean) => {
    setOpen(false);
    setQuery("");
    setActive(null);
    if (refocus) button.current?.focus();
  };
  useDismiss(open, root, close);
  const shift = useFit(open, panel);

  useEffect(() => {
    if (open) (searchable ? search.current : list.current)?.focus();
  }, [open, searchable]);
  useEffect(() => {
    if (open && focused) document.getElementById(optionId(focused.value))?.scrollIntoView({ block: "nearest" });
  });

  const choose = (o: Option<T> | undefined) => {
    if (!o || o.disabled !== undefined) return;
    close(true);
    if (o.value !== props.value) props.onChange(o.value);
  };
  const move = (to: number) => {
    const next = enabled[Math.min(enabled.length - 1, Math.max(0, to))];
    if (next) setActive(next.value);
  };
  const onKey = (e: KeyboardEvent) => {
    const at = focused ? enabled.indexOf(focused) : -1;
    const inSearch = e.target === search.current;
    if (e.key === "ArrowDown") move(at + 1);
    else if (e.key === "ArrowUp") move(at - 1);
    else if (e.key === "Home" && !inSearch) move(0);
    else if (e.key === "End" && !inSearch) move(enabled.length - 1);
    else if (e.key === "Enter" || (e.key === " " && !inSearch)) choose(focused);
    else if (e.key === "Tab") {
      close(false);
      return;
    } else {
      if (!inSearch && e.key.length === 1) {
        // Typing jumps to the next option that starts with what was typed.
        const now = Date.now();
        typed.current = { text: (now - typed.current.at < 700 ? typed.current.text : "") + e.key.toLowerCase(), at: now };
        const hit = enabled.find((o) => o.label.toLowerCase().startsWith(typed.current.text));
        if (hit) setActive(hit.value);
      }
      return;
    }
    e.preventDefault();
  };

  return (
    <div className="control select" ref={root}>
      <span className="control-label" id={`${id}-label`}>
        {props.label}
      </span>
      <button
        ref={button}
        type="button"
        id={`${id}-button`}
        className="select-button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-labelledby={`${id}-label ${id}-button`}
        onClick={() => (open ? close(false) : setOpen(true))}
        onKeyDown={(e) => {
          if (!open && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
            e.preventDefault();
            setOpen(true);
          }
        }}
      >
        <span className="select-value">{current?.label ?? props.placeholder ?? "Choose…"}</span>
        <span className="chevron" aria-hidden="true" />
      </button>
      {open && (
        <div className="popover select-panel" ref={panel} style={{ transform: `translateX(${shift}px)` }} onKeyDown={onKey}>
          {searchable && (
            <input
              ref={search}
              type="search"
              placeholder="Type to search"
              aria-label={`Search ${props.label.toLowerCase()}`}
              aria-controls={`${id}-list`}
              aria-activedescendant={focused ? optionId(focused.value) : undefined}
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setActive(null);
              }}
            />
          )}
          <ul
            ref={list}
            id={`${id}-list`}
            role="listbox"
            tabIndex={-1}
            aria-labelledby={`${id}-label`}
            aria-activedescendant={focused ? optionId(focused.value) : undefined}
          >
            {shown.map((g) => (
              <li key={g.label ?? ""} role="presentation">
                {g.label !== null && <div className="select-group">{g.label}</div>}
                <ul role="group" aria-label={g.label ?? undefined}>
                  {g.options.map((o) => (
                    <li
                      key={o.value}
                      id={optionId(o.value)}
                      role="option"
                      aria-selected={o.value === props.value}
                      aria-disabled={o.disabled !== undefined || undefined}
                      className={o === focused ? "active" : undefined}
                      onPointerMove={() => o.disabled === undefined && setActive(o.value)}
                      onClick={() => choose(o)}
                    >
                      <span>{o.label}</span>
                      {o.disabled !== undefined && <small>{o.disabled}</small>}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
          {shown.length === 0 && <p className="select-empty">Nothing matches.</p>}
        </div>
      )}
    </div>
  );
}
