export interface FeedConfig {
  /** Short name used in R2 keys. */
  name: string;
  /** Path segment after `{base}/{agency}/`. */
  path: string;
  /** Fetch when (UTC minute since epoch) % everyMinutes === 0. */
  everyMinutes: number;
  /** Larger responses are rejected rather than stored (runaway guard). */
  maxBytes: number;
  /**
   * Seconds past the minute of each fetch in a due minute, and from when (UTC ms). The history is kept so the
   * pipeline knows which snapshots were expected on any past date (pipeline agencies.py mirrors it).
   */
  cadence: readonly { fromMs: number; seconds: readonly number[] }[];
  /** Per-attempt time limit for the whole response, body included (default FETCH_TIMEOUT_MS). */
  timeoutMs?: number;
}

/**
 * Vehicles report their position every 10-11 s (measured 2026-11-25: 580 vehicles polled 6 times 10 s apart);
 * fetching once a minute kept one report in six. From this time, positions are fetched at :00, :20 and :40.
 * Midnight Eastern, so Nov 27 is the first service day collected at 20 s throughout.
 */
export const VP_20S_FROM = Date.UTC(2026, 10, 27, 5, 0, 0);

// Measured 2026-11-17: VP ~52 KB, TU ~930-950 KB uncompressed.
export const FEEDS: readonly FeedConfig[] = [
  {
    name: "vehicle-positions",
    path: "gtfs-rt-vehicle-positions",
    everyMinutes: 1,
    maxBytes: 1_000_000,
    cadence: [
      { fromMs: 0, seconds: [0] },
      { fromMs: VP_20S_FROM, seconds: [0, 20, 40] },
    ],
  },
  // Every 5 minutes is enough: cancellations stay in the feed for hours (median 5.5 h on 2026-11-24).
  {
    name: "trip-updates",
    path: "gtfs-rt-trip-updates",
    everyMinutes: 5,
    maxBytes: 4_000_000,
    cadence: [{ fromMs: 0, seconds: [0] }],
    // ~1 MB, and Swiftly sometimes sends it slowly: on 2026-11-27, 4 of 340 fetches got a 200 but the body
    // didn't finish within 10 s on either attempt. Fetched every 5 minutes, so a longer limit costs nothing
    // (same request count) and can't run into the next trip-updates fetch.
    timeoutMs: 20_000,
  },
];

export const TRIP_UPDATES_FEED = "trip-updates";
/** Generic and honest. Deliberately carries no personal details. */
export const USER_AGENT = "transit-reliability-collector/0.1";
export const FETCH_TIMEOUT_MS = 10_000;
/**
 * Swiftly occasionally stalls past the timeout (4 of ~1,300 VP fetches on 2026-11-18). One retry on a
 * timeout, network error or 5xx recovers those; 4xx and size errors are not retried. At 20 s positions that is
 * 48 requests per 15 minutes, 96 if every fetch were retried, against Swiftly's limit of 180.
 */
export const FETCH_ATTEMPTS = 2;
export const STATIC_FETCH_TIMEOUT_MS = 60_000;
export const STATIC_MAX_BYTES = 100_000_000;
/** Swiftly's route list: ~14 KB for Miami (86 routes, measured 2026-11-25). */
export const ROUTE_LIST_TIMEOUT_MS = 15_000;
export const ROUTE_LIST_MAX_BYTES = 1_000_000;

// Must match wrangler.jsonc triggers.
export const CRON_COLLECT = "* * * * *";
export const CRON_BUDGET = "7 * * * *";
/** 09:15 UTC: the static GTFS zip and Swiftly's route list (one request a day). */
export const CRON_STATIC = "15 9 * * *";
/** 13:00 UTC (8 AM EST, 9 AM EDT): yesterday's service day is final (latest 12:15 UTC on the current schedule,
 * after the overnight routes), and the previous UTC day is complete for compaction. */
export const CRON_DISPATCH = "0 13 * * *";

/** Workflow the Worker starts at CRON_DISPATCH; GitHub's own schedule for it runs late by hours. */
export const COMPACT_WORKFLOW = "compact.yml";
export const GITHUB_API = "https://api.github.com";
export const DISPATCH_TIMEOUT_MS = 15_000;
/** Log a warning once the GitHub token has fewer days than this left. */
export const TOKEN_WARN_DAYS = 14;

/**
 * R2 free tier: 10 GB-month of storage. Decimal GB is the smaller reading of "10 GB",
 * so it gives the safer threshold. The whole account shares this allowance, and this is
 * the account's only bucket.
 */
export const R2_FREE_STORAGE_BYTES = 10_000_000_000;

/**
 * Fractions of the free storage allowance (set by the owner 2026-11-25). Projected use with 20 s positions and
 * 60-day raw retention is ~45% after a year, so the warning leaves months to decide; a full pause stops nearly
 * all growth, so 95% can't reach the cap.
 */
export const BUDGET = {
  /** Flag for the owner (the hourly check logs a budget-alert). */
  warn: 0.8,
  /** Stop storing trip updates, the largest feed. */
  pauseTripUpdates: 0.9,
  /** Stop storing anything. */
  pauseAll: 0.95,
} as const;
