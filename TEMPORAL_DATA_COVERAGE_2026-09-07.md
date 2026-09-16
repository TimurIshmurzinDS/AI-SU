# Temporal data coverage — 2026-09-07

Ingestion window: `2024-01-01..2026-09-07`. 
Raw/Bronze and general DWH history outside this window were preserved.

| Temporal source | Earliest imported | Latest imported | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|
| `kazhydromet:ibb_application` | 2024-03-04 | 2026-09-07 | 6455 | 3707 | 13430 |
| `hydroposts-ibb` | 2020-01-31 | 2022-12-31 | 0 | 0 | 0 |
| `kazhydromet` | 2024-03-04 | 2026-09-07 | 10137 | 12694 | 23132 |
| `kegoc` | 2026-01-01 | 2026-01-01 | 0 | 0 | 3 |

## Bronze inventory (unique source URLs)

These are imported source documents, not application fact records.

| Kazhydromet product | Earliest document | Latest document | Assets |
|---|---:|---:|---:|
| `hydrology_daily` | 2024-03-04 | 2026-09-07 | 694 |
| `legacy_hydrology_daily` | 2024-01-03 | 2026-09-03 | 654 |
| `mountain_rivers_hydrometeorology` | 2026-05-04 | 2026-09-07 | 174 |
| `surface_water_quality_monthly` | 2024-01-31 | 2026-07-31 | 63 |
| `surface_water_quality_quarterly` | 2024-03-31 | 2026-06-30 | 20 |

## Missing months in the requested window

- `kazhydromet:ibb_application`: missing months: 2024-01, 2024-02, 2024-06, 2024-07, 2024-08, 2024-09, 2024-10, 2024-11, 2024-12, 2025-01, 2025-02, 2025-06, 2025-07, 2025-08, 2025-09, 2025-10, 2025-11, 2025-12, 2026-01, 2026-02; missing years: none.
- `hydroposts-ibb`: missing months: 2024-01, 2024-02, 2024-03, 2024-04, 2024-05, 2024-06, 2024-07, 2024-08, 2024-09, 2024-10, 2024-11, 2024-12, 2025-01, 2025-02, 2025-03, 2025-04, 2025-05, 2025-06, 2025-07, 2025-08, 2025-09, 2025-10, 2025-11, 2025-12, 2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09; missing years: 2024, 2025, 2026.
- `kazhydromet`: missing months: 2024-01, 2024-02, 2024-06, 2024-07, 2024-08, 2024-09, 2024-10, 2024-11, 2024-12; missing years: none.
- `kegoc`: missing months: 2024-01, 2024-02, 2024-03, 2024-04, 2024-05, 2024-06, 2024-07, 2024-08, 2024-09, 2024-10, 2024-11, 2024-12, 2025-01, 2025-02, 2025-03, 2025-04, 2025-05, 2025-06, 2025-07, 2025-08, 2025-09, 2025-10, 2025-11, 2025-12, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09; missing years: 2024, 2025.

## Interpretation

Counts are distinct DWH fact records, not files. The application row contains only facts linked to registered Ili–Balkhash hydroposts. A missing month means no imported fact exists for that month; it is not filled synthetically.

Generated at `2026-09-07T18:17:44.900739+00:00`.
