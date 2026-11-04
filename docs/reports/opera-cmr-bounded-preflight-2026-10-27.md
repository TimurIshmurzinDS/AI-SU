# NASA OPERA CMR: bounded catalogue preflight

Date: 27 October 2026. Status: detailed granule metadata retrieved for May 2024 and compact month counts retrieved across 36 complete months; no raster assets downloaded and no water-area measurements produced.

## Scope and result

The checksum-verified v1 AOI registry was queried for 1–31 May 2024 against both PO.DAAC collections: OPERA DSWx-HLS V1 (`C2617126679-POCLOUD`) and DSWx-S1 V1 (`C2949811996-POCLOUD`). The bounded run made six AOI × collection queries, used pages of 100 and fetched all CMR search results for this interval; no query was truncated. `assets_downloaded` is zero throughout.

| Registered AOI | Product | CMR bbox-query hits | Returned granules whose bbox intersects the AOI | Distinct dates in returned candidates | MGRS tile IDs | Polygon footprints in response |
|---|---:|---:|---:|---:|---:|---:|
| Balkhash 5 km search envelope | DSWx-HLS V1 | 360 | 163 | 26 | 10 | 0 |
| Ili Kazakhstan 1.5 km corridor | DSWx-HLS V1 | 293 | 151 | 29 | 9 | 0 |
| Ili delta analytical envelope | DSWx-HLS V1 | 103 | 103 | 21 | 6 | 0 |
| Each of the three AOIs | DSWx-S1 V1 | 0 | 0 | 0 | 0 | 0 |

These are catalogue candidates, **not** confirmed valid water observations or complete AOI coverage. CMR returned only granule bounding boxes for these records; therefore every locally retained item is `BBOX_CANDIDATE_ONLY`, not an exact polygon intersection. AOI candidate counts can overlap across series and must not be added as unique scenes. The S1 result means only that CMR returned zero matching granules for these AOIs in May 2024; it does not imply that DSWx-S1 has no data for other dates.

## Reproducibility

The machine-readable result is [`three-aoi-2024-05.json`](../../release/open-water-opera-preflight-20261027/three-aoi-2024-05.json), 8,509,239 bytes, SHA-256 `02a1057d5a1e0f96ee8c0c7e9e6396d1ae4ae5fe7420686577dbf377a483fe07`. It records the versioned AOI geometry hashes, collection concept IDs, CMR query counts, granule IDs, acquisition times, MGRS identifiers, product links, monthly counts, pagination and the no-download status.

The query used the registered Balkhash search envelope, Ili Kazakhstan corridor and Ili delta envelope. The lake's search envelope is intentionally broader than the mapped reference shoreline. CMR spatial search may match a granule by either its polygon or its bounding box; this report accordingly keeps bbox-only results in a separate conservative category. The bounded CLI and repeatable command are in the [OPERA comparator protocol](../OPEN_WATER_OPERA_COMPARATOR_PROTOCOL_RU.md).

## 36-month catalogue-count calendar

To map the longer catalogue window without writing hundreds of thousands of granule records, six independent compact runs queried each registered AOI against each product for 36 complete months (October 2023–September 2026). Each run issued one page-size-1 request per month and stored the CMR `CMR-Hits` value plus at most one sample granule ID/time. Total: 216 monthly requests, zero truncated queries, zero assets downloaded. The counts below are **bounding-box query hits**, not exact AOI intersections or unique scene totals; they must not be summed across AOIs.

| AOI | Product | Months with candidates | Zero-hit months | Sum of monthly CMR bbox-query hits |
|---|---|---:|---:|---:|
| Balkhash search envelope | DSWx-HLS V1 | 36/36 | 0 | 13,940 |
| Ili Kazakhstan corridor | DSWx-HLS V1 | 36/36 | 0 | 11,667 |
| Ili delta envelope | DSWx-HLS V1 | 36/36 | 0 | 3,756 |
| Balkhash search envelope | DSWx-S1 V1 | 26/36 | 10 (Oct 2023–Jul 2024) | 6,574 |
| Ili Kazakhstan corridor | DSWx-S1 V1 | 26/36 | 10 (Oct 2023–Jul 2024) | 4,961 |
| Ili delta envelope | DSWx-S1 V1 | 26/36 | 10 (Oct 2023–Jul 2024) | 2,201 |

The six machine-readable count-only outputs are in [`release/open-water-opera-preflight-20261027/`](../../release/open-water-opera-preflight-20261027/):

| Output | Bytes | SHA-256 |
|---|---:|---|
| `balkhash-hls-monthly-counts-2023-2026.json` | 10,086 | `91cb48b608d301129a5df2ccdf63df2f2425076e43512649eb772893b4b2e1ce` |
| `ili-kazakhstan-hls-monthly-counts-2023-2026.json` | 10,101 | `a422a8fb882ed07a1004180c5c0f34186fd0d9d4ac56e8fdc74ad828e1288bd5` |
| `ili-delta-hls-monthly-counts-2023-2026.json` | 10,079 | `46c622ee162dbf4b2238800009703dd70ab8d814d010227d26eef0354504ac88` |
| `balkhash-s1-monthly-counts-2023-2026.json` | 9,683 | `7a16e90b260fedc9f8e17e7cddcb1bcc2abf4880d7720ddbc78c7368ba7e59b2` |
| `ili-kazakhstan-s1-monthly-counts-2023-2026.json` | 9,697 | `408432b7bdf91481b9c4118c437de456b78aaa92be855dc29f274e529a6f082b` |
| `ili-delta-s1-monthly-counts-2023-2026.json` | 9,676 | `09bc6aafcb21f422e66079bfa008d24710122e476e796734d68d492f11f06c6a` |

HLS has at least one catalogue bbox candidate in every queried month for each AOI. S1 has no bbox candidates in October 2023–July 2024 and has candidates in each subsequent month through September 2026. This only establishes catalogue-query presence; it does not establish downloadable/usable COG assets, exact AOI coverage, water-mask quality, or a valid observation in those months.

## What remains unproven

- The compact 36-month results count only `CMR-Hits`; they do not enumerate all granule IDs. The detailed candidate list remains limited to May 2024.
- No exact product footprint geometry was present in the returned CMR granule records, so exact footprint intersection and exact AOI coverage are unknown.
- No COG was opened; checksums, class masks, valid-pixel coverage, water classifications and raster/area agreement were not evaluated.
- No independent dated reference labels were used. There are no accuracy metrics.
- DSWx-HLS uses HLS optical inputs including Sentinel-2 and Landsat; its agreement with AI-SU Sentinel-2 is not fully sensor-independent. DSWx-S1 zero-hit in this month contributes no comparison pair.

## Raster-access gate

A no-body `HEAD` against the first Balkhash HLS `B01_WTR.tif` returned HTTP 303 from PO.DAAC to its file host; following the redirect with `GET` and no credentials returned HTTP 401 from Earthdata Login. The response body was not read; the request failed before any raster bytes were received or written. No `EARTHDATA_TOKEN`, Earthdata environment variables, or Earthdata credential file was present in the inspected local configuration (secret values were not read or printed). Therefore no raster checksum, mask class count, accuracy, area comparison, or validation claim is available yet. NASA documents that authenticated Earthdata Login is required to access/download/stream these assets and documents token/environment and netrc authentication options; see [Earthdata authentication](https://earthaccess.readthedocs.io/en/latest/user/explanation/authenticate/) and the [PO.DAAC OPERA cloud tutorial](https://podaac.github.io/tutorials/notebooks/datasets/OPERA_GIS_Cloud.html).

Scientific status remains `COMPUTED_UNVALIDATED`. The preflight makes an evidence-based next step possible, but does not validate or replace the frozen Ili–Balkhash archive.

## CDSE detailed-AOI search regression check

The existing Copernicus STAC adapter could fail on a detailed registered AOI or use a simplified candidate geometry that did not conservatively cover its edges. It also returned any STAC candidate without an exact local AOI intersection check. The adapter now sends the original geometry only when its serialized GeoJSON is at most 12,000 bytes; larger AOIs use their bounding envelope for discovery, request at most the existing 12-scene candidate cap, filter returned footprints against the unchanged original AOI, rank those exact intersections, and then apply the requested result limit. The envelope is never used for raster processing or area calculation, and the 12-candidate bound means this is not a complete catalogue inventory.

Regression test evidence: the new detailed-circle fixture first failed because an envelope-only scene leaked into results; after the fix, the detailed AOI is covered by the request geometry, the STAC candidate limit is 12, and only the real intersection is returned. Focused provider/import suite: 25 passed. Full backend suite: 565 passed, 3 skipped, 202 existing Rasterio/Affine deprecation warnings. The initial sandboxed live query received `WinError 10013`; a separately approved read-only network call then succeeded. CDSE returned three intersecting scenes for the registered Balkhash physical reference AOI (1–10 May 2024): 2024-05-09 scene `S2A_MSIL2A_20240509T054641_N0510_R048_T43TGM_20240509T095145` (scene cloud metadata 17.39%; [STAC item](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20240509T054641_N0510_R048_T43TGM_20240509T095145)), plus `S2B_MSIL2A_20240510T060629_N0510_R134_T43TDL_20240510T074829` and `S2B_MSIL2A_20240510T060629_N0510_R134_T43TDM_20240510T074829`. The first Sentinel-2 L2A item supplied B03/B08 at 10 m and SCL at 20 m, with processing baseline 5.10 inferred from its official product identifier under the existing profile. A one-time in-memory read of those three remote JP2 windows succeeded for a 0.012° × 0.012° chip centered at 78.411705E, 46.640160N, derived from the midpoint of the longest AOI-boundary/scene-footprint intersection. The aligned window was 137×98 EPSG:32643; 12,267 pixels were in the chip, 12,250 valid (99.8614%), 5,994 classified as water by the current NDWI threshold, and chip water area was 0.596790 km². This is a small edge chip, not lake area, a full-object measurement, an independent label, or an accuracy estimate. Remote asset checksums were not captured; no persistent raster, mask, chip result file, or archive job was created; this technical note is the persistent record. Provider enablement and credential presence were confirmed without reading or printing values. The full scientific validation gate remains open.

## Archived-source pixel replay: Balkhash, May 2024

A bounded lineage check was completed for one existing 600×600 tile (`tile-be42dd232a663894082f`) from immutable job `open-s2-f5d307974aa9fc6a8d84dbc0`. A fresh Earth Search query against that exact tile geometry (May 1–31, 2024; one page) returned 26 scenes and remained `PARTIAL` because another page was available. All six scenes that the archived tile says contributed pixels were present in the live response, and each normalized STAC metadata SHA-256 exactly matched its archived catalogue record.

The six public COG sources were re-read on the exact archived EPSG:6933, 30 m grid. Applying the stored NDWI > 0 rule only to each source's archived source-index pixels reproduced all 226,605 assigned valid pixels: 96,474 water pixels and zero classification mismatches. The tile records 226,738 AOI pixels, including 133 unknown; the 96,474 figure is a pixel-class count for this tile, not a newly established water area. A complete 26-candidate composite replay was attempted but stopped after several minutes without modifying or writing any data. No COG byte checksums were captured. Machine-readable details are in [`release/open-water-source-replay-20261027/balkhash-2024-05-tile-replay.json`](../../release/open-water-source-replay-20261027/balkhash-2024-05-tile-replay.json).

This strengthens source lineage and reproducibility for the assigned pixels of one tile only. It does not recompute the full month's tile set, weighted area, target-water association, all of Balkhash/Ili, or independent accuracy. `COMPUTED_UNVALIDATED` remains the scientific status. The existing archive was read-only and its SHA-256 remains `915033f3658fcd4a5b08668427f62d17fb92935ffa69d3e8f82148d48396383c`.

## Sources

- [PO.DAAC OPERA DSWx-HLS V1](https://podaac.jpl.nasa.gov/dataset/OPERA_L3_DSWX-HLS_V1)
- [PO.DAAC OPERA DSWx-S1 V1](https://podaac.jpl.nasa.gov/dataset/OPERA_L3_DSWX-S1_V1)
- [NASA CMR Search API documentation](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html)
