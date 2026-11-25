/** All R2 keys use UTC. */
export function utcDate(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

export function utcTime(ms: number): string {
  return new Date(ms).toISOString().slice(11, 19).replaceAll(":", "");
}

export function rawKey(agency: string, feed: string, scheduledMs: number): string {
  return `raw/${agency}/${feed}/${utcDate(scheduledMs)}/${utcTime(scheduledMs)}.pb`;
}

/** Written instead of the raw object when a fetch fails, so failures are visible in listings. */
export function errorKey(agency: string, feed: string, scheduledMs: number): string {
  return `raw/${agency}/${feed}/${utcDate(scheduledMs)}/${utcTime(scheduledMs)}.err.json`;
}

export function controlStateKey(agency: string): string {
  return `control/${agency}/state.json`;
}

export function usageKey(agency: string, ms: number): string {
  return `control/${agency}/usage/${utcDate(ms)}.json`;
}

export function staticFetchedKey(agency: string, ms: number): string {
  return `gtfs/${agency}/fetched/${utcDate(ms)}T${utcTime(ms)}Z.zip`;
}

/** Swiftly's route list, one snapshot a day (the pipeline picks the newest one fetched before a date is final). */
export function routeListKey(agency: string, ms: number): string {
  return `swiftly/${agency}/routes/${utcDate(ms)}T${utcTime(ms)}Z.json`;
}

export function staticLatestKey(agency: string): string {
  return `gtfs/${agency}/latest.json`;
}

/** Outcome of the latest workflow dispatch, overwritten daily. */
export function dispatchStatusKey(agency: string): string {
  return `control/${agency}/dispatch.json`;
}
