export function ObservationChart({ observations }: { observations: Record<string, unknown>[] }) {
  if (!observations.length) return <p className="inspector-empty">Нет доступных измерений.</p>;
  return (
    <div className="observation-list">
      {observations.map((item, index) => (
        <article key={`${item.parameter}-${item.observed_at}-${index}`}>
          <div><strong>{String(item.value ?? "—")} {String(item.unit ?? "")}</strong><span>{String(item.parameter ?? "Показатель")}</span></div>
          <small>{String(item.station_name ?? "Объект")} · {String(item.observed_at ?? "—")}</small>
          {item.domain === "meteorology_climatology" ? <small>Историческая климатическая статистика · {String(item.statistical_period ?? "Период не указан")} · {String(item.aggregation_period ?? "")}</small> : null}
          {item.source_name ? <small>Источник: {String(item.source_name)}{item.datum ? ` · ${String(item.datum)}` : ""}</small> : null}
          {Array.isArray(item.source_provenance) && item.source_provenance.map((source, sourceIndex) => {
            const evidence = source as Record<string, unknown>;
            return typeof evidence.source_url === "string" && /^https?:\/\//.test(evidence.source_url)
              ? <small key={sourceIndex}><a href={evidence.source_url} target="_blank" rel="noreferrer">Источник значения</a> · {String(evidence.asset_id ?? "")}</small>
              : null;
          })}
          {item.sample_id ? <small>Проба {String(item.sample_id)} · {String(item.method ?? "метод не указан")}</small> : null}
        </article>
      ))}
    </div>
  );
}
