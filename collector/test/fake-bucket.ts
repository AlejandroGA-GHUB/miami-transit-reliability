/** Minimal in-memory stand-in for the parts of R2Bucket the collector uses. */
export interface StoredObject {
  body: Uint8Array;
  customMetadata?: Record<string, string>;
  contentType?: string;
  /** Overrides body length, so tests can simulate huge objects without allocating them. */
  size?: number;
}

export class FakeBucket {
  objects = new Map<string, StoredObject>();
  ops = { put: 0, get: 0, list: 0 };
  failPuts = false;
  failGets = false;

  async put(key: string, value: ArrayBuffer | string, options?: R2PutOptions): Promise<void> {
    this.ops.put++;
    if (this.failPuts) throw new Error("simulated R2 outage");
    const body = typeof value === "string" ? new TextEncoder().encode(value) : new Uint8Array(value);
    const http = options?.httpMetadata as R2HTTPMetadata | undefined;
    this.objects.set(key, { body, customMetadata: options?.customMetadata, contentType: http?.contentType });
  }

  async get(key: string) {
    this.ops.get++;
    if (this.failGets) throw new Error("simulated R2 read outage");
    const obj = this.objects.get(key);
    if (!obj) return null;
    return { text: async () => new TextDecoder().decode(obj.body) };
  }

  async list(options?: { limit?: number; cursor?: string }) {
    this.ops.list++;
    const limit = options?.limit ?? 1000;
    const keys = [...this.objects.keys()].sort();
    const start = options?.cursor ? Number(options.cursor) : 0;
    const slice = keys.slice(start, start + limit);
    const truncated = start + limit < keys.length;
    return {
      objects: slice.map((key) => ({ key, size: this.objects.get(key)!.size ?? this.objects.get(key)!.body.byteLength })),
      truncated,
      cursor: truncated ? String(start + limit) : undefined,
    };
  }

  text(key: string): string | undefined {
    const obj = this.objects.get(key);
    return obj && new TextDecoder().decode(obj.body);
  }

  /** Adds an object of a given size without allocating real content. */
  seed(key: string, size: number): void {
    this.objects.set(key, { body: new Uint8Array(0), size });
  }

  asR2(): R2Bucket {
    return this as unknown as R2Bucket;
  }
}
