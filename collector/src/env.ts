export interface Env {
  BUCKET: R2Bucket;
  AGENCY: string;
  SWIFTLY_BASE_URL: string;
  /** Swiftly's agency-info API (route list). */
  SWIFTLY_INFO_URL: string;
  STATIC_GTFS_URL: string;
  SWIFTLY_API_KEY: string;
  /** owner/name of the repository whose compaction workflow the Worker starts. */
  GITHUB_REPO: string;
  /** Fine-grained token limited to that repository with Actions: read and write. */
  GITHUB_TOKEN?: string;
}

export type FetchFn = (input: string, init?: RequestInit) => Promise<Response>;
export type Clock = () => number;
