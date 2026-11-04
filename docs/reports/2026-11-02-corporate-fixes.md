# Corporate interface fixes

**Date:** 2026-11-02  
**Scope:** Frontend usability, accessibility and product context

## Result

The approved changes preserve the Swiss typographic direction, with neutral surfaces, restrained blue accents and no decorative photographs. Existing backend APIs, authentication, calculation and scientific data contracts were not changed by this work.

## Changes

- **Profile and account:** Profile data and API-key lists load independently, with section-specific retry and action feedback. Changing the interface language no longer replaces unsaved profile edits. The identity heading, button targets and localized API-key labels were improved; password validation and encrypted credential create/delete flows continue to use the existing APIs.
- **Recently opened:** A browser-session history of up to eight allowed application routes is scoped to the authenticated user. It stores a numeric report ID where applicable, but not report contents, search terms or arbitrary query strings; it excludes account and authentication routes. The list omits the current route and can be cleared. Storage failures are non-fatal.
- **Navigation:** A mobile overflow cue indicates additional navigation items and disappears at the end of the scrollable rail.
- **Analytics and project context:** The data catalogue links to the existing analytics workbench. The overview uses the approved directional project and team description; no unprovided publication titles or links have been invented.

## Backup and verification

The pre-change frontend backup is [frontend-20261102-123417.zip](../../.cleanup-backups/frontend-20261102-123417.zip), with its [SHA-256 manifest](../../.cleanup-backups/frontend-20261102-123417.manifest.json). It contains 185 authored/configuration files; generated `node_modules`, `dist` and `.vite` were excluded. Archive SHA-256: `5b9383022c6ab7c657e14f21c085cd7f44f887d6a2a856063b9be69bf7715a3e`.

- Vite/TypeScript production build passed. Vite continues to report a large charting chunk warning.
- Three focused recent-history tests passed for route sanitization, user isolation/cap, and denied storage. A browser fixture also verified that a visited route appears and clear removes its session entry; mobile navigation cue was checked at both scroll ends.
- Focused browser regression coverage passed 6/6 on the fresh local Vite instance at `127.0.0.1:5176`:

  | Spec | Result | Coverage |
  |---|---:|---|
  | [`profile-regressions.spec.ts`](../../frontend/e2e/profile-regressions.spec.ts) | 3/3 | Draft retention across the live RU switch and cancel; profile remains usable during credentials 503 and retry; password mismatch sends no request and matching confirmation succeeds. |
  | [`data-lake-analytics-navigation.spec.ts`](../../frontend/e2e/data-lake-analytics-navigation.spec.ts) | 2/2 | Selected dataset opens the same workbench dataset; browser back/forward; mounted query change from dataset A to B; unknown dataset falls back to a valid catalog choice. |
  | [`corporate-dashboard-team.spec.ts`](../../frontend/e2e/corporate-dashboard-team.spec.ts) | 1/1 | `available: false` fixture is not shown as online; approved team names and LPR role label are present; no placeholder contact address appears. |

- The unchanged Agent prompt regression smoke passed 1/1 in [`agent-prompt-examples.spec.ts`](../../frontend/e2e/agent-prompt-examples.spec.ts). The recent-history unit file passed 3/3 (`recentActivity.test.mjs`): route/query sanitization, per-user isolation and cap, and storage-denial handling.
- All browser API responses were intercepted with a `/api/`-path guard. Profile/password/credential mutation behavior used fixtures only; no live user account data was written. These are frontend contract checks, not live backend integration tests. A first attempt against stale Vite port 5175 hit a cached removed-module path; the final checks used a fresh 5176 server.

## About, documents and report viewer follow-up

- [`about-page.spec.ts`](../../frontend/e2e/about-page.spec.ts) passed 3/3: Dashboard module navigation to `/about`; team and honest research-material empty state; keyboard access to all five section anchors; RU/KK/EN switching; browser back; 390px viewport overflow; and no page errors. The document fixture verifies the download attribute and `%PDF-` bytes while allowing only internal document paths.
- The same test suite fetched both About documents from the local static server and verified HTTP 200, `application/pdf`, `%PDF-` signatures, and successful browser download events with the expected filenames. The materials paragraph continues to state that scientific articles will be added when provided; no external publication links were fabricated.
- Rendered and visually reviewed all six specification pages and all seven user-guide pages. Typography and section hierarchy remain consistent; no clipped text, overlaps or broken glyphs were observed. Contact sheets are in `.tmp/about-pdf-qa/`.
- [`reports-library.spec.ts`](../../frontend/e2e/reports-library.spec.ts) passed 5/5 with the viewer geometry check at 1440x900: width at least 1100px, centered within 2px, mobile 390px bounds, plus existing Escape-close/focus restoration, search/filter, deep-link, error, delete and source-chat checks.
- The final `npm run build` passed; Vite still reports the existing large charting chunk warning (DataTable chunk approximately 1,028 kB).
