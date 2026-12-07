import type { CatchmentFeature } from "./catchments";
import { contextLabel, contextValue, contextSourcePeriod } from "./contextLabels";

export function CatchmentInspector({ feature, status }: { feature: CatchmentFeature; status: string }) {
  const p = feature.properties;
  const fields = p.source_properties ?? {};
  const labels: Record<string, string> = { HYBAS_ID: "Код подбассейна", NEXT_DOWN: "Следующий участок по стоку", SUB_AREA: "Площадь участка (км²)", UP_AREA: "Площадь выше по стоку (км²)", PFAF_ID: "Код Пфафштеттера" };
  const context = Array.isArray(p.geoai_context) ? p.geoai_context as Record<string, unknown>[] : [];
  return <div className="object-inspector" data-testid="catchment-inspector">
    <h2>HydroBASINS L7 · {p.source_feature_id ?? p.reference_feature_id}</h2>
    <p>Подбассейн Или–Балхаша. Геометрия источника; не станция наблюдений.</p>
    <dl>
      <dt>Идентификатор источника</dt><dd>{p.reference_feature_id}</dd>
      <dt>Состояние публикации</dt><dd>{status === "local_verified_publication" ? "Проверенный локальный архив; хранилище недоступно" : status === "ok" ? "Хранилище данных" : status}</dd>
      {Object.entries(fields).filter(([key]) => ["HYBAS_ID", "NEXT_DOWN", "SUB_AREA", "UP_AREA", "PFAF_ID"].includes(key)).map(([key, value]) =>
        <div key={key}><dt>{labels[key]}</dt><dd>{String(value ?? "—")}</dd></div>)}
    </dl>
    <p>Маршрутизация HydroBASINS — топология справочного набора, а не измеренный расход или доказанная причинная связь.</p>
    {p.geoai_context_projection?.status === "unavailable" && <p>Показатели участка временно недоступны.</p>}
    {p.geoai_context_projection?.truncated && <p role="status">Показано {p.geoai_context_projection.returned_count} из {p.geoai_context_projection.visible_total_count} выбранных показателей; ещё {p.geoai_context_projection.omitted_count} сохранены в хранилище.</p>}
    {context.length > 0 && <section><h3>Контекст GeoAI</h3><p>Для временных рядов показаны выбранные периоды и сводки, указанные у каждого источника. Полная история хранится в DWH и архиве.</p><dl>{context.map((row, index) =>
      <div key={`${String(row.asset_id)}-${String(row.metric)}-${index}`}><dt>{contextLabel(row)}</dt>
        <dd>{contextValue(row)}
          {contextSourcePeriod(row) && <p>{contextSourcePeriod(row)}</p>}
          {typeof row.source_url === "string" && /^https?:\/\//.test(row.source_url) && <> · <a href={row.source_url} target="_blank" rel="noreferrer">Источник</a></>}
          <details><summary>Данные источника</summary><p>{String(row.metric)} · {String(row.value_numeric ?? "—")} {String(row.unit ?? "")}</p><p>SHA256: <code>{String(row.sha256 ?? "—")}</code></p><p>Ресурс: {String(row.asset_id ?? "—")}</p>
            {row.metadata != null && typeof row.metadata === "object" && Array.isArray((row.metadata as Record<string,unknown>).limitations) && <ul>{((row.metadata as Record<string,unknown>).limitations as unknown[]).map((note,i)=><li key={i}>{String(note)}</li>)}</ul>}
          </details>
        </dd></div>)}</dl><p>Площади и высоты — оценки по сетке соответствующего источника; они не заменяют измерения расхода или уровня воды.</p></section>}
    <details><summary>Источник и проверка</summary><dl>
      <dt>Источник</dt><dd>{p.source_name ?? "HydroBASINS"}</dd>
      <dt>Статус</dt><dd>{status}</dd>
      <dt>Метод включения</dt><dd>{p.membership_method ?? "—"}</dd>
      <dt>SHA256 источника</dt><dd><code>{p.source_sha256 ?? "—"}</code></dd>
      <dt>SHA256 границы</dt><dd><code>{p.boundary_sha256 ?? "—"}</code></dd>
    </dl></details>
  </div>;
}
