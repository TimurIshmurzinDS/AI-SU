# 21st-informed interface refinement

The frontend now uses a quieter analytical hierarchy: compact page titles, inline data summary, flatter dataset index and schema rows, and a chat workspace that emphasizes questions and evidence. Hydrology blue remains the accent for active controls and focus, while neutral surfaces carry most content. This keeps the existing platform, data, and scientific interactions intact.

## 21st workflow and limits

- `@21st-dev/cli` was run from `frontend`; `21st init --design-context` created [`frontend/.21st/design.json`](../../frontend/.21st/design.json) and `DESIGN.md`. Its automatic scan recognized React/Vite and the installed DataTable/Skeleton primitives but did not detect the CSS-token file. The design context was completed by inspecting `src/components/hydrology-tokens.css`.
- `21st usage --json` and generic context-free searches returned “Not signed in.” No catalog item was retrieved or installed, and no hosted generation was attempted. The earlier shadcn-adapted `DataTable` and `Skeleton` components remain in use; their code/license provenance is documented in [the source report](2026-11-02-hydrology-ui-sources.md).
- Automatic approval review rejected `21st search --context auto` because it could upload local project context to the public service. No project context was uploaded. The styling work proceeded from inspected local source, the existing application, and the installed primitives.
- No 21st MCP configuration was written, and no theme or component was published.

## Applied direction

- Analytics: compact summary, query controls before saved visuals, a smaller empty visualization state, and readable table density.
- Data Lake: subdued source registry, tab underline navigation, a dataset index, and schema fields presented as record rows.
- Agents: flatter desk, tighter header, neutral prompt examples and report library, with evidence content retaining visual priority.
- Authentication: restrained navy brand panel and measured typography.
- Reports: a separate editorial library at `/reports`, with search, type filters, count, refresh, real report rows, and the shared evidence drawer. The route and data behavior are implemented separately from this page stylesheet.

The shell, dashboard, and map also received focused responsive refinements: the dashboard uses a concise platform overview and live data status; the mobile map condenses its summary and declutters basin labels; the horizontally scrollable mobile navigation has a right-edge fade cue.

## Verification

- `npm run build` passed.
- Seven Playwright checks for tabular analytics, agent prompt examples, and login theme passed against the running frontend at port 5175. An initial run against the configured but stopped port 5174 failed with connection refused; rerunning against 5175 passed all checks.
- Fixture-based desktop/mobile screenshots at 1440px and 390px showed loaded Analytics and Agents pages without viewport overflow or page exceptions. The Agent workspace still emits an existing React list-key console warning.
- Local `21st review` of the five edited CSS files returned 0 errors and 0 warnings, with informational suggestions about hardcoded colors in legacy CSS. A later attempt to run review on other implementers' source files was rejected by automatic approval review because the CLI might transmit source context; no further attempt was made.
- The Reports route was visually inspected with empty and populated test fixtures at 1440px and 390px, including the opened detail drawer. No page exceptions or viewport overflow appeared; `npm run build` passed with the new route.

## Subsequent visual direction

The user chose a Swiss design anchor for the site-wide pass: neutral white surfaces, Helvetica Neue/Helvetica/Arial, one Yves Klein Blue accent (`#002FA7`), 1px rules, and asymmetric left-aligned page composition. The shared token file, shell, and dashboard follow that direction while preserving the accessible dark mode and semantic scientific status colors. The user then explicitly rejected decorative photography; the researched Kazakhstan lake candidate was removed from the frontend and no new image ships. The pre-change frontend was verified in `.cleanup-backups/frontend-20261102-123417.zip` before this pass.
- Final visual review: authenticated dashboard at 390×844 settled on “В сети” with 78 datasets, 412 graph entities, and 820 graph links (`.tmp/hydrology-21st-final-dashboard-settled.png`). The final 390×844 map capture shows the map beginning around y=423 rather than below the taller control stack, with basin boundaries visible and no overlapping basin labels (`.tmp/hydrology-21st-final-map-mobile.png`). The navigation fade cue is implemented in `AppLayout.v19.css` at the narrow-screen breakpoint.
- A focused Playwright mobile map-layer drawer smoke passed 1/1 against port 5175 after the final CSS edit (`e2e/map-workbench.spec.ts`, “mobile layer catalogue opens as a drawer without shrinking the map”). The final build also passed, as independently verified by the root agent.
- Evidence limits: the dashboard screenshot uses the live authenticated backend and its displayed values are live. Analytics, Data Lake, Agents, and the map drawer regression test use browser fixtures; those screenshots and checks validate UI behavior, not live API content. The final map screenshot shows “Загрузка объектов...” while basins are rendered, so it confirms responsive map layout and label decluttering, not completion of every operational-object request. No backend or API files changed after the final UI freeze; the repository contains unrelated pre-existing backend/API modifications, so this is a statement about this redesign iteration, not a clean-tree comparison.
