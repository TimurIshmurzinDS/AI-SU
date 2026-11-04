# Hydrology UI redesign

## Intent
Turn the existing AI-SU interface into a readable scientific workspace for Kazakhstan water and energy data. Keep all existing routes, translations, APIs, scientific calculations, map behavior and data intact.

## Design
Use a light water-blue palette, restrained borders, clear type and dense but legible data surfaces. Keep the existing dark theme and adapt its tokens. Make the navigation available at mobile widths. Replace the dashboard's oversized photographic hero with a compact operational overview, real returned metrics and existing links. Reuse existing React, Lucide, Leaflet and chart libraries; do not add decorative dependencies or mock data.

## Scope and verification
Style the shell, dashboard and existing workspaces without changing backend contracts. Preserve all pre-existing uncommitted work. Verify TypeScript/Vite build, existing focused tests, and representative desktop/mobile flows when available. Work on the experimental branch without merging or publishing.

## Implemented design and review
The shell uses a scrollable mobile navigation bar above the content so map controls remain unobstructed. The dashboard shows only existing catalog and graph metrics, with a neutral loading state. GIS controls retain their existing handlers and map layers. Semantic table and loading primitives are adapted from MIT-licensed shadcn/ui sources, using the project's native CSS. Desktop and mobile layouts were inspected with fixture responses; live data and integration checks are tracked in the implementation report.
