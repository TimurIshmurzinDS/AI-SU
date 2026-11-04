# Full Ili–Balkhash data coverage implementation plan

**Goal:** Expand the pilot from selected Kazakhstan objects to a source-backed full drainage-basin inventory, with additional HPP, water-resource and gridded precipitation evidence.

**Architecture:** Preserve raw sources and existing canonical records. Derive reviewed geographic membership separately from names and administrative regions. Distinguish reference geometry, measured observations and computed environmental estimates in every coverage count.

**Stack:** Existing Python/SQLAlchemy/PostgreSQL, Shapely/rasterio and authenticated assessment API.

**Spec:** User requests the whole Ili–Balkhash basin, HPPs, water resources and related evidence; autonomous implementation and GitHub publication remain authorized.

- [x] Audit existing HydroBASINS/HydroRIVERS/HydroLAKES against full drainage geometry; explicitly separate Alakol and China coverage. Evidence agent owns reviewed geography and membership, with exclusion tests.
- [x] Archive and ingest additional official HPP evidence with source/period/unit checks. Hydropower agent owns HPP sources and tests.
- [x] Archive and ingest dated reservoir, water balance and other water-resource evidence. Impacts agent owns water-resource ingestion and tests.
- [x] Add source-backed monthly CHIRPS precipitation over the reviewed watershed, including spatial coverage and missingness. Root owns climate extraction, area-weighted aggregation tests and provenance. Rainfall is not discharge or usable hydropower.
- [x] Expose full basin inventory and data gaps through authenticated API; do not call a reference inventory complete observational coverage. Root owns API integration and live acceptance.
- [x] Run focused and regression checks, export compact verified metadata and review cross-agent changes.
- [x] Prepare verified code/data manifests for the user-authorized GitHub publication. Keep raw rasters, credentials and active Word files local. Remote commit verification is the final publication check.
