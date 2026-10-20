import { useEffect, useState } from "react";

import {
  getSatelliteProviderStatus,
  type SatelliteProviderStatusData,
} from "../../api/account";


function statusLabel(status: SatelliteProviderStatusData) {
  if (!status.enabled) return "Провайдер отключён";
  if (status.state === "ASSET_ACCESS_READY") return "Каталог и растры доступны";
  if (status.state === "STAC_REACHABLE") return "Каталог доступен, растры не подтверждены";
  if (status.state === "CONFIGURED") return "Настроен, ожидает проверки";
  return "Ошибка подключения";
}

export function SatelliteProviderStatus() {
  const [status, setStatus] = useState<SatelliteProviderStatusData | null>(null);
  const [dynamicPublication, setDynamicPublication] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    getSatelliteProviderStatus().then((response) => {
      if (!active) return;
      setStatus(response.provider);
      setDynamicPublication(response.dynamic_qgis_publication);
    }).catch((cause) => {
      if (active) setError(cause instanceof Error ? cause.message : String(cause));
    });
    return () => { active = false; };
  }, []);

  if (error) {
    return <div className="satellite-provider is-error" role="status">Спутниковый провайдер: {error}</div>;
  }
  if (!status) {
    return <div className="satellite-provider" role="status">Проверка спутникового провайдера…</div>;
  }

  return (
    <div className="satellite-provider" data-state={status.state}>
      <div className="satellite-provider__head">
        <div>
          <strong>{status.provider || "Спутниковый провайдер"}</strong>
          <span>{statusLabel(status)}</span>
        </div>
        <b>{status.state}</b>
      </div>
      <dl>
        <dt>STAC</dt><dd>{status.stac_reachable ? "доступен" : "недоступен"}</dd>
        <dt>Чтение растра</dt><dd>{status.asset_access_ready ? "готово" : "не подтверждено"}</dd>
        <dt>S3 credentials</dt><dd>{status.credentials_configured ? "настроены" : "не настроены"}</dd>
        <dt>Raster backend</dt><dd>{status.raster_backend || "—"}</dd>
        <dt>Публикация в QGIS</dt><dd>{dynamicPublication ? "динамическая" : "только готовые слои"}</dd>
      </dl>
      {status.last_probe && (
        <small>
          Последняя проверка: {new Date(status.last_probe.checked_at).toLocaleString("ru-RU")}
          {status.last_probe.error_code ? ` · ${status.last_probe.error_code}` : ""}
        </small>
      )}
    </div>
  );
}
