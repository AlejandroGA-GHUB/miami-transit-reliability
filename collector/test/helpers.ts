import type { Env, FetchFn } from "../src/env";
import { FakeBucket } from "./fake-bucket";

export const SECRET = "test-secret-key-123";
export const GH_TOKEN = "github_pat_test_456";

export function makeEnv(bucket = new FakeBucket()): { env: Env; bucket: FakeBucket } {
  return {
    bucket,
    env: {
      BUCKET: bucket.asR2(),
      AGENCY: "miami",
      SWIFTLY_BASE_URL: "https://api.example.test/real-time",
      SWIFTLY_INFO_URL: "https://api.example.test/info",
      STATIC_GTFS_URL: "https://static.example.test/gtfs.zip",
      SWIFTLY_API_KEY: SECRET,
      GITHUB_REPO: "owner/repo",
      GITHUB_TOKEN: GH_TOKEN,
    },
  };
}

export interface RecordedCall {
  url: string;
  init?: RequestInit;
}

/** A fetch stub that records calls and answers from a handler. */
export function stubFetch(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const calls: RecordedCall[] = [];
  const fn: FetchFn = async (url, init) => {
    calls.push({ url, init });
    return handler(url, init);
  };
  return { fn, calls };
}

export function bytes(n: number, fill = 7): Uint8Array {
  return new Uint8Array(n).fill(fill);
}

/** A clock that advances by `step` ms on every call. */
export function steppingClock(startMs: number, step = 100) {
  let t = startMs - step;
  return () => (t += step);
}

// 2026-11-17T15:00:00Z: minute index divisible by 5.
export const T0 = Date.UTC(2026, 10, 17, 15, 0, 0);
