export function ObservationChart({ observations }: { observations: Record<string, unknown>[] }) {
  if (!observations.length) return <p className="inspector-empty">Нет доступных измерений.</p>;
  return (
    <div className="observation-list">
      {observations.map((item, index) => (
        <article key={`${item.parameter}-${item.observed_at}-${index}`}>
          <div><strong>{String(item.value ?? "—")} {String(item.unit ?? "")}</strong><span>{String(item.parameter ?? "Показатель")}</span></div>
          <small>{String(item.station_name ?? "Объект")} · {String(item.observed_at ?? "—")}</small>
          {item.sample_id ? <small>Проба {String(item.sample_id)} · {String(item.method ?? "метод не указан")}</small> : null}
        </article>
      ))}
    </div>
  );
}
