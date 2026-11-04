# Tabular workbench milestone — 2026-10-21

The existing Analytics page now includes an authenticated, catalogue-driven explorer with real filtered profiling, paginated row selection, histogram/time charts and evidence exports. This is Task 3 only; it does not establish three-year full-territory EO coverage or a verified Linux deployment.

## Implementation contracts

- `POST /api/analytics/explore` inherits the analytics router's authentication dependency. Only dataset and column identifiers from the existing warehouse catalogue are accepted. Unknown properties, arbitrary SQL, unknown columns/operators, oversized limits and invalid preview indices are rejected. All filter values and limits are bound parameters. No URLs, new external sources, user joins or closed ministry dependencies are introduced.
- Request: `dataset`, `fields` (1–40), `filters` (up to 20), `order_by` (up to 8), `limit` (1–500), `offset` (0–1,000,000), optional `selected_indices` within the returned preview. Operators: equality/inequality, numeric/date comparisons, literal substring, null/present. Multiple filters are ANDed.
- `total_rows` and `statistics.scope=full_filter` describe the entire filtered population independently of preview pagination. For at most 20,000 matched rows, finite count, missing/non-finite counts, min/max, mean, median, population standard deviation and linear quantiles are exact Python calculations over the full matched population. Above that cap, SQL computes full-filter count/missing/non-finite/min/max/mean; median/std/quantiles are null with `distribution_status=exact_row_limit_exceeded`. Nothing is silently sampled.
- Semantic parameter/metric/unit columns, when present, are automatically included and partition all statistics and charts. Recognized names include parameter/id/name/code, metric/id/name/code, unit/id/name/code, canonical/measurement unit and method version. Units are never converted or pooled. No undeclared joins attempt to infer units that are absent from a table.
- At most 200 statistics groups are returned; `group_count` and `groups_truncated` identify truncation. Charts show at most 12 groups and explicitly label their current-preview or selected-preview scope. These are bounded charts, not population distribution claims.
- Preview selection is scoped to the current returned page and clears on query, field, sorting, pagination or dataset changes. Browser subset statistics operate on that exact response snapshot; optional server `selected_indices` has a separate `selection.scope=selected_preview_rows` contract. Late responses cannot overwrite changed queries, even when transport cancellation fails.
- Zero remains zero. Null and non-finite measurements are counted separately. JSON-safe nulls for non-finite preview values are accompanied by `non_finite_cells`, restored only for local analytical calculations. Explicit missing time-series measurements remain gaps. Population standard deviation uses ddof=0; quantiles interpolate at `(n−1)p`.
- CSV exports only the explicitly labelled preview or selected-preview rows, quotes delimiters and neutralizes spreadsheet formulas. JSON retains the server response, original request, generated SQL and parameters, calculation methods, timestamp and SHA-256 snapshot; `preview_selection` adds the browser's selected indices, rows, groups and non-finite metadata without replacing the server snapshot fields. Re-running the specification may observe subsequently updated warehouse data; exported rows preserve the original preview evidence.
- PostgreSQL uses a read-only repeatable-read transaction and a 15-second per-statement timeout. SQLite exercises the same bound SQL/aggregation logic in tests. No durable report database or new dependency was added.
- RU/KK/EN controls, loading/error/empty states and existing theme colors are preserved. The explorer warns that source licences/provenance are not independently verified; it does not claim every pre-existing warehouse record is open or independently validated.

## Files

- New: `backend/analytics/explore.py`, `backend/analytics/test_explore.py`.
- Narrow integration: `backend/analytics/routes.py` (one import and authenticated route), `frontend/src/api/analytics.ts` (typed request), `frontend/src/pages/Analytics.tsx` (widget import/render).
- New: `frontend/src/features/analytics/{TabularWorkbench.tsx,statistics.ts,statistics.test.mjs,types.ts,copy.ts,workbench.css}` and `frontend/e2e/tabular-analytics.spec.ts`.
- No EO/map files, dependencies, worktrees, commits or pushes were introduced. Existing unrelated changes in the touched integration files were preserved.

## RED → GREEN evidence

1. Initial backend behavior tests: **15 failed** because the explore module/route did not exist; authentication received 404 instead of required 401. Implementing the service/route yielded 15 passed after moving the real SQLite fixture to file storage (engine disposal correctly closes in-memory SQLite).
2. New validation/non-finite/extreme-number tests exposed **4 failures**: unhashable operator/order input, missing non-finite preview annotations, and overflowing float mean. These now pass with all **20 backend explorer tests**.
3. Frontend statistics/CSV tests initially failed on the missing module. Non-finite restoration and missing time-series helpers each failed before implementation. An extreme-value deviation test observed Infinity instead of 1e308 before scaled variance was implemented. Final **6 frontend analytical tests pass**.
4. Browser scenarios were authored before the widget. Their first run timed out without the widget; later investigation also found the test API wildcard intercepted `/src/api/analytics.ts`, so that run alone was not valid evidence of the UI behavior. Restricting interception to pathnames beginning `/api/` fixed the harness. The final five tests exercise actual controls, DOM/charts, downloads and response races against isolated fixtures, with no production fixture data.

## Verification

Commands run from the repository root unless stated otherwise. Fresh temporary basenames avoid Windows sandbox access to the account-wide pytest temp directory.

| Command | Result |
|---|---|
| `.venv/Scripts/python.exe -m pytest backend/analytics/test_explore.py -q --basetemp .test-tmp/tabular-pytest-4` | **20 passed** |
| `.venv/Scripts/python.exe -m pytest backend/analytics/test_explore.py backend/analytics/test_dashboard_persistence.py -q --basetemp .test-tmp/tabular-pytest-5` | **21 passed** |
| `.venv/Scripts/python.exe -m pytest backend/analytics -q --basetemp .test-tmp/tabular-analytics-suite-1` | **82 passed**, 4 existing SQLite Python 3.12 date-adapter deprecation warnings |
| `.venv/Scripts/python.exe -m pytest -q --basetemp .test-tmp/tabular-full-suite-1` | **312 passed, 1 skipped**; configured repository testpaths do not include all analytics/EO tests, hence the explicit analytics run above |
| `node --experimental-strip-types --test src/features/analytics/*.test.mjs` (frontend) | **6 passed** |
| `$tabularTestFiles = @(rg --files src -g '*.test.mjs'); node --experimental-strip-types --test @tabularTestFiles` (frontend) | **109 passed** |
| `npx.cmd playwright test e2e/tabular-analytics.spec.ts --timeout 30000` (frontend; Vite on 127.0.0.1:5174) | **5 passed**: zero/null/grouped subset, histogram/time render, actual CSV/JSON contents, filter/reset/error/empty, transport-independent stale-response guard, RU/KK |
| `npm.cmd run build` (frontend) | **Passed**, existing ECharts chunk-size warning (>500 kB) |
| `git diff --check --` owned files | **Passed**; Git reports existing LF/CRLF normalization notices |

PowerShell's execution policy blocks `npm.ps1`, so `npm.cmd`/`npx.cmd` were used without changing system policy or installing anything globally. Browser fixtures stay exclusively in the test file.

## Limits and remaining validation

- No reachable live DWH was available in this session; PostgreSQL isolation/timeout statements and production-scale execution still require runtime verification. SQLite tests execute actual queries, including the large-population SQL-aggregate path, but do not prove a PostgreSQL deployment or real-data coverage.
- Full-filter medians/std/quantiles above 20,000 rows are explicitly unsupported in this milestone. Preview charts and selections do not imply all rows are exported. Group caps are visible.
- Semantic partitioning depends on recognized columns present in the selected table. The explorer does not join parameter dictionaries, infer absent units, or certify source licences. Inspect provenance before reuse; no closed-data acquisition is requested.
- Offset pagination observes a fresh transaction for each request. The JSON snapshot preserves selected-page evidence, but concurrent upstream mutations can alter later pages; there is no cross-request immutable warehouse snapshot.
- Browser tests use synthetic fixtures isolated from runtime; they establish interaction correctness, not scientific validity or actual open-observation completeness.
- The broader EO archive, three-year territory run and Linux deployment remain outside this milestone and are not marked complete.
