export type GraphNode = { id: string; label: string; type: string; kind: string; [key: string]: unknown };
export type GraphEdge = { source: string; target: string; predicate: string; kind: string; label: string };
export type GraphData = { nodes: GraphNode[]; edges: GraphEdge[]; has_more?: boolean; shown_relations?: number; relation_limit?: number };
export type Position = { x: number; y: number };
export type GraphMode = "overview" | "one" | "two";

export function selectGraphNode(mode: GraphMode, focusedId: string | null, clickedId: string) {
  return { mode, focusedId, selectedId: clickedId };
}

export function doubleClickMode(
  current: GraphMode, selectedId: string | null, clickedId: string,
): "overview" | "one" {
  return selectedId === clickedId && current !== "overview" ? "overview" : "one";
}

export function stablePosition(id: string, index: number): Position {
  let hash = 2166136261;
  for (const char of id) hash = Math.imul(hash ^ char.charCodeAt(0), 16777619);
  const angle = ((hash >>> 0) % 360) * Math.PI / 180;
  const ring = 1 + Math.floor(index / 24);
  const radius = 100 * ring + (index % 24) * 2;
  return { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius };
}

export function placeNewNeighbors(
  current: Record<string, Position>, parent: string, ids: string[],
): Record<string, Position> {
  const next = { ...current };
  const center = next[parent] ?? { x: 0, y: 0 };
  const fresh = ids.filter((id) => !next[id] && id !== parent);
  fresh.forEach((id, index) => {
    const angle = (index / Math.max(1, fresh.length)) * 2 * Math.PI;
    next[id] = { x: center.x + Math.cos(angle) * 135, y: center.y + Math.sin(angle) * 135 };
  });
  return next;
}

export function egoNetwork(graph: GraphData, center: string | null, hops: 1 | 2, includeOntology = false): GraphData {
  if (!center) return graph;
  const relevant = (edge: GraphEdge) => edge.kind === "DOMAIN"
    || (includeOntology && (edge.kind === "INSTANCE_OF" || edge.kind === "SUBCLASS_OF"));
  const visible = new Set([center]);
  for (let hop = 0; hop < hops; hop++) {
    const frontier = new Set(visible);
    graph.edges.filter(relevant).forEach((edge) => {
      if (frontier.has(edge.source)) visible.add(edge.target);
      if (frontier.has(edge.target)) visible.add(edge.source);
    });
  }
  const nodes = graph.nodes.filter((node) => visible.has(node.id));
  const edges = graph.edges.filter((edge) =>
    relevant(edge) && visible.has(edge.source) && visible.has(edge.target)
    && (hops === 2 || edge.source === center || edge.target === center)
  );
  return { ...graph, nodes, edges };
}

export function domainPredicates(graph: GraphData): string[] {
  return [...new Set(graph.edges.filter((edge) => edge.kind === "DOMAIN").map((edge) => edge.predicate))].sort();
}
