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

## Operational boundaries

- Kazakhstan downloads are bounded by requested variables and the national bounding box where the provider supports server-side subsetting; otherwise the isolated provider adapter records that a local clip is required.
- Raw and derived files retain run, valid time, source URL, source/canonical units, checksum, and processing profile.
- Lightning symbols require an explicit lightning/thunder field. CAPE is displayed only as convective potential.
- Cyclone candidates are a versioned derived diagnostic, not an observed or officially named cyclone.
