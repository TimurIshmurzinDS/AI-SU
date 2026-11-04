export function TopologyPanel({ relations }: { relations: Record<string, unknown>[] }) {
  if (!relations.length) return <p className="inspector-empty">Подтверждённые связи не найдены.</p>;
  return (
    <div className="topology-list">
      {relations.map((relation, index) => (
        <article key={String(relation.relation_id ?? index)}>
          <b>{relation.relation_type === "DOWNSTREAM_PATH"
            ? "↓ Маршрут стока"
            : relation.direction === "UPSTREAM"
              ? "↑ Выше по течению"
              : relation.direction === "DOWNSTREAM"
                ? "↓ Ниже по течению"
                : "Связано"}</b>
          <span>{String(relation.source_name ?? relation.source_label ?? "Текущий объект")} → {String(relation.target_name ?? relation.target_label ?? "Связанный объект")}</span>
          <small>{String(relation.evidence_type ?? relation.relation_type ?? "—")}</small>
        </article>
      ))}
    </div>
  );
}
