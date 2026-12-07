"""CLI runner: parse official ECMWF/GFS/ICON forecasts + WMO METAR observations
and automatically reconcile/nudge AI-SU ML station forecasts when level or trend diverges.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.weather import ai_su_ml
from backend.weather.official_reconciler import reconcile_forecast_store


def main() -> int:
    summary = reconcile_forecast_store(ai_su_ml.ML_STORE_DIR)
    print(
        f"Reconciled {summary['total_stations']} stations | "
        f"adjusted={summary['stations_adjusted']} | "
        f"trend_corrected={summary['stations_trend_corrected']} | "
        f"metar_fetched={summary['metar_stations_fetched']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
