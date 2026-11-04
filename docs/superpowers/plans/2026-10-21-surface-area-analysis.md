# Surface area analysis implementation plan

**Goal:** Interactive, source-backed multi-year surface-water analysis attached to AI reports, initially for Balkhash and Ile.

**Architecture:** A deterministic read-only EO service aggregates published products by identical AOI, method and parameters. Authenticated API and a bounded agent tool expose the same result. Report attachments preserve the result with monthly gaps, provenance, seasonal comparisons and map selections. Existing processing remains explicit; no implicit downloads or invented historic data.

**Tech Stack:** FastAPI/Python, existing DWH EO products, React, Leaflet, Recharts.

## Constraints and decisions

- User requested immediate implementation; work in the existing checkout, no additional worktrees or commits, preserving unrelated edits.
- Default: rolling three-year interval ending today (Asia/Qyzylorda); explicit years/dates override. Up to five years, two canonical objects. Partial endpoint months remain explicitly part of coverage.
- A bounded lake sample is not total lake area. A river corridor is not the entire river or delta. Compare only identical AOI checksum, method version, parameters and metric, with known coverage >=95%.
- Scientific validation and processing usability are separate. Computed-unvalidated data can be explored with a prominent caveat.
- Missing months remain null. No causal inference, water volume or invented geometry.
- Existing transported ZIPs are not updated by local source changes.

## Task 1: Deterministic analysis

- [x] Write tests for 3-year monthly gaps, zero versus missing, seasonal pairs, mismatched AOIs, invalid coverage/values, duplicate scenes and bounded scope.
- [x] Run RED, implement `backend/eo/surface_area.py` with `analyze_surface_area(entity_id, start, end, products=None)`.
- [x] Expose authenticated GET `/api/eo/surface-area-analysis`; validate dates, canonical identity and windows.
- [x] Run service and EO regression tests.

## Task 2: Agent integration

- [x] Write tests for multi-year tool validation and automatic report attachment.
- [x] Add `analyze_surface_water_area` bounded read-only tool; date validation independent from 366-day gauge window.
- [x] Resolve named Balkhash/Ile through existing canonical graph; don't guess IDs or accept ambiguous matches.
- [x] Prepare attachment before synthesis, feed it to research and legacy/local pipeline, persist in report JSON independently of LLM output.
- [x] Run agent regression tests.

## Task 3: Interactive attachment

- [x] Test selection/export helpers, then implement monthly graph with gaps, monthly selector, comparison overlays and provenance/quality details.
- [x] Attach to both chat report and report modal, use existing palette and RU/KK/EN.
- [x] CSV and JSON export; clear incomplete-coverage and bounded-AOI warnings. Display selected artifact only; cancellation avoids stale layers.
- [x] Build frontend and run browser tests.

## Review focus

Window boundaries/leap years, missing/zero coverage, duplicate processing, AOI changes and seasonal bias, missing credentials/geometry/archives, multi-object identity ambiguity, untrusted URLs, stale map requests, no-data reports and saved attachment reopening.

## Progress

- Recon complete: current agent EO bridge restricts to two scenes; existing lake analysis zones are bounded representative samples, not complete lake polygons.
- Ruling: retain these source-backed AOIs and label honestly, never extrapolate full-lake area. Full-lake historic processing requires additional imagery and validated coverage.
- Ruling: selected local-model and legacy paths return an evidence-only deterministic area report instead of asking the model to invent missing measurements; Claude receives the same computations plus narrative instructions. Cost: no freeform local-model interpretation for this scenario.
- Ruling: old/superseded AOIs whose exact geometry is not available are shown as unavailable, not replaced with current geometry. Known legacy geom-* IDs are accepted only when recomputed from the verified active registry geometry and matched with their exact digest.
- External reviewer completed read-only review. Important findings (substring identity, orphan canonical lineage, legacy AOI ID mismatch) reproduced RED and fixed GREEN. Reference-fallback wording and overlapping acquisition weighting also fixed and covered.
- Browser testing reproduced and fixed chart-dot selection (Recharts container click did not expose activeLabel); direct accessible dot handlers verified.
- Final verification: 467 backend tests passed, 1 skipped; 103 frontend unit tests passed; 3 Playwright tests passed; TypeScript and Vite production build passed. Existing rasterio deprecation warnings and large ECharts chunk warning remain.
- Actual-source probe: GraphDB ConnectionError on this Windows host. No verified full historical series and no claim of full-lake coverage. Linux transferred archives/images are unchanged.
