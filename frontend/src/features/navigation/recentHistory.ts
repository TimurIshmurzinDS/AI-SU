export interface RecentStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

const allowedRoutes = new Set(['/dashboard', '/data-lake', '/map', '/agents', '/reports', '/analytics', '/automation', '/about']);
const storageKey = (userId: number) => `ai-su:recent:${userId}`;

export function canonicalRoute(path: string, query: string): string | null {
  if (!allowedRoutes.has(path)) return null;
  if (path === '/reports') {
    const report = new URLSearchParams(query).get('report');
    if (report && /^[1-9]\d{0,14}$/.test(report)) return `/reports?report=${report}`;
  }
  return path;
}

function safeRoute(value: unknown): string | null {
  if (typeof value !== 'string' || !value.startsWith('/')) return null;
  try {
    const parsed = new URL(value, 'http://local.invalid');
    if (parsed.origin !== 'http://local.invalid') return null;
    return canonicalRoute(parsed.pathname, parsed.search);
  } catch { return null; }
}

export function readRecent(storage: RecentStorage, userId: number): string[] {
  try {
    const data: unknown = JSON.parse(storage.getItem(storageKey(userId)) || '[]');
    if (!Array.isArray(data)) return [];
    return [...new Set(data.map(safeRoute).filter((route): route is string => route !== null))].slice(0, 8);
  } catch { return []; }
}

export function recordRecent(storage: RecentStorage, userId: number, route: string): void {
  const safe = safeRoute(route);
  if (!safe) return;
  try { storage.setItem(storageKey(userId), JSON.stringify([safe, ...readRecent(storage, userId).filter((item) => item !== safe)].slice(0, 8))); }
  catch { /* Storage can be disabled by the browser. */ }
}

export function clearRecent(storage: RecentStorage, userId: number): void {
  try { storage.removeItem(storageKey(userId)); } catch { /* Storage is optional. */ }
}
