# Monochrome layout refinement

**Date:** 2026-11-02  
**Scope:** Frontend presentation and Data Lake workspace hierarchy

## Decision and safety baseline

The user chose a pure neutral black-and-white interface with readable spacing and softer action controls. The earlier photo idea was withdrawn; this pass adds no photography or generated decoration. Scientific map layers, charts, warnings, values, API calls, and calculations retain their semantic content and behavior. The verified pre-change archive is `.cleanup-backups/frontend-before-monochrome-20261102-145811.zip`, with an adjacent manifest.

## Changes

- Shared shell and tokens use neutral light/dark surfaces and soft action colors. The map's controls and panels follow that scheme while keeping geographic layers and scientific data styling distinct.
- Dashboard uses a ruled, one-column index of actual working modules and an unboxed Analytics link. Reports remain a searchable, filterable registry with a centered detail viewer. About, Profile, and Settings use a common readable page width and responsive sections. Decorative arrows and repeated page-label eyebrows were removed where they duplicated headings.
- Analytics, Data Lake, Agents, and Automation keep full-width working areas where the data needs it. Their headings, controls, surfaces, and text sizes now follow the same neutral hierarchy. Auth pages and the map were handled in the shared shell/map pass.
- In Data Lake, the existing table preview now appears immediately below the selected dataset title and summary; the schema and related datasets follow it. The catalog column is narrower, the preview can use the remaining width and viewport height, and its horizontal scroll and accessible region remain. The preview title is localized in Russian, Kazakh, and English. No table content was invented or changed.

## Design sources and limits

The work used the installed `frontend-design`, `21st-ui-build`, and `shadcn` skills, component documentation, and the local `.21st` design context to review hierarchy, spacing, and behavior. This repository has no shadcn `components.json` or Tailwind setup; no registry component, theme, dependency, or third-party template was installed in this pass. The UI adapts the project's existing React/CSS components. The user-requested pure monochrome direction superseded earlier blue-accent guidance; semantic scientific colors remain where they encode data or state.

## Verification

The loaded Data Lake fixture at a 1440 px viewport measured a 220 px catalog sidebar, 923 px dataset workspace, and 891 px table preview (96.5% of the workspace width). At 390 px, the preview retained a 292 px visible scroll area over a 1440 px table; the automated check scrolled to the last column. Screenshots are under `.tmp/monochrome-layout-qa/`, including `data-lake-1440-table.png` and `map-1440-dark-final.png`.

The two focused Data Lake → Analytics navigation checks passed, including a valid dataset deep link and safe fallback for an unknown dataset. Isolated Agents checks at 320, 390, 768, and 1440 px rendered the chat and its heading with no page errors or horizontal body overflow. The first combined screenshot run had shown a blank Agents route because its fixture returned an object for `GET /api/agent-hub/threads/:id/reports`, where the client contract requires an array. The fixture was corrected to return `[]`; no production change was needed. The dark map screenshot was reviewed: control panels have readable contrast and data layer colors remain distinct.

The final combined all-route responsive smoke passed (1/1) across 320, 390, 768, and 1440 px; the corrected isolated Agents check also passed at all four widths with no page or console errors. The final frontend build exited successfully. Route screenshots for About, Profile, Settings, Reports, Data Lake, Analytics, Agents, and Automation are in `.tmp/monochrome-layout-qa/`; the Agents width sequence is in `agents-isolated-final/` there.

Browser API responses were mocked to verify layout and interaction. These checks do not validate live data or scientific calculations.
