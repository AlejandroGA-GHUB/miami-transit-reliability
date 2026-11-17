import { BUDGET, R2_FREE_STORAGE_BYTES } from "./config";
import type { BudgetLevel, ControlState } from "./control";
import { controlStateKey, usageKey } from "./keys";

export interface UsageReport {
  checkedAt: string;
  totalBytes: number;
  totalObjects: number;
  listPages: number;
  fraction: number;
  level: BudgetLevel;
  /** Bytes and objects per top-level prefix pair, e.g. `raw/miami`. */
  byPrefix: Record<string, { bytes: number; objects: number }>;
}

export function levelFor(fraction: number): BudgetLevel {
  if (fraction >= BUDGET.pauseAll) return "pause-all";
  if (fraction >= BUDGET.pauseTripUpdates) return "pause-trip-updates";
  if (fraction >= BUDGET.warn) return "warn";
  return "ok";
}

/**
 * Sums the size of every object in the bucket (the whole bucket counts toward the free tier),
 * then writes the control state the collector reads every minute.
 * Cost: one Class A LIST per 1,000 objects, plus 2 PUTs.
 */
export async function checkBudget(bucket: R2Bucket, agency: string, nowMs: number): Promise<UsageReport> {
  let totalBytes = 0;
  let totalObjects = 0;
  let listPages = 0;
  const byPrefix: UsageReport["byPrefix"] = {};
  let cursor: string | undefined;

  do {
    const page = await bucket.list({ limit: 1000, ...(cursor && { cursor }) });
    listPages++;
    for (const obj of page.objects) {
      totalBytes += obj.size;
      totalObjects++;
      const prefix = obj.key.split("/").slice(0, 2).join("/");
      const entry = (byPrefix[prefix] ??= { bytes: 0, objects: 0 });
      entry.bytes += obj.size;
      entry.objects++;
    }
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor);

  const fraction = totalBytes / R2_FREE_STORAGE_BYTES;
  const level = levelFor(fraction);
  const checkedAt = new Date(nowMs).toISOString();
  const report: UsageReport = { checkedAt, totalBytes, totalObjects, listPages, fraction, level, byPrefix };
  const state: ControlState = {
    level,
    pauseTripUpdates: level === "pause-trip-updates" || level === "pause-all",
    pauseAll: level === "pause-all",
    storageBytes: totalBytes,
    storageFraction: fraction,
    checkedAt,
  };

  const json = { httpMetadata: { contentType: "application/json" } };
  await bucket.put(usageKey(agency, nowMs), JSON.stringify(report), json);
  await bucket.put(controlStateKey(agency), JSON.stringify(state), json);
  return report;
}
