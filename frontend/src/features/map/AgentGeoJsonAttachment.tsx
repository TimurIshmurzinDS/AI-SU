import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { normalizeUiLang, pluralize } from "../../utils/formatters";
import {
  extractAgentGeoJson,
  saveAgentGeoJsonOverlay,
} from "./agentGeoJsonBridge";

interface Props {
  content: unknown;
  title?: string | null;
}

export function AgentGeoJsonAttachment({ content, title }: Props) {
  const { i18n } = useTranslation();
  const navigate = useNavigate();
  const lang = normalizeUiLang(i18n.resolvedLanguage || i18n.language);

  const geojson = useMemo(() => extractAgentGeoJson(content), [content]);
  if (!geojson) return null;

  const count = geojson.features.length;
  const countLabel =
    lang === "kk"
      ? `${count} нысан`
      : lang === "en"
        ? `${count} ${count === 1 ? "site" : "sites"}`
        : pluralize(count, ["объект", "объекта", "объектов"]);

  const handleOpenMap = () => {
    saveAgentGeoJsonOverlay({
      title: title || (lang === "en" ? "Agent spatial query" : "Слой запроса агента"),
      createdAt: new Date().toISOString(),
      geojson,
    });
    navigate("/map?overlay=agent");
  };

  return (
    <div
      className="aw-geojson-bridge"
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 12,
        marginTop: 12,
        padding: "10px 14px",
        border: "1px solid var(--border-subtle, #e2e8f0)",
        borderRadius: 6,
        background: "var(--surface-subtle, #f8fafc)",
        fontSize: 13,
      }}
    >
      <div>
        <strong>
          {lang === "kk"
            ? "Картаға арналған кеңістіктік іріктеу"
            : lang === "en"
              ? "Spatial GeoJSON selection ready"
              : "Пространственная выборка для карты"}
        </strong>
        <span style={{ color: "var(--text-muted, #64748b)", marginLeft: 8 }}>
          {countLabel}
        </span>
      </div>
      <button
        type="button"
        onClick={handleOpenMap}
        style={{
          padding: "6px 12px",
          borderRadius: 6,
          border: "1px solid var(--border-strong, #cbd5e1)",
          background: "var(--surface-card, #ffffff)",
          color: "var(--text-primary, #0f172a)",
          fontSize: 13,
          fontWeight: 500,
          cursor: "pointer",
        }}
      >
        {lang === "kk"
          ? "Картада көрсету"
          : lang === "en"
            ? "Show on map"
            : "Показать на карте"}
      </button>
    </div>
  );
}
