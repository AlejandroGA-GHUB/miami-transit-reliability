import { useEffect, useState } from "react";

const AGENCY = "miami";
const cache = new Map<string, Promise<unknown>>();

/** URL of a site-data file. Relative, so the build works from any path. */
export function dataUrl(file: string): string {
  return `${import.meta.env.BASE_URL}data/${AGENCY}/${file}`;
}

function load<T>(file: string): Promise<T> {
  let p = cache.get(file);
  if (!p) {
    p = fetch(dataUrl(file)).then((r) => {
      if (!r.ok) throw new Error(`${file}: HTTP ${r.status}`);
      return r.json();
    });
    p.catch(() => cache.delete(file)); // let a later visit retry
    cache.set(file, p);
  }
  return p as Promise<T>;
}

export type Loaded<T> = { status: "loading" } | { status: "error"; error: string } | { status: "ok"; data: T };

/** Fetches one site-data JSON file (cached for the session). */
export function useJson<T>(file: string | null): Loaded<T> {
  const [state, setState] = useState<Loaded<T>>({ status: "loading" });
  useEffect(() => {
    if (file === null) return;
    let live = true;
    setState({ status: "loading" });
    load<T>(file).then(
      (data) => live && setState({ status: "ok", data }),
      (e: unknown) => live && setState({ status: "error", error: e instanceof Error ? e.message : String(e) }),
    );
    return () => {
      live = false;
    };
  }, [file]);
  return state;
}
