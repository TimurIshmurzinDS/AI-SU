import type { ComponentProps } from "react";
import "./Skeleton.css";

// Adapted from shadcn/ui Skeleton (MIT, Copyright (c) 2023 shadcn).
// Source: https://github.com/shadcn-ui/ui/blob/main/apps/v4/registry/new-york-v4/ui/skeleton.tsx
// Full license notice: docs/reports/2026-11-02-hydrology-ui-sources.md
export function Skeleton({ className = "", ...props }: ComponentProps<"div">) {
  return <div aria-hidden="true" className={`hydro-skeleton ${className}`} {...props} />;
}
