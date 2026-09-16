import test from "node:test";
import assert from "node:assert/strict";
import { attachNodeDragPersistence, enableFullCanvasGraphRoam } from "./graphRoam.ts";

test("pan and zoom hit area spans the full canvas, not the small node bounds", () => {
  let checker;
  const series = {};
  const chart = {
    getWidth: () => 1200,
    getHeight: () => 575,
    getModel: () => ({ getSeriesByIndex: () => series }),
    getViewOfSeriesModel: (model) => {
      assert.equal(model, series);
      return { _controller: { setPointerChecker: (fn) => { checker = fn; } } };
    },
  };
  assert.equal(enableFullCanvasGraphRoam(chart), true);
  assert.equal(checker({}, 15, 15), true);
  assert.equal(checker({}, 1180, 550), true);
  assert.equal(checker({}, -1, 300), false);
  assert.equal(checker({}, 1201, 300), false);
});

test("unsupported ECharts internals fail safely", () => {
  assert.equal(enableFullCanvasGraphRoam({ getModel: () => null }), false);
});

test("dragend persists only the grabbed node; neighbors are not mutated", () => {
  const events = new Map();
  const element = {
    on: (name, handler) => events.set(name, handler),
    off: (name, handler) => { if (events.get(name) === handler) events.delete(name); },
  };
  const makeNode = (id, layout, graphic = null) => ({
    id, layout, edges: [], getLayout() { return this.layout; },
    setLayout(next) { this.layout = next; }, getGraphicEl: () => graphic,
  });
  const dragged = makeNode("a", [0, 0], element);
  const neighbor = makeNode("b", [30, 20]);
  const unrelated = makeNode("c", [90, 90]);
  const graph = {
    eachNode: (fn) => [dragged, neighbor, unrelated].forEach(fn),
  };
  const series = { getGraph: () => graph };
  const chart = {
    getModel: () => ({ getSeriesByIndex: () => series }),
  };
  let persisted;
  const cleanup = attachNodeDragPersistence(chart, (id, position) => { persisted = { id, position }; });
  events.get("dragstart")();
  dragged.setLayout([12, 7]); // ECharts updates this node and its edges live.
  assert.deepEqual(neighbor.getLayout(), [30, 20]);
  assert.deepEqual(unrelated.getLayout(), [90, 90]);
  assert.equal(persisted, undefined);
  events.get("dragend")();
  assert.deepEqual(persisted, { id: "a", position: { x: 12, y: 7 } });
  cleanup();
  assert.equal(events.size, 0);
});
