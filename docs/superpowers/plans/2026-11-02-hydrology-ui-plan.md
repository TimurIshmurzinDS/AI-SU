# Hydrology UI Implementation Plan

**Goal:** Refresh the existing scientific interface while preserving behavior and data.

**Architecture:** Apply shared water-themed tokens and shell styling, then scope component styles to dashboard and feature workspaces. Keep existing React components and integration boundaries.

**Tech Stack:** React, TypeScript, Vite, CSS, Leaflet, ECharts/Recharts.

**Spec:** docs/superpowers/specs/2026-11-02-hydrology-ui-design.md

## Constraints
No backend, API, formula, authentication, route or data changes. Preserve pre-existing work, dark theme, keyboard access and responsive navigation.

## Tasks
- [x] Snapshot existing frontend and inspect current routes and styles.
- [x] Refresh shell tokens and navigation; verify narrow-screen links remain accessible.
- [x] Restyle dashboard using existing live data and links.
- [x] Refresh existing feature workspaces with scoped styles and preserve interaction semantics.
- [ ] Run build and focused tests; inspect desktop and mobile workflows where practical and report limitations.

## Review notes

- Preserved the pre-existing frontend snapshot and backend contracts. Chrome fixture screenshots were reviewed on desktop and mobile; live backend validation remains a separate integration check.
- Semantic table primitives and loading placeholders were reviewed against the saved baseline. Existing map E2E basin-count mismatch predates this redesign.
