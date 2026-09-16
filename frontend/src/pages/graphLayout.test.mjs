import test from "node:test";
import assert from "node:assert/strict";
import { domainPredicates, doubleClickMode, egoNetwork, placeNewNeighbors, selectGraphNode, stablePosition } from "./graphLayout.ts";

const graph = {
  nodes: ["moynak", "sharyn", "station", "ili", "unrelated"].map((id) => ({ id, label: id, type: "Entity", kind: "INSTANCE" })),
  edges: [
    { source: "moynak", target: "sharyn", predicate: "locatedOn", label: "locatedOn", kind: "DOMAIN" },
    { source: "station", target: "sharyn", predicate: "locatedOn", label: "locatedOn", kind: "DOMAIN" },
    { source: "sharyn", target: "ili", predicate: "tributaryOf", label: "tributaryOf", kind: "DOMAIN" },
  ],
};

test("fixed initial coordinates stay deterministic after 10 seconds", async () => {
  const before = stablePosition("moynak", 0);
  await new Promise((resolve) => setTimeout(resolve, 10_000));
  assert.deepEqual(stablePosition("moynak", 0), before);
});

test("placing new neighbors preserves dragged positions", () => {
  const dragged = { moynak: { x: 777, y: 333 }, sharyn: { x: 42, y: 7 } };
  const placed = placeNewNeighbors(dragged, "moynak", ["sharyn", "station"]);
  assert.deepEqual(placed.moynak, dragged.moynak);
  assert.deepEqual(placed.sharyn, dragged.sharyn);
  assert.ok(placed.station);
});

test("double click expands and a second double click collapses the same node", () => {
  assert.equal(doubleClickMode("overview", null, "moynak"), "one");
  assert.equal(doubleClickMode("one", "moynak", "moynak"), "overview");
  assert.equal(doubleClickMode("two", "moynak", "moynak"), "overview");
  assert.equal(doubleClickMode("one", "moynak", "sharyn"), "one");
});

test("single-click details preserve the original center in both 1-hop and 2-hop", () => {
  for (const mode of ["one", "two"]) {
    const selection = selectGraphNode(mode, "almaty_region", "river");
    assert.deepEqual(selection, {
      mode, focusedId: "almaty_region", selectedId: "river",
    });
    assert.equal(doubleClickMode(mode, selection.focusedId, "river"), "one");
    assert.equal(doubleClickMode(mode, selection.focusedId, "almaty_region"), "overview");
  }
});

test("one-hop focus hides unrelated and two-hop reveals downstream context", () => {
  const one = egoNetwork(graph, "moynak", 1);
  assert.deepEqual(one.nodes.map((node) => node.id), ["moynak", "sharyn"]);
  assert.equal(one.edges.length, 1);
  const two = egoNetwork(graph, "moynak", 2);
  assert.deepEqual(two.nodes.map((node) => node.id), ["moynak", "sharyn", "station", "ili"]);
  assert.equal(two.edges.length, 3);
  assert.deepEqual(domainPredicates(graph), ["locatedOn", "tributaryOf"]);
});

test("ontology focus shows asserted instance-of and subclass links only in expert mode", () => {
  const ontology = {
    nodes: [
      { id: "plant", label: "Plant", type: "HydropowerPlant", kind: "INSTANCE" },
      { id: "hpp", label: "HydropowerPlant", type: "OntologyClass", kind: "ONTOLOGY_CLASS" },
      { id: "asset", label: "EnergyAsset", type: "OntologyClass", kind: "ONTOLOGY_CLASS" },
      { id: "unrelated", label: "River", type: "OntologyClass", kind: "ONTOLOGY_CLASS" },
    ],
    edges: [
      { source: "plant", target: "hpp", predicate: "rdf:type", kind: "INSTANCE_OF", label: "instanceOf" },
      { source: "hpp", target: "asset", predicate: "rdfs:subClassOf", kind: "SUBCLASS_OF", label: "subClassOf" },
    ],
  };
  assert.deepEqual(egoNetwork(ontology, "hpp", 1).nodes.map((node) => node.id), ["hpp"]);
  const one = egoNetwork(ontology, "hpp", 1, true);
  assert.deepEqual(one.nodes.map((node) => node.id), ["plant", "hpp", "asset"]);
  assert.deepEqual(one.edges.map((edge) => edge.kind), ["INSTANCE_OF", "SUBCLASS_OF"]);
  assert.ok(!one.nodes.some((node) => node.id === "unrelated"));
});
