import type { ReactNode } from "react";

import "./map-workbench.css";

interface MapWorkbenchProps {
  children: ReactNode;
  counts: { label: string; value: number }[];
}

export function MapWorkbench({ children, counts }: MapWorkbenchProps) {
  return (
    <div className="map-workbench energy-map-page">
      <header className="map-workbench__header">
        <div>
          <h1>AI-SU</h1>
          <p>Водные ресурсы Казахстана</p>
        </div>
        <dl aria-label="Сводка карты">
          {counts.map((item) => (
            <div key={item.label}>
              <dt>{item.label}</dt>
              <dd>{item.value}</dd>
            </div>
          ))}
        </dl>
      </header>
      {children}
    </div>
  );
}
