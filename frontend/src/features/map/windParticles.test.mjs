import assert from "node:assert/strict";
import test from "node:test";

import { WindParticleLayer, clipParticle, interpolateVector, shouldAnimateWind } from "./WindParticleLayer.ts";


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

test("a particle crossing the viewport edge never draws a line across the map", () => {
  const lines = [];
  let from;
  let draw;
  const context = {
    setTransform() {}, fillRect() {}, clearRect() {}, beginPath() {},
    moveTo(x, y) { from = [x, y]; },
    lineTo(x, y) { lines.push([from, [x, y]]); },
    stroke() {},
  };
  const canvas = { style: {}, getContext: () => context, remove() {} };
  const originals = Object.fromEntries(["document", "window", "requestAnimationFrame", "cancelAnimationFrame"]
    .map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]));
  const map = {
    getPanes: () => ({ overlayPane: { append() {} } }),
    on() {}, off() {}, getSize: () => ({ x: 300, y: 200 }),
    containerPointToLayerPoint: () => ({ x: 0, y: 0 }),
    containerPointToLatLng: () => ({ lat: 50, lng: 70 }),
  };
  try {
    Object.defineProperty(globalThis, "document", { configurable: true, value: {
      createElement: () => canvas, addEventListener() {}, removeEventListener() {}, visibilityState: "visible",
    } });
    Object.defineProperty(globalThis, "window", { configurable: true, value: { devicePixelRatio: 1 } });
    globalThis.requestAnimationFrame = (callback) => { draw = callback; return 1; };
    globalThis.cancelAnimationFrame = () => {};
    const layer = new WindParticleLayer(map);
    layer.setField([{ lat: 50, lon: 70, u: 10, v: 0, speed: 10 }]);
    layer.particles = [{ x: 299, y: 100, age: 1 }, { x: 20, y: 100, age: 1 }];
    layer.start();
    draw();
    assert.equal(lines.length, 1, "the exiting particle should be reseeded without a stroke");
    assert.deepEqual(lines[0], [[20, 100], [25.5, 100]]);
    layer.destroy();
  } finally {
    for (const [name, descriptor] of Object.entries(originals)) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  }
});
