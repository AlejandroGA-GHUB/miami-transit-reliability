// One-off probe of the Swiftly GTFS-RT feeds: status, latency and payload size.
//
// Usage (from repo root, key read from .env, never printed):
//   node --env-file=.env scripts/probe-feeds.mjs [outDir]
//
// Each run makes 2 requests (budget: 180 per 15 min, shared with the collector).
// If outDir is given, raw responses are saved there. Keep it outside the repo.
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";

const AGENCY = "miami";
const FEEDS = ["gtfs-rt-vehicle-positions", "gtfs-rt-trip-updates"];

const key = process.env.SWIFTLY_API_KEY;
if (!key) {
  console.error("SWIFTLY_API_KEY is not set");
  process.exit(1);
}
const outDir = process.argv[2];

for (const feed of FEEDS) {
  const started = Date.now();
  const res = await fetch(`https://api.goswift.ly/real-time/${AGENCY}/${feed}`, {
    headers: { Authorization: key },
    signal: AbortSignal.timeout(10_000),
  });
  const body = Buffer.from(await res.arrayBuffer());
  console.log(
    JSON.stringify({
      feed,
      status: res.status,
      ms: Date.now() - started,
      bytes: body.length,
      gzipBytes: gzipSync(body).length,
      contentType: res.headers.get("content-type"),
    }),
  );
  if (!res.ok) {
    console.error(body.toString("utf8", 0, 300).replaceAll(key, "<redacted>"));
  } else if (outDir) {
    writeFileSync(join(outDir, `${feed}.pb`), body);
  }
}
