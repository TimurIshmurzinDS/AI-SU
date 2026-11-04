import test from 'node:test';
import assert from 'node:assert/strict';
import { canonicalRoute, readRecent, recordRecent } from './recentHistory.ts';

test('keeps only approved routes and numeric report identifiers, discarding queries', () => {
  assert.equal(canonicalRoute('/reports', '?report=42&search=secret'), '/reports?report=42');
  assert.equal(canonicalRoute('/reports', '?report=bad&token=secret'), '/reports');
  assert.equal(canonicalRoute('/analytics', '?query=secret'), '/analytics');
  assert.equal(canonicalRoute('/profile', ''), null);
  assert.equal(canonicalRoute('/login', ''), null);
});

test('history is user-scoped, deduplicated, and capped', () => {
  const values = new Map();
  const storage = { getItem: (key) => values.get(key) ?? null, setItem: (key,value) => values.set(key,value), removeItem: (key) => values.delete(key) };
  for (let i = 1; i <= 10; i++) recordRecent(storage, 1, `/reports?report=${i}`);
  recordRecent(storage, 2, '/map');
  recordRecent(storage, 1, '/reports?report=4');
  assert.equal(readRecent(storage, 1).length, 8);
  assert.equal(readRecent(storage, 1)[0], '/reports?report=4');
  assert.deepEqual(readRecent(storage, 2), ['/map']);
});

test('storage denial is handled without throwing', () => {
  const storage = { getItem() { throw Error('denied'); }, setItem() { throw Error('denied'); }, removeItem() { throw Error('denied'); } };
  assert.deepEqual(readRecent(storage, 1), []);
  assert.doesNotThrow(() => recordRecent(storage, 1, '/map'));
});
