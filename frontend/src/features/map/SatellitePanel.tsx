import {
  buildSatelliteLayers,
  isSatelliteLayerActivatable,
  type SatelliteProductCatalog,
} from "./satelliteProducts";

export interface SatelliteComparison {
  product_id: string;
  evidence_state: string;
  sample_size: number;
  summary?: string;
  association: { pearson: number; spearman: number } | null;
  exclusions: { product_id: string; reason: string }[];
  caveat?: string;
}

interface SatelliteProductsProps {
  catalogue: SatelliteProductCatalog | null;
  activeProductId: string | null;
  comparison: SatelliteComparison | null;
  timelineDate: string;
  loading?: boolean;
  error?: string;
  onRetry?: () => void;
  onTimelineDateChange: (date: string) => void;
  onActivate: (productId: string | null) => void;
}

function percent(value: number | null) {
  return value === null ? "—" : `${Math.round(value * 100)}%`;
}

const AVAILABILITY_LABELS: Record<string, string> = {
  satellite_water_extent: "Водная поверхность",
  active_fire_observations: "Активные пожары",
};

function productTitle(type: string) {
  return type === "SATELLITE_ACTIVE_FIRE" ? "Наблюдаемые очаги" : "Водная поверхность";
}

export function SatelliteProducts({
  catalogue,
  activeProductId,
  comparison,
  timelineDate,
  loading = false,
  error = "",
  onRetry,
  onTimelineDateChange,
  onActivate,
}: SatelliteProductsProps) {
  const layers = catalogue ? buildSatelliteLayers(catalogue) : [];
  const availability = catalogue?.layer_availability ?? [];
  const active = layers.find((layer) => layer.product.product_id === activeProductId) ?? null;

  return (
    <section className="satellite-products" aria-labelledby="satellite-products-title">
      <div className="satellite-products__heading">
        <div>
          <span>СПУТНИКОВЫЕ ДАННЫЕ</span>
          <strong id="satellite-products-title">Оперативные продукты</strong>
        </div>
        <b>{layers.length}</b>
      </div>

      <label className="satellite-products__date">
        Дата анализа
        <input
          type="date"
          value={timelineDate}
          onChange={(event) => onTimelineDateChange(event.target.value)}
        />
      </label>

      {!!availability.length && (
        <div className="satellite-products__availability" aria-label="Доступность спутниковых слоёв">
          {availability.map((item) => (
            <div key={item.layer_id} className={`is-${item.state.toLowerCase()}`}>
              <span><i />{AVAILABILITY_LABELS[item.layer_id] ?? item.layer_id}</span>
              <b>{item.state === "AVAILABLE"
                ? `${item.product_count} · ${item.latest_acquisition_datetime ? new Date(item.latest_acquisition_datetime).toLocaleDateString("ru-RU") : "—"}`
                : item.state === "PRELIMINARY"
                  ? `ПРЕДВАРИТЕЛЬНО · ${item.product_count} · ${item.latest_acquisition_datetime ? new Date(item.latest_acquisition_datetime).toLocaleDateString("ru-RU") : "—"}`
                  : "НЕТ ДАННЫХ"}</b>
              {item.state === "PRELIMINARY" && <small>Доступно для просмотра; научная проверка ещё не завершена.</small>}
              {item.state === "BLOCKED" && <small>{item.blockers.join(", ")}</small>}
            </div>
          ))}
        </div>
      )}

      {loading && <p className="satellite-products__notice">Загрузка доступных наблюдений…</p>}
      {error && (
        <div className="satellite-products__notice is-error" role="status">
          <span>{error}</span>
          {onRetry && <button type="button" data-testid="satellite-products-retry" onClick={onRetry}>Повторить</button>}
        </div>
      )}
      {!loading && !error && !layers.length && (
        <p className="satellite-products__notice">Для выбранного объекта проверенных спутниковых продуктов пока нет.</p>
      )}

      <div className="satellite-products__list">
        {layers.map((layer) => {
          const selected = layer.product.product_id === activeProductId;
          const unavailable = !isSatelliteLayerActivatable(layer);
          const preliminary = !layer.product.quality.scientific_validation.startsWith("VALIDATED");
          return (
            <button
              type="button"
              key={layer.id}
              className={selected ? "is-active" : ""}
              disabled={unavailable}
              onClick={() => onActivate(selected ? null : layer.product.product_id)}
              aria-pressed={selected}
              title={unavailable
                ? "Продукт нельзя отобразить: отсутствует пригодный опубликованный артефакт"
                : preliminary
                  ? "Предварительный расчёт: научная валидация ещё не завершена"
                  : layer.scopeNote}
            >
              <span className="satellite-products__row">
                <strong>{productTitle(layer.product.product_type)} · {new Date(layer.date).toLocaleDateString("ru-RU")}</strong>
                <i>{selected ? "НА КАРТЕ" : preliminary ? "ПРЕДПРОСМОТР" : "ПОКАЗАТЬ"}</i>
              </span>
              {layer.product.product_type === "SATELLITE_ACTIVE_FIRE"
                ? <span className="satellite-products__meta">Наблюдение · {layer.product.roles.active_fire_observations?.feature_count ?? 0} очагов</span>
                : <span className="satellite-products__meta">Валидные пиксели {percent(layer.validPixelFraction)} · облачность {layer.cloudPercent ?? "—"}%</span>}
              <small>{layer.scopeNote}</small>
              {preliminary && (
                <small>Предварительный результат алгоритма. Для управленческих решений требуется научная проверка.</small>
              )}
              {!!layer.warnings.length && <small>Ограничения: {layer.warnings.join(", ")}</small>}
            </button>
          );
        })}
      </div>

      {active && (
        <div className="satellite-products__details" data-testid="satellite-product-details">
          <b>{active.product.product_type === "SATELLITE_ACTIVE_FIRE" ? "Наблюдение, не прогноз пожара" : "Площадь поверхности, не объём воды"}</b>
          <span>{active.product.product_type === "SATELLITE_ACTIVE_FIRE"
            ? `${active.product.roles.active_fire_observations?.feature_count ?? 0} очагов`
            : `${active.product.roles.surface_area_observation?.value ?? "—"} ${active.product.roles.surface_area_observation?.unit ?? ""}`}</span>
          <small>
            {active.product.processing.method} · {active.product.processing.method_version ?? "версия не указана"}
          </small>
          <small>
            Источник: {active.product.provenance.provider ?? "—"} / {active.product.provenance.collection ?? "—"}
          </small>
        </div>
      )}

      {active?.product.product_type === "SATELLITE_WATER_MASK" && comparison && (
        <div className="satellite-products__comparison" data-testid="satellite-comparison">
          <strong>Сопоставление с гидрологией</strong>
          <span>{comparison.summary ?? comparison.evidence_state}</span>
          {comparison.association && (
            <span>
              N={comparison.sample_size} · Pearson {comparison.association.pearson.toFixed(2)} · Spearman {comparison.association.spearman.toFixed(2)}
            </span>
          )}
          <small>{comparison.caveat ?? "Корреляция не доказывает причинно-следственную связь."}</small>
        </div>
      )}
    </section>
  );
}
