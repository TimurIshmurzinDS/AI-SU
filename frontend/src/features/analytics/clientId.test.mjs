import assert from "node:assert/strict";
import test from "node:test";
import { createClientId } from "./clientId.ts";

test("creates a dashboard id when randomUUID is unavailable", () => {
  const id = createClientId({
    crypto: { getRandomValues: (bytes) => bytes.fill(17) },
    now: () => 1_729_555_200_000,
    random: () => 0.25,
  });

  assert.match(id, /^client-[a-z0-9-]+$/);
  assert.ok(id.length >= 24);
});

test("uses the browser UUID implementation when it exists", () => {
  const expected = "123e4567-e89b-12d3-a456-426614174000";

  assert.equal(createClientId({ crypto: { randomUUID: () => expected } }), expected);
});

test("keeps fallback ids unique when browser crypto is absent", () => {
  const options = { crypto: undefined, now: () => 1_729_555_200_000, random: () => 0.25 };

  assert.notEqual(createClientId(options), createClientId(options));
});

