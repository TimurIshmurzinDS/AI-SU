# Source Registry consistency

| Source | Status before → after | Raw | Parsed | Normalized | Basin | Canonical linked | Application | Facts | Specialized | Relations | Ref spatial | App spatial | Blocker |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| kegoc | READY_WITH_BLOCKERS → READY_WITH_BLOCKERS | 34 | 29 | 29 | 57 | 30 | 30 | 60 | 57 | 10 | 0 | 0 | — |
| kazhydromet | READY_WITH_BLOCKERS → READY_WITH_BLOCKERS | 2363 | 69145 | 69145 | 31385 | 1222 | 99 | 69145 | 234 | 375 | 0 | 0 | 2935 records require basin-scope resolution |
| nisvr | EXCLUDED → EXCLUDED | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | — |
| data_egov | READY → READY | 14 | 23 | 23 | 0 | 0 | 0 | 69 | 0 | 0 | 0 | 0 | — |
| samruk_energy | READY → READY | 1 | 2 | 2 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | — |
| korem | READY → READY | 1 | 5 | 5 | 0 | 0 | 0 | 10 | 0 | 0 | 0 | 0 | — |
| hydrolakes | REFERENCE_READY → REFERENCE_READY | 1 | 777 | 0 | 777 | 5 | 2 | 0 | 0 | 0 | 777 | 0 | — |
| hydrorivers | REFERENCE_READY → REFERENCE_READY | 1 | 14954 | 0 | 14954 | 0 | 0 | 0 | 0 | 0 | 14954 | 0 | — |
| hydrobasins | REFERENCE_READY → REFERENCE_READY | 2 | 2902 | 0 | 2902 | 0 | 0 | 0 | 0 | 0 | 2902 | 0 | — |
| osm_eo_hydro | READY → READY | 5 | 25 | 0 | 25 | 0 | 0 | 0 | 0 | 0 | 25 | 25 | — |
| geonames | REFERENCE_READY → REFERENCE_READY | 2 | 1447 | 0 | 1447 | 1437 | 18 | 0 | 0 | 7126 | 1447 | 0 | — |
| global_dam_watch | BLOCKED → BLOCKED | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | The public download requires an interactive Google Form; no direct automatable dataset URL is published. |
| global_hydropower_tracker | READY_WITH_BLOCKERS → READY_WITH_BLOCKERS | 2 | 0 | 11 | 4 | 4 | 14 | 2 | 0 | 28 | 0 | 0 | The facility-level dataset requires user contact/use-case submission, license acceptance and a capability token; automated form submission is not permitted. |
| iha_outlook | REFERENCE_READY → REFERENCE_READY | 1 | 2 | 2 | 0 | 0 | 0 | 7 | 0 | 1 | 0 | 0 | — |
| copernicus | READY_BOUNDED → READY_BOUNDED | 2 | 2 | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | — |

## Invariants

- Registry metrics: PASS
- DWH scope reconciliation: PASS
- Reference-only outside application: PASS
- Excluded source assets: PASS
- EO metric separation: PASS

## Kazhydromet residual

- Unresolved: 2935 → 2935
- Blocker: `JAMBYL_PARTIAL_REGION_WITHOUT_ALLOWED_DISTRICT_EVIDENCE`; weak name/OCR inference was not used.
- Canonical evidence links: 1222 ({'hydrological_station': 1053, 'observation_summary': 55, 'reservoir': 114}); application/reference: {'APPLICATION': 44, 'REFERENCE': 1178}.
- Historical `canonical=176` meant 147 stations + 29 reservoirs visible before strict scope cleanup; it was not an application membership count. The current application count is 44.

## GeoNames reconciliation

- Basin features: 1447; canonical links: 1437; application matches: 18; reference-only canonical identities: 1419; unmatched/deduplicated: 10.
- The former display of 38 matches is retained as historical context, not reused as a current metric.
