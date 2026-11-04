import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import "./map-workbench.css";

interface MapWorkbenchProps {
  children: ReactNode;
  counts: { label: string; value: number | string; detail?: string }[];
}

export function MapWorkbench({ children, counts }: MapWorkbenchProps) {
  const { i18n } = useTranslation();
  const language = (i18n.resolvedLanguage || i18n.language || "ru").slice(0, 2);
  const copy = language === "kk"
    ? { title: "Су ресурстарының картасы", description: "Қазақстанның гидрологиялық нысандары, бақылаулары мен болжамдары", summary: "Карта шолуы" }
    : language === "en"
      ? { title: "Water resources map", description: "Hydrological objects, observations and forecasts across Kazakhstan", summary: "Map summary" }
      : { title: "Карта водных ресурсов", description: "Гидрологические объекты, наблюдения и прогнозы Казахстана", summary: "Сводка карты" };
  return (
    <div className="map-workbench energy-map-page">
      <header className="map-workbench__header">
        <div>
          <h1>{copy.title}</h1>
          <p>{copy.description}</p>
        </div>
        <dl aria-label={copy.summary}>
          {counts.map((item) => (
            <div key={item.label}>
              <dt>{item.label}</dt>
              <dd>{typeof item.value === "number" ? item.value.toLocaleString(language) : item.value}</dd>
              {item.detail && <small>{item.detail}</small>}
            </div>
          ))}
        </dl>
      </header>
      {children}
    </div>
  );
}
