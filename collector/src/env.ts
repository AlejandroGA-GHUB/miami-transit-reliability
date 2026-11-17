export interface Env {
  BUCKET: R2Bucket;
  AGENCY: string;
  SWIFTLY_BASE_URL: string;
  STATIC_GTFS_URL: string;
  SWIFTLY_API_KEY: string;
}

export type FetchFn = (input: string, init?: RequestInit) => Promise<Response>;
export type Clock = () => number;
