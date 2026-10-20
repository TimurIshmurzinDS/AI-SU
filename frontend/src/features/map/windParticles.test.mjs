import assert from "node:assert/strict";
import test from "node:test";

import { clipParticle, interpolateVector, shouldAnimateWind } from "./WindParticleLayer.ts";


const field = [
  { lat: 50, lon: 70, u: 2, v: 0, speed: 2, direction_degrees: 270 },
  { lat: 50, lon: 72, u: 4, v: 0, speed: 4, direction_degrees: 270 },
];

test("interpolates the nearest wind samples and clips particles to viewport", () => {
  assert.deepEqual(interpolateVector(field, 50, 71), { u: 3, v: 0, speed: 3 });
  assert.deepEqual(clipParticle({ x: -4, y: 20 }, 300, 200), { x: 300, y: 20 });
  assert.deepEqual(clipParticle({ x: 20, y: 205 }, 300, 200), { x: 20, y: 0 });
});


test("wind animation stops for reduced motion and hidden documents", () => {
  assert.equal(shouldAnimateWind(false, "visible"), true);
  assert.equal(shouldAnimateWind(true, "visible"), false);
  assert.equal(shouldAnimateWind(false, "hidden"), false);
});
