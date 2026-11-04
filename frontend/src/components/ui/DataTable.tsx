import type { ComponentProps } from "react";
import "./DataTable.css";

// Adapted from shadcn/ui Table (MIT, Copyright (c) 2023 shadcn).
// Source: https://github.com/shadcn-ui/ui/blob/main/apps/v4/registry/new-york-v4/ui/table.tsx
// Full license notice: docs/reports/2026-11-02-hydrology-ui-sources.md
// The app uses plain CSS, so the source's Tailwind classes and cn helper are
// replaced by scoped classes while retaining its semantic table primitives.

export function DataTable({ className = "", ...props }: ComponentProps<"table">) {
  return (
    <div className="hydro-table-scroll">
      <table className={`hydro-table ${className}`} {...props} />
    </div>
  );
}

export function DataTableHeader({ className = "", ...props }: ComponentProps<"thead">) {
  return <thead className={`hydro-table__header ${className}`} {...props} />;
}

export function DataTableBody({ className = "", ...props }: ComponentProps<"tbody">) {
  return <tbody className={`hydro-table__body ${className}`} {...props} />;
}

export function DataTableRow({ className = "", ...props }: ComponentProps<"tr">) {
  return <tr className={`hydro-table__row ${className}`} {...props} />;
}

export function DataTableHead({ className = "", ...props }: ComponentProps<"th">) {
  return <th className={`hydro-table__head ${className}`} {...props} />;
}

export function DataTableCell({ className = "", ...props }: ComponentProps<"td">) {
  return <td className={`hydro-table__cell ${className}`} {...props} />;
}
