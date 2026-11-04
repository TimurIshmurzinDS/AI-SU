export function toggleBasin(selected: ReadonlySet<string>, basinId: string) {
  const next = new Set(selected);
  if (next.has(basinId)) next.delete(basinId);
  else next.add(basinId);
  return next;
}

export function basinFilterQuery(
  selected: ReadonlySet<string>,
  allBasinIds: readonly string[],
): string | null | undefined {
  if (selected.size === 0) return null;
  if (allBasinIds.every((basinId) => selected.has(basinId))) return undefined;
  return [...selected].sort().join(",");
}
