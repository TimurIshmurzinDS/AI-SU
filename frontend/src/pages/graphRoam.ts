/**
 * ECharts GraphView limits roam to the bounding box of rendered nodes. A small
 * ego network therefore leaves most of the visible canvas inert. Override only
 * that hit-area check; ECharts still handles node dragging, pan and zoom itself.
 * This uses GraphView internals and is isolated here for version upgrades.
 */
export function enableFullCanvasGraphRoam(chart: any): boolean {
  const series = chart.getModel?.()?.getSeriesByIndex?.(0);
  const controller = series && chart.getViewOfSeriesModel?.(series)?._controller;
  if (typeof controller?.setPointerChecker !== "function") return false;
  controller.setPointerChecker((_event: unknown, x: number, y: number) =>
    Number.isFinite(x) && Number.isFinite(y)
    && x >= 0 && y >= 0 && x <= chart.getWidth() && y <= chart.getHeight()
  );
  return true;
}

/** ECharts moves one node and redraws its edges live; persist only at dragend. */
export function attachNodeDragPersistence(
  chart: any, onDragEnd: (id: string, position: { x: number; y: number }) => void,
): () => void {
  const series = chart.getModel?.()?.getSeriesByIndex?.(0);
  const graph = series?.getGraph?.();
  if (!graph) return () => {};
  const cleanup: Array<() => void> = [];
  graph.eachNode((node: any) => {
    const el = node.getGraphicEl?.();
    if (!el || typeof node.id !== "string") return;
    let origin = node.getLayout()?.slice();
    const onStart = () => {
      origin = node.getLayout()?.slice();
    };
    const onEnd = () => {
      const current = node.getLayout?.();
      if (current && origin && Math.hypot(current[0] - origin[0], current[1] - origin[1]) >= 3) {
        onDragEnd(node.id, { x: current[0], y: current[1] });
      }
    };
    el.on("dragstart", onStart);
    el.on("dragend", onEnd);
    cleanup.push(() => {
      el.off("dragstart", onStart);
      el.off("dragend", onEnd);
    });
  });
  return () => cleanup.forEach((dispose) => dispose());
}
