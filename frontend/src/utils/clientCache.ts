/**
 * Lightweight in-memory TTL + in-flight deduplication cache for read-only GET API calls.
 * Eliminates redundant requests when switching pages or mounting multiple widgets that
 * read the same DWH/GraphDB/Weather/Map endpoints.
 */

interface CacheEntry<T> {
  value: T;
  expiresAt: number;
}

const VALUE_CACHE = new Map<string, CacheEntry<unknown>>();
const INFLIGHT = new Map<string, Promise<unknown>>();

export function cachedRequest<T>(
  key: string,
  ttlMs: number,
  fetcher: () => Promise<T>,
): Promise<T> {
  const now = Date.now();
  const hit = VALUE_CACHE.get(key) as CacheEntry<T> | undefined;
  if (hit && hit.expiresAt > now) {
    return Promise.resolve(hit.value);
  }

  const pending = INFLIGHT.get(key) as Promise<T> | undefined;
  if (pending) {
    return pending;
  }

  const promise = fetcher()
    .then((value) => {
      VALUE_CACHE.set(key, { value, expiresAt: Date.now() + ttlMs });
      return value;
    })
    .finally(() => {
      INFLIGHT.delete(key);
    });

  INFLIGHT.set(key, promise);
  return promise;
}

export function invalidateCache(prefix?: string): void {
  if (!prefix) {
    VALUE_CACHE.clear();
    return;
  }
  for (const key of Array.from(VALUE_CACHE.keys())) {
    if (key.startsWith(prefix)) {
      VALUE_CACHE.delete(key);
    }
  }
}
