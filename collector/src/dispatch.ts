import { COMPACT_WORKFLOW, DISPATCH_TIMEOUT_MS, GITHUB_API, TOKEN_WARN_DAYS, USER_AGENT } from "./config";
import type { Clock, Env, FetchFn } from "./env";
import { dispatchStatusKey } from "./keys";

export interface DispatchResult {
  outcome: "dispatched" | "error" | "skipped";
  at: string;
  status?: number;
  error?: string;
  /** From GitHub's `github-authentication-token-expiration` header, when sent. */
  tokenExpires?: string;
  tokenWarning?: string;
}

const DAY_MS = 86_400_000;

/**
 * Starts the GitHub compaction workflow. GitHub's own cron for it has started hours late,
 * while Cloudflare's fires on time. The workflow's backup schedule still covers a failure here.
 * The result is written to R2 (one Class A op a day) so audits can read it.
 */
export async function dispatchCompaction(env: Env, fetchFn: FetchFn, now: Clock): Promise<DispatchResult> {
  const at = new Date(now()).toISOString();
  let result: DispatchResult;
  const token = env.GITHUB_TOKEN;
  if (!token) {
    result = { outcome: "skipped", at, error: "GITHUB_TOKEN secret not set" };
  } else {
    try {
      const res = await fetchFn(`${GITHUB_API}/repos/${env.GITHUB_REPO}/actions/workflows/${COMPACT_WORKFLOW}/dispatches`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": USER_AGENT,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ ref: "main" }),
        signal: AbortSignal.timeout(DISPATCH_TIMEOUT_MS),
      });
      await res.body?.cancel();
      result = res.ok
        ? { outcome: "dispatched", at, status: res.status }
        : { outcome: "error", at, status: res.status, error: `HTTP ${res.status}` };
      const expires = res.headers.get("github-authentication-token-expiration");
      if (expires) {
        result.tokenExpires = expires;
        const left = (Date.parse(expires.replace(" UTC", "Z").replace(" ", "T")) - now()) / DAY_MS;
        if (Number.isFinite(left) && left < TOKEN_WARN_DAYS) {
          result.tokenWarning = `GitHub token expires in ${Math.max(0, Math.floor(left))} days`;
        }
      }
    } catch (e) {
      result = { outcome: "error", at, error: e instanceof Error ? `${e.name}: ${e.message}` : String(e) };
    }
  }
  if (result.error) result.error = result.error.split(token ?? "\u0000").join("<redacted>");
  try {
    await env.BUCKET.put(dispatchStatusKey(env.AGENCY), JSON.stringify(result), {
      httpMetadata: { contentType: "application/json" },
    });
  } catch {
    // The log line still records the outcome.
  }
  return result;
}
