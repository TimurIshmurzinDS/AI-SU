import type { ReactNode } from "react";

export function MapToolbar({ children }: { children: ReactNode }) {
  return <div className="map-workbench__toolbar" role="search">{children}</div>;
}
