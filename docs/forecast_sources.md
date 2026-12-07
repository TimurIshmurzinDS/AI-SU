# AI-SU forecast sources

AI-SU treats commercial weather applications as interaction references only. It does not scrape or redistribute WeatherX, WeatherEx, Windy, or another proprietary tile/API product.

## Registered official providers

| Model | Official distribution | Baseline fallback | Runtime authority |
|---|---|---|---|
| NOAA GFS 0.25° | [NCEP GFS products](https://www.nco.ncep.noaa.gov/pmb/products/gfs/) and [NOMADS](https://nomads.ncep.noaa.gov/) | 00/06/12/18 UTC; hourly through +120 h, then 3-hourly through +384 h | Discovered NOMADS files |
| ECMWF IFS Open | [ECMWF Open Data](https://www.ecmwf.int/en/forecasts/datasets/open-data) | 00/12 to +360 h; 06/18 to +144 h (Cycle 50r1) | Discovered Open Data manifest/files |
| ECMWF AIFS Single | [ECMWF Open Data](https://www.ecmwf.int/en/forecasts/datasets/open-data) | 00/06/12/18 to +360 h at 6-hour steps | Discovered Open Data manifest/files |
| DWD ICON Global | [DWD ICON Open Data](https://opendata.dwd.de/weather/nwp/icon/grib/) | 00/12 to +180 h; 06/18 to +120 h | Source-published cycle/variable files |

If the primary ECMWF host is temporarily rate-limited or unavailable, discovery uses the public `ecmwf-open-data` Google mirror listed by ECMWF. Provider identity, licence, model/run IDs, and checksums remain ECMWF contracts.

Fallback horizons seed discovery and explain expected gaps. They never make a missing file available. The capability API publishes the exact lead array and valid times found for each run; partial newer runs coexist with the previous complete run.

## Safe smoke commands

Offline provider-format contract test (no network and no grids):

```powershell
python scripts/smoke_forecast_sources.py --fixture --discover-only
```

Live discovery (directory/manifest metadata only):

```powershell
python scripts/smoke_forecast_sources.py --discover-only --output storage/audit/forecast-source-contract.json
```

The smoke report strips URL query values and never prints credentials. A missing run, changed file contract, timeout, or provider delay returns a non-zero exit and a model-specific error. Grid synchronization is a separate explicit `forecast-sync --apply` operation and is disabled at application startup.

## Bounded GFS + AIFS synchronization

The operational synchronizer treats GFS and AIFS as independent providers. A delayed or failed cycle from one model is reported without suppressing the other model. It is dry-run-only unless `--apply` is supplied.

```powershell
python -m src.orchestration.forecast_sync --profile operational
python -m src.orchestration.forecast_sync --profile operational --apply
```

Profiles deliberately have model-specific horizons and variable lists:

| Profile | GFS horizon | AIFS horizon | Intended use |
|---|---:|---:|---|
| `quick` | +72 h | +72 h | connection and pipeline validation |
| `operational` | +168 h | +240 h | routine national map refresh |
| `extended` | +384 h | +360 h | explicit long-range acquisition |

The published run manifest is bounded to the artifacts actually selected by the profile. The capability API therefore cannot advertise a forecast time or variable that the synchronizer intentionally omitted.

For continuous refresh in the portable stack, start the opt-in profile together with the normal stack profile:

```powershell
docker compose --profile full --profile live-data up -d
```

`FORECAST_SYNC_INTERVAL_SECONDS`, `FORECAST_SYNC_PROFILE`, and `FORECAST_STORAGE_QUOTA_BYTES` are documented in `.env.container.example`. Official GFS and ECMWF Open Data access does not require a GitHub, Hugging Face, or provider token. The default core/full startup never downloads live grids.

## Observed active fires

Observed hotspots are not inferred from CAPE or the derived fire-weather index. To publish them, place a real provider-attributed GeoJSON FeatureCollection at the path configured by `ACTIVE_FIRE_GEOJSON_PATH` (the container default is `/var/lib/ai-su/observations/active-fires.geojson`). Collection metadata must contain `provider`, `collection`, `acquisition_datetime`, and `source_url`; features must be Point or MultiPoint observations inside the Kazakhstan extent. Invalid, unattributed, missing, or out-of-scope artifacts keep the layer disabled with an explicit blocker. The platform never generates placeholder fire points.

## Operational boundaries

- Kazakhstan downloads are bounded by requested variables and the national bounding box where the provider supports server-side subsetting; otherwise the isolated provider adapter records that a local clip is required.
- Raw and derived files retain run, valid time, source URL, source/canonical units, checksum, and processing profile.
- Lightning symbols require an explicit lightning/thunder field. CAPE is displayed only as convective potential.
- Cyclone candidates are a versioned derived diagnostic, not an observed or officially named cyclone.

## Official NWP & METAR reconciliation (`AI-SU Weather Fusion v4.0`)

To prevent systematic drift between the local ML ensemble (`AI-SU Hybrid Weather Fusion v4.0`) and official meteorological services, the platform includes an adaptive reconciler in `backend/weather/official_reconciler.py`:

- **CLI execution:** `python scripts/reconcile_weather_with_official.py`
- **API endpoints:** `GET /api/weather/ml/reconciliation-status` (read status and bias/trend deltas) and `POST /api/weather/ml/reconcile-official` (admin-triggered reconciliation).
- **Reference sources:** official global NWP grids (`ECMWF IFS`, `NOAA GFS`, `DWD ICON`) and live WMO/METAR observations for Kazakhstan stations.
- **Epistemic boundary:** reconciled ML outputs remain probabilistic forecasts (`ML_ENSEMBLE_PROBABILISTIC_FORECAST`, `is_ground_truth_observation: false`) and never replace official Kazhydromet observations or storm warnings.
