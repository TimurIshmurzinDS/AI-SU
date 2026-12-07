"""Idempotent DWH loader for AI-SU Hybrid Weather Fusion v4.0 ULTIMATE:
  1. dim_weather_ml_station (139 Kazakhstan weather stations)
  2. fact_weather_ml_daily_observation (recent/historical cleaned daily meteorological observations)
  3. fact_weather_ml_forecast_daily (24-component station forecasts + calibrated hazard probabilities)
  4. fact_weather_ml_benchmark_metric (verified Test 2025-2026 audit metrics)
  5. dim_forecast_model / dim_forecast_variable / fact_forecast_run / fact_forecast_artifact
     (registers ai_su_fusion_v4 COG GeoTIFF & wind vector JSON for the existing AI-SU Map WeatherToolbox)
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.schema import WEATHER_ML_SCHEMA_SQL


_VARIABLE_CATALOG: dict[str, tuple[str, str, str, list[str], bool, str]] = {
    "air_temperature_2m": ("AI-SU 2 m air temperature", "scalar", "degC", ["2_m_above_ground"], False, "AI-SU Hybrid Fusion v4.0 +24/+48/+72h air temperature (MAE 1.286°C All-KZ, 1.130°C Basin)."),
    "precipitation_accumulation": ("AI-SU 24h precipitation", "scalar", "mm", ["surface"], True, "AI-SU v4.0 24h quantitative precipitation forecast (mm)."),
    "relative_humidity": ("AI-SU relative humidity", "scalar", "%", ["2_m_above_ground"], False, "AI-SU v4.0 +24h relative humidity forecast (R² 73.45%)."),
    "mean_sea_level_pressure": ("AI-SU atmospheric pressure", "scalar", "hPa", ["mean_sea_level"], False, "AI-SU v4.0 +24h sea-level pressure forecast (MAE 2.07 hPa, Skill +49.5%)."),
    "cloud_total": ("AI-SU cloud cover probability", "scalar", "%", ["entire_atmosphere"], False, "AI-SU v4.0 calibrated non-clear sky probability (%)."),
    "snow_depth": ("AI-SU snowfall phase probability", "scalar", "m", ["surface"], False, "AI-SU v4.0 calibrated snowfall phase probability (0..1)."),
    "wind_10m": ("AI-SU 10 m wind speed", "vector", "m s-1", ["10_m_above_ground"], False, "AI-SU v4.0 +24h wind speed forecast (MAE 0.884 m/s)."),
}


def ensure_weather_ml_schema(config: DWHConfig | None = None) -> None:
    db_config = config or DWHConfig.from_env()
    with connect(db_config) as conn:
        with conn.cursor() as cur:
            cur.execute(WEATHER_ML_SCHEMA_SQL)
        conn.commit()


def sync_weather_ml_to_dwh(
    *,
    manifest: dict[str, Any],
    station_forecasts: list[dict[str, Any]],
    package_dir: Path,
    include_observations_from_year: int = 2024,
    config: DWHConfig | None = None,
) -> dict[str, int]:
    """Idempotently populate DWH tables and register ai_su_fusion_v4 in forecast capabilities."""
    db_config = config or DWHConfig.from_env()
    ensure_weather_ml_schema(db_config)

    counts = {
        "stations": 0,
        "forecasts": 0,
        "benchmarks": 0,
        "observations": 0,
        "forecast_artifacts": 0,
    }

    with connect(db_config) as conn:
        try:
            with conn.cursor() as cur:
                # 1. Upsert dim_weather_ml_station
                for st in station_forecasts:
                    cur.execute(
                        """
                        INSERT INTO dim_weather_ml_station (
                            station_id, wmo_id, station_name, region_ru, macro_region,
                            source_network, in_balkhash_alakol_basin, latitude, longitude, elevation_m
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (station_id) DO UPDATE SET
                            wmo_id = EXCLUDED.wmo_id,
                            station_name = EXCLUDED.station_name,
                            region_ru = EXCLUDED.region_ru,
                            macro_region = EXCLUDED.macro_region,
                            source_network = EXCLUDED.source_network,
                            in_balkhash_alakol_basin = EXCLUDED.in_balkhash_alakol_basin,
                            latitude = EXCLUDED.latitude,
                            longitude = EXCLUDED.longitude,
                            elevation_m = EXCLUDED.elevation_m,
                            updated_at = NOW()
                        """,
                        (
                            st["station_id"], st.get("wmo_id"), st["station_name"], st["region_ru"],
                            st["macro_region"], st["source_network"], bool(st["in_balkhash_alakol_basin"]),
                            st["latitude"], st["longitude"], st.get("elevation_m"),
                        ),
                    )
                    counts["stations"] += 1

                # 2. Upsert fact_weather_ml_forecast_daily
                for st in station_forecasts:
                    cur.execute(
                        """
                        INSERT INTO fact_weather_ml_forecast_daily (
                            run_id, model_version, station_id, base_date, valid_date_24h,
                            tavg_24h_c, tavg_48h_c, tavg_72h_c, tmin_24h_c, tmax_24h_c,
                            wspd_24h_ms, pres_24h_hpa, rhum_24h_pct, dwpt_24h_c, prcp_24h_mm,
                            precip_phase_24h, p_dry, p_rain, p_sleet, p_snow,
                            sky_state_24h, p_sky_clear, p_sky_cloudy, p_sky_wet_fog,
                            p_frost, p_precip_01mm, p_heavy_precip_5mm, p_strong_wind_10ms,
                            p_heat_30c, p_heat_35c, p_cold_m20c, p_cold_m25c,
                            p_fog, p_icing, p_blizzard, p_gale_15ms,
                            alert_count, active_alerts
                        ) VALUES (
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s::jsonb
                        )
                        ON CONFLICT (run_id, station_id) DO UPDATE SET
                            tavg_24h_c = EXCLUDED.tavg_24h_c,
                            tavg_48h_c = EXCLUDED.tavg_48h_c,
                            tavg_72h_c = EXCLUDED.tavg_72h_c,
                            tmin_24h_c = EXCLUDED.tmin_24h_c,
                            tmax_24h_c = EXCLUDED.tmax_24h_c,
                            wspd_24h_ms = EXCLUDED.wspd_24h_ms,
                            pres_24h_hpa = EXCLUDED.pres_24h_hpa,
                            rhum_24h_pct = EXCLUDED.rhum_24h_pct,
                            dwpt_24h_c = EXCLUDED.dwpt_24h_c,
                            prcp_24h_mm = EXCLUDED.prcp_24h_mm,
                            precip_phase_24h = EXCLUDED.precip_phase_24h,
                            active_alerts = EXCLUDED.active_alerts,
                            alert_count = EXCLUDED.alert_count,
                            updated_at = NOW()
                        """,
                        (
                            st["run_id"], st["model_version"], st["station_id"], st["base_date"], st["valid_date_24h"],
                            st.get("tavg_24h_c"), st.get("tavg_48h_c"), st.get("tavg_72h_c"), st.get("tmin_24h_c"), st.get("tmax_24h_c"),
                            st.get("wspd_24h_ms"), st.get("pres_24h_hpa"), st.get("rhum_24h_pct"), st.get("dwpt_24h_c"), st.get("prcp_24h_mm"),
                            st.get("precip_phase_24h"), st.get("p_dry"), st.get("p_rain"), st.get("p_sleet"), st.get("p_snow"),
                            st.get("sky_state_24h"), st.get("p_sky_clear"), st.get("p_sky_cloudy"), st.get("p_sky_wet_fog"),
                            st.get("p_frost"), st.get("p_precip_01mm"), st.get("p_heavy_precip_5mm"), st.get("p_strong_wind_10ms"),
                            st.get("p_heat_30c"), st.get("p_heat_35c"), st.get("p_cold_m20c"), st.get("p_cold_m25c"),
                            st.get("p_fog"), st.get("p_icing"), st.get("p_blizzard"), st.get("p_gale_15ms"),
                            st.get("alert_count", 0), json.dumps(st.get("active_alerts") or [], ensure_ascii=False),
                        ),
                    )
                    counts["forecasts"] += 1

                # 3. Upsert verified Test 2025-2026 benchmarks into fact_weather_ml_benchmark_metric
                bench_files = [
                    ("regression_core", "all_kz_regression_metrics_2025_2026.csv"),
                    ("classification_core", "all_kz_classification_metrics_2025_2026.csv"),
                    ("per_region_temp", "all_kz_per_region_metrics_2025_2026.csv"),
                    ("precip_phase_4class", "all_kz_precip_phase_4class_metrics_2025_2026.csv"),
                    ("spectrum_regression", "all_kz_full_spectrum_regression_2025_2026.csv"),
                    ("spectrum_hazards", "all_kz_full_spectrum_hazards_2025_2026.csv"),
                    ("moe_temperature", "moe_regional_temperature_comparison_2025_2026.csv"),
                    ("moe_classification", "moe_regional_classification_comparison_2025_2026.csv"),
                ]
                for suite_name, fname in bench_files:
                    p = package_dir / fname
                    if not p.is_file():
                        continue
                    bdf = pd.read_csv(p)
                    for idx, r in bdf.iterrows():
                        key = f"{suite_name}:{idx}"
                        payload = json.loads(r.to_json(force_ascii=False))
                        cur.execute(
                            """
                            INSERT INTO fact_weather_ml_benchmark_metric (
                                metric_key, model_version, benchmark_suite, payload
                            ) VALUES (%s, %s, %s, %s::jsonb)
                            ON CONFLICT (metric_key) DO UPDATE SET
                                model_version = EXCLUDED.model_version,
                                payload = EXCLUDED.payload,
                                updated_at = NOW()
                            """,
                            (key, manifest["model_version"], suite_name, json.dumps(payload, ensure_ascii=False)),
                        )
                        counts["benchmarks"] += 1

                # 4. Upsert recent daily observations (2024-2026) into fact_weather_ml_daily_observation
                obs_path = package_dir / "all_kz_weather_labeled_daily.parquet"
                known_station_ids = {str(st["station_id"]) for st in station_forecasts}
                if obs_path.is_file():
                    cols = ["station_id", "date", "tavg", "tmin", "tmax", "prcp", "wspd", "pres", "ev_rhum_late", "ev_dwpt_late", "ev_coco_late"]
                    odf = pd.read_parquet(obs_path, columns=[c for c in cols])
                    odf["date"] = pd.to_datetime(odf["date"])
                    odf = odf[
                        (odf["date"].dt.year >= include_observations_from_year)
                        & (odf["station_id"].astype(str).isin(known_station_ids))
                    ].copy()
                    rows_obs = [
                        (
                            str(r.station_id), r.date.date(),
                            None if pd.isna(r.tavg) else float(r.tavg),
                            None if pd.isna(r.tmin) else float(r.tmin),
                            None if pd.isna(r.tmax) else float(r.tmax),
                            None if pd.isna(r.prcp) else float(r.prcp),
                            None if pd.isna(r.wspd) else float(r.wspd),
                            None if pd.isna(r.pres) else float(r.pres),
                            None if pd.isna(r.ev_rhum_late) else float(r.ev_rhum_late),
                            None if pd.isna(r.ev_dwpt_late) else float(r.ev_dwpt_late),
                            None if pd.isna(r.ev_coco_late) else int(r.ev_coco_late),
                        )
                        for r in odf.itertuples(index=False)
                    ]
                    cur.executemany(
                        """
                        INSERT INTO fact_weather_ml_daily_observation (
                            station_id, obs_date, tavg_c, tmin_c, tmax_c, prcp_mm,
                            wspd_ms, pres_hpa, rhum_evening_pct, dwpt_evening_c, wmo_coco_evening
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (station_id, obs_date) DO UPDATE SET
                            tavg_c = EXCLUDED.tavg_c,
                            tmin_c = EXCLUDED.tmin_c,
                            tmax_c = EXCLUDED.tmax_c,
                            prcp_mm = EXCLUDED.prcp_mm,
                            wspd_ms = EXCLUDED.wspd_ms,
                            pres_hpa = EXCLUDED.pres_hpa,
                            rhum_evening_pct = EXCLUDED.rhum_evening_pct,
                            dwpt_evening_c = EXCLUDED.dwpt_evening_c,
                            wmo_coco_evening = EXCLUDED.wmo_coco_evening
                        """,
                        rows_obs,
                    )
                    counts["observations"] = len(rows_obs)

                # 5. Register ai_su_fusion_v4 in existing forecast map tables (dim_forecast_model / fact_forecast_run / fact_forecast_artifact)
                model_id = manifest["model_id"]
                cur.execute(
                    """
                    INSERT INTO dim_forecast_model (
                        model_id, label, provider, source_url, cycles_utc,
                        spatial_resolution_degrees, licence
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (model_id) DO UPDATE SET
                        label = EXCLUDED.label,
                        provider = EXCLUDED.provider,
                        updated_at = NOW()
                    """,
                    (
                        model_id, manifest["label"], manifest["provider"],
                        "internal://ai-su/weather-fusion-v4-ultimate", [0],
                        float(manifest.get("spatial_resolution_degrees") or 0.25),
                        "AI-SU internal ML/DL research model (Kazhydromet + Meteostat + NASA POWER).",
                    ),
                )
                for var_id in manifest.get("variables") or []:
                    lbl, kind, units, levels, accum, desc = _VARIABLE_CATALOG.get(
                        var_id, (var_id, "scalar", "1", ["surface"], False, "AI-SU ML variable")
                    )
                    cur.execute(
                        """
                        INSERT INTO dim_forecast_variable (
                            model_id, variable_id, label, kind, canonical_units,
                            levels, accumulation, explicit_lightning, description
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (model_id, variable_id) DO UPDATE SET
                            label = EXCLUDED.label,
                            canonical_units = EXCLUDED.canonical_units,
                            description = EXCLUDED.description,
                            updated_at = NOW()
                        """,
                        (model_id, var_id, lbl, kind, units, levels, accum, False, desc),
                    )
                run_time = datetime.fromisoformat(manifest["run_time"].replace("Z", "+00:00"))
                generated_at = datetime.fromisoformat(manifest["generated_at"].replace("Z", "+00:00"))
                vts = [datetime.fromisoformat(a["valid_time"].replace("Z", "+00:00")) for a in manifest["artifacts"]]
                cur.execute(
                    """
                    INSERT INTO fact_forecast_run (
                        run_id, model_id, run_time, discovered_at, status,
                        available_from, available_to, lead_hours, variable_ids,
                        gaps, source_url, metadata
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    ON CONFLICT (run_id) DO UPDATE SET
                        discovered_at = EXCLUDED.discovered_at,
                        status = EXCLUDED.status,
                        available_from = EXCLUDED.available_from,
                        available_to = EXCLUDED.available_to,
                        lead_hours = EXCLUDED.lead_hours,
                        variable_ids = EXCLUDED.variable_ids,
                        metadata = EXCLUDED.metadata,
                        updated_at = NOW()
                    """,
                    (
                        manifest["run_id"], model_id, run_time, generated_at, "complete",
                        min(vts), max(vts), list(manifest["lead_hours"]), list(manifest["variables"]),
                        [], "internal://ai-su/weather-fusion-v4-ultimate",
                        json.dumps({"model_version": manifest["model_version"], "station_count": manifest["station_count"]}),
                    ),
                )
                for art in manifest["artifacts"]:
                    cur.execute(
                        """
                        INSERT INTO fact_forecast_artifact (
                            artifact_id, asset_id, run_id, model_id, variable_id,
                            level, valid_time, artifact_uri, sha256, artifact_format,
                            processing_profile, canonical_units, source_units,
                            source_url, extent, statistics, metadata
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb
                        )
                        ON CONFLICT (artifact_id) DO UPDATE SET
                            artifact_uri = EXCLUDED.artifact_uri,
                            sha256 = EXCLUDED.sha256,
                            statistics = EXCLUDED.statistics,
                            updated_at = NOW()
                        """,
                        (
                            art["artifact_id"], art["asset_id"], art["run_id"], art["model_id"],
                            art["variable_id"], art["level"],
                            datetime.fromisoformat(art["valid_time"].replace("Z", "+00:00")),
                            art["artifact_uri"], art["sha256"], art["artifact_format"],
                            art["processing_profile"], art["canonical_units"], art["source_units"],
                            "internal://ai-su/weather-fusion-v4-ultimate",
                            json.dumps(art.get("extent") or {}),
                            json.dumps(art.get("statistics") or {}),
                            json.dumps({"lead_hours": art.get("lead_hours")}),
                        ),
                    )
                    counts["forecast_artifacts"] += 1

            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return counts
