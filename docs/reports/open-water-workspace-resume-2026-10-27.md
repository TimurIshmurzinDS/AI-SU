# AI-SU open-water work continuation — 2026-10-27

## Verified in the current workspace

- Saved report mask URLs include the SHA-256 of the exact target TIFF. The backend rejects stale revisions, conflicting or duplicate SHA query parameters, and checksum mismatches. It hashes and decodes one immutable byte snapshot to avoid a replace-between-check-and-open race.
- Focused checks rerun in this workspace: `backend/eo/test_archive_analysis.py` — 18 passed; `tests/test_open_water_mask_revision.py` plus the national analysis/registry/campaign tests — 56 passed; frontend `surfaceArea/model.test.mjs` — 15 passed.
- The local acceptance record `release/open-water-mask-revision-20261027/acceptance.json` explicitly says `LOCAL_REGRESSION_VERIFIED_NOT_PUBLICLY_DEPLOYED`. The supplied report-71 receipt does not prove that revision pinning reached the public image. Keep public deployment/browser confirmation open.
- The frozen Ili–Balkhash archive remains unchanged; no archive import, new processing job, server action, or ZIP packaging was performed in this continuation.

## New-object data gate

The selected pilot objects remain Esentai, Ural, and Syr Darya. The available local inventory contains reference OSM `MultiLineString` source geometry only. Its own acceptance record marks relation completeness, canonical identity binding, and measurement-resolution suitability as unconfirmed. The configured DWH lookup did not supply canonical bindings, and the GIS inventory contains zero registered analysis geometries for the candidate IDs.

These river centerlines can support identity/topology review, but do not define a bank polygon or water-surface AOI. A width buffer or an unreviewed OSM relation must not be presented as a measured water area. Accordingly, no real-image pilot month, per-river area, or data-bearing add-on is claimed ready yet. Continue with a reviewed canonical binding plus source-backed AOI and suitability evidence; only then create the bounded month plan and process imagery.

## Source-archive inventory for the three-year Ili–Balkhash series

A read-only inventory of the frozen `AI-SU_OPEN_WATER_2026_10_22.zip` found 37 monthly catalogues per series and catalogue records containing remote green/NIR/SCL COG links for all 13,047 listed scene records (Balkhash 6,158; Ili Kazakhstan 4,283; Ili delta 2,606). The ZIP contains no raw JP2/COG band assets. It does contain classification GeoTIFFs and target-mask GeoTIFFs for all 8,436 planned tile-months (4,662 + 2,183 + 1,591), plus catalogue/provenance metadata. This distinction matters: archived area/mask results are locally inspectable and replayable, while an independent from-raw reprocessing still depends on the remote source assets and requires their source-byte/window provenance to be captured. The ZIP itself remains immutable.

## Reproduction

From the repository root:

```powershell
.venv\Scripts\python.exe -m pytest -q --basetemp=.tmp-mask-pin-recheck backend/eo/test_archive_analysis.py
.venv\Scripts\python.exe -m pytest -q --basetemp=.tmp-mask-pin-acceptance tests/test_open_water_mask_revision.py tests/test_national_open_water_analysis.py tests/test_national_open_water_registry.py tests/test_national_open_water_campaign.py --tb=short
node --test frontend/src/features/surfaceArea/model.test.mjs
```

These are software regression checks only. They do not validate satellite classifications against independent dated reference labels; scientific status remains `COMPUTED_UNVALIDATED`.

## Input-window provenance added to new archive jobs

Newly processed tile summaries now include a deterministic SHA-256 fingerprint of the four exact arrays consumed by the classifier (`green`, `nir`, `scl`, and `valid`) after reprojection/resampling and reflectance scaling/offset. The encoding is named `ai-su-resampled-reader-window/v1`; each monthly source record associates these hashes with scene ID/metadata SHA and tile ID. This fingerprints the processed input windows without pretending that the remote source COG bytes themselves are bundled or checksummed. Existing result files and the frozen ZIP were not rewritten.

TDD evidence: the unit, archive, and publication tests first failed on absent fingerprint fields/validation; after implementation, the combined focused EO, mask-revision, national analysis/registry/campaign suite passed 137 tests. New job plans declare the fingerprint schema; checkpoints missing it are not resumed into a fingerprinted job; complete publication and verified month reads compare the scene/tile SHA inventory against the per-tile sidecars. The broader offline backend run was not completed: initial collection requires unavailable GraphDB/Anthropic services, and a rerun excluding those eight integration modules reached 85% then stalled in an unrelated long-running test and was interrupted. These unavailable dependencies and incomplete broad run remain disclosed; they do not replace the focused green suite.

An attempt to verify one exact remote COG range read using the archive's tile/window was rejected by the security reviewer because it would disclose private archived spatial parameters to a public S3 endpoint. No request was sent and no workaround was attempted. Consequently source-asset reachability/replay for this exact archived tile remains unverified; the source URL is present in the frozen catalogue, and future newly processed jobs will record the post-resampling input-window fingerprints.

## Trend-bound calculation audit

The saved analysis `release/open-water-final-20261023/analytical-report.json` has SHA-256 `8550a448acb313525c0edcef84b35b98a758ce9d77821b8be8bb4052c3fa67cf`. A fresh read-only recomputation exposed a real diagnostic bug: the prior implementation independently fitted the monthly lower-area and upper-area series, then called their slopes lower/upper bounds. That is invalid because OLS slope weights for early months can be negative; the per-month upper endpoint can therefore produce a *lower* fitted slope. The saved Ili outputs showed this inversion (`-3.712` labelled lower vs `-10.280` labelled upper for delta; `-12.113` vs `-13.751` for the Kazakhstan corridor).

The trend helper now computes the fixed-calendar-month OLS slope as a linear functional and takes its exact extrema over the supplied monthly classification intervals. It does not change the point slope or its OLS interval. TDD evidence: the new regression test failed against the old algorithm (`12.0 < -29.458333` was false), then all four `backend/eo/test_trend.py` tests passed after the fix.

Fresh recomputation on the 2023-10–2026-10 saved report, using only the series' existing comparative observations:

| Series | Eligible observations | Point slope (km²/year) | OLS 95% interval (km²/year) | Classification-sensitivity slope range (km²/year) | Interpretation |
|---|---:|---:|---:|---:|---|
| Balkhash lake | 22/37 | Not estimated | Not estimated | Not estimated | Insufficient data under the existing ≥24-month and ≥65% coverage rule |
| Ili delta | 27/37 | −3.712 | [−53.814, 46.390] | [−10.467, −3.525] | OLS interval includes zero; no significant monotonic trend conclusion |
| Ili within Kazakhstan corridor | 25/37 | −12.113 | [−24.426, 0.201] | [−13.791, −12.073] | OLS interval includes zero; no significant monotonic trend conclusion |

The OLS confidence intervals do not correct temporal autocorrelation. A separate exploratory Newey–West lag sensitivity run kept the Ili-delta intervals across zero for lags 1–6; the corridor intervals were negative at each of those lags, but this is a post-hoc sensitivity analysis, not a pre-registered confirmatory test. Do not upgrade the scientific status or describe either slope as causal. The classification range is not a confidence interval and only bounds the fitted slope for the saved per-month intervals.

An exact matched-season descriptive comparison across all three series has only 21 common eligible month rows out of 37 (56.8%) and five matched calendar months per year (April, May, June, July, September). The 2024-to-2026 matched-month median changes are: Balkhash −19.61 km² (−0.12%), Ili Kazakhstan −38.23 km² (−8.38%), and Ili delta +4.97 km² (+3.49%). These are five-month matched seasonal summaries, not annual means. Keep `COMPUTED_UNVALIDATED`: no independent dated water-boundary reference labels were available.

The text report now emits the numeric classification-sensitivity slope range when both bounds are valid and ordered; the interactive saved-report analysis card displays the same range in RU/KK/EN. Backend regression run: **62 passed** across trend, surface-area, archive-analysis and report-contract tests. Frontend surface-area browser suite: **10 passed**; frontend surface-area unit suite: **52 passed**; production build succeeded (with the repository's existing large-chunk advisory). No public server was changed. Already saved remote report 71 remains the older immutable snapshot until a new report is generated from the updated code.

The read-only, reproducible audit is `release/open-water-trend-bounds-20261027/audit.json` (SHA-256 `a791fba7eeabd687a0ce306b5bcf1f31931e509465d156cf2c0da7b62a3d095`). Recreate it from the repository root with:

```powershell
.\.venv\Scripts\python.exe scripts\audit_open_water_trend_bounds.py release\open-water-final-20261023\analytical-report.json --output release\open-water-trend-bounds-20261027\new-audit.json
```

The CLI refuses to overwrite existing output. The required source report's hash is embedded in the audit. Its denominators preserve all 37 requested months while only 22, 27 and 25 eligible complete observations enter the fit. Audit script regression tests: **3 passed**.
