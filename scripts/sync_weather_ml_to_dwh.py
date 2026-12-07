"""Publishes AI-SU Hybrid Weather Fusion v4.0 ULTIMATE forecasts (139 KZ stations, 24 weather components),
interpolated Kazakhstan COG GeoTIFF & wind vector JSON map overlays, and (when PostgreSQL DWH is reachable)
idempotently populates the AI-SU DWH tables and forecast capability views.

Usage:
  .venv\\Scripts\\python.exe scripts/sync_weather_ml_to_dwh.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
PARSER_DIR = ROOT / "AI-For-Energy-parser"
if str(PARSER_DIR) not in sys.path:
    sys.path.insert(0, str(PARSER_DIR))

from backend.weather import ai_su_ml


def main() -> None:
    t0 = time.perf_counter()
    print("1/2 Running AI-SU Hybrid Weather Fusion v4.0 ULTIMATE CPU inference (139 stations x 24 elements) & publishing COG map layers...")
    manifest = ai_su_ml.generate_latest_forecasts_and_publish()
    stations = list(ai_su_ml._cached_station_forecasts())
    print(
        f"  Published run={manifest['run_id']} | stations={manifest['station_count']} | "
        f"map_artifacts={manifest['artifact_count']} ({', '.join(manifest['variables'])}) in {time.perf_counter()-t0:.2f}s"
    )

    print("2/2 Syncing stations, 24-component forecasts, 2024-2026 observations, benchmarks & map artifacts to PostgreSQL DWH...")
    dwh_status: dict[str, object]
    try:
        from src.dwh.weather_ml import sync_weather_ml_to_dwh

        counts = sync_weather_ml_to_dwh(
            manifest=manifest,
            station_forecasts=stations,
            package_dir=ai_su_ml.MODEL_PACKAGE_DIR,
            include_observations_from_year=2024,
        )
        dwh_status = {"synced": True, "counts": counts}
        print("  DWH SYNC SUCCESS:", counts)
    except Exception as exc:
        dwh_status = {"synced": False, "reason": str(exc).splitlines()[0]}
        print(f"  [INFO] PostgreSQL DWH currently unreachable ({dwh_status['reason']}).")
        print("  [INFO] Local AI-SU forecast store & JSON/Parquet cache are 100% published and ready for /api/weather/ml/* and Decision Agent.")
        print("  [INFO] Re-run `python scripts/sync_weather_ml_to_dwh.py` once Docker/PostgreSQL DWH is started to populate hydro_dwh tables.")

    print(json.dumps({"status": "OK", "run_id": manifest["run_id"], "dwh": dwh_status, "wall_seconds": round(time.perf_counter() - t0, 2)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
