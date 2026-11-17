import { controlStateKey } from "./keys";

export type BudgetLevel = "ok" | "warn" | "pause-trip-updates" | "pause-all";

export interface ControlState {
  level: BudgetLevel;
  pauseTripUpdates: boolean;
  pauseAll: boolean;
  storageBytes: number | null;
  storageFraction: number | null;
  checkedAt: string | null;
  note?: string;
}

export const DEFAULT_STATE: ControlState = {
  level: "ok",
  pauseTripUpdates: false,
  pauseAll: false,
  storageBytes: null,
  storageFraction: null,
  checkedAt: null,
};

/**
 * Reads the budget state written by the hourly budget check.
 * Missing state means no check has run yet, so nothing is paused.
 * If the state can't be read (R2 error or bad JSON), the largest feed is paused for that minute: an
 * unknown budget is no reason to keep writing it. This never throws, so a failed read can't stop the
 * vehicle-positions snapshot from being collected.
 */
export async function readControlState(bucket: R2Bucket, agency: string): Promise<ControlState> {
  try {
    const obj = await bucket.get(controlStateKey(agency));
    if (!obj) return DEFAULT_STATE;
    const parsed = JSON.parse(await obj.text()) as Partial<ControlState>;
    if (typeof parsed.pauseAll !== "boolean" || typeof parsed.pauseTripUpdates !== "boolean") {
      throw new Error("missing pause flags");
    }
    return { ...DEFAULT_STATE, ...parsed };
  } catch (e) {
    return {
      ...DEFAULT_STATE,
      level: "pause-trip-updates",
      pauseTripUpdates: true,
      note: `control state unavailable: ${String(e)}`,
    };
  }
}
