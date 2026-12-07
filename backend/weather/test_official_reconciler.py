from __future__ import annotations

from backend.weather.official_reconciler import (
    compute_official_consensus,
    reconcile_station_forecast,
)


def _sample_station():
    return {
        "station_id": "36870",
        "station_name": "Алматы (Камен.плато)",
        "latitude": 43.2,
        "longitude": 76.9,
        "valid_date_24h": "2026-12-08",
        "valid_date_48h": "2026-12-09",
        "valid_date_72h": "2026-12-10",
        "tavg_24h_c": -2.0,
        "tavg_48h_c": 1.0,
        "tavg_72h_c": 4.0,
        "tmin_24h_c": -5.0,
        "tmax_24h_c": 1.0,
        "prcp_24h_mm": 0.0,
        "daily_7d": [
            {"date": "2026-12-07", "tavg_c": -3.0, "tmin_c": -6.0, "tmax_c": 0.0, "prcp_mm": 0.0},
            {"date": "2026-12-08", "tavg_c": -2.0, "tmin_c": -5.0, "tmax_c": 1.0, "prcp_mm": 0.0},
            {"date": "2026-12-09", "tavg_c": 1.0, "tmin_c": -2.0, "tmax_c": 4.0, "prcp_mm": 0.0},
            {"date": "2026-12-10", "tavg_c": 4.0, "tmin_c": 1.0, "tmax_c": 7.0, "prcp_mm": 0.0},
        ],
    }


def test_reconciler_detects_trend_reversal_and_nudges_toward_official_consensus():
    station = _sample_station()
    # ML predicts warming (-3 -> -2 -> +1 -> +4), but official ECMWF/GFS/ICON agree on sharp cold snap!
    official = {
        "ecmwf_ifs025": {
            "2026-12-07": {"tavg_c": -3.2, "tmin_c": -6.0, "tmax_c": -0.5, "prcp_mm": 0.0},
            "2026-12-08": {"tavg_c": -8.0, "tmin_c": -11.0, "tmax_c": -5.0, "prcp_mm": 6.0},
            "2026-12-09": {"tavg_c": -11.0, "tmin_c": -14.0, "tmax_c": -8.0, "prcp_mm": 3.0},
            "2026-12-10": {"tavg_c": -9.0, "tmin_c": -12.0, "tmax_c": -6.0, "prcp_mm": 0.0},
        },
        "gfs_seamless": {
            "2026-12-07": {"tavg_c": -3.0, "tmin_c": -5.8, "tmax_c": -0.2, "prcp_mm": 0.0},
            "2026-12-08": {"tavg_c": -7.6, "tmin_c": -10.5, "tmax_c": -4.8, "prcp_mm": 5.5},
            "2026-12-09": {"tavg_c": -10.4, "tmin_c": -13.5, "tmax_c": -7.5, "prcp_mm": 2.5},
            "2026-12-10": {"tavg_c": -8.8, "tmin_c": -11.8, "tmax_c": -5.8, "prcp_mm": 0.0},
        },
        "icon_seamless": {
            "2026-12-07": {"tavg_c": -2.9, "tmin_c": -5.5, "tmax_c": 0.0, "prcp_mm": 0.0},
            "2026-12-08": {"tavg_c": -7.8, "tmin_c": -10.8, "tmax_c": -5.0, "prcp_mm": 5.0},
            "2026-12-09": {"tavg_c": -10.8, "tmin_c": -13.8, "tmax_c": -7.8, "prcp_mm": 2.0},
            "2026-12-10": {"tavg_c": -9.2, "tmin_c": -12.2, "tmax_c": -6.2, "prcp_mm": 0.0},
        },
    }

    updated, audit = reconcile_station_forecast(station, official)
    assert audit["status"] == "TREND_CORRECTED"
    assert audit["trend_corrections"] >= 2
    # Forecast must be pulled strongly downward toward the official cold snap, and retain raw_ml_tavg_c audit!
    assert updated["tavg_24h_c"] < -5.5
    assert updated["tavg_48h_c"] < -5.0
    assert updated["prcp_24h_mm"] >= 2.0
    assert updated["daily_7d"][1]["raw_ml_tavg_c"] == -2.0
    assert updated["daily_7d"][1]["tmin_c"] < updated["daily_7d"][1]["tavg_c"] < updated["daily_7d"][1]["tmax_c"]


def test_reconciler_keeps_aligned_ml_untouched():
    station = _sample_station()
    official = {
        "ecmwf_ifs025": {
            "2026-12-07": {"tavg_c": -3.1, "tmin_c": -6.0, "tmax_c": 0.0, "prcp_mm": 0.0},
            "2026-12-08": {"tavg_c": -2.2, "tmin_c": -5.0, "tmax_c": 1.0, "prcp_mm": 0.0},
            "2026-12-09": {"tavg_c": 0.8, "tmin_c": -2.0, "tmax_c": 4.0, "prcp_mm": 0.0},
            "2026-12-10": {"tavg_c": 3.7, "tmin_c": 1.0, "tmax_c": 7.0, "prcp_mm": 0.0},
        },
    }
    updated, audit = reconcile_station_forecast(station, official)
    assert audit["status"] == "ALIGNED"
    assert audit["days_adjusted"] == 0
    assert updated["tavg_24h_c"] == -2.0
    assert compute_official_consensus(official, "2026-12-08")["tavg_c"] == -2.2
