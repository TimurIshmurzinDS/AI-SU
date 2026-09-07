import json

from backend.ingestion.orchestrator import (
    IngestionOrchestrator,
)


orchestrator = (
    IngestionOrchestrator()
)


# ========================================================
# 1. SENSOR BATCH
# ========================================================

sensor_batch = {
    "sensor_id":
        "water_sensor_017",

    "asset_id":
        "reservoir_42",

    "measurements": [
        {
            "timestamp":
                "2026-08-19T15:00:00+05:00",

            "metric":
                "water_level",

            "value":
                4.72,

            "unit":
                "m",
        },

        {
            "timestamp":
                "2026-08-19T15:01:00+05:00",

            "metric":
                "water_level",

            "value":
                4.75,

            "unit":
                "m",
        },
    ],
}


result = (
    orchestrator.ingest_payload(
        sensor_batch
    )
)


print()
print("=" * 70)
print("SENSOR")
print("=" * 70)

print(
    json.dumps(
        result.model_dump(
            mode="json"
        ),
        ensure_ascii=False,
        indent=2,
    )
)


# ========================================================
# 2. ISOLATION FOREST
# ========================================================

anomaly = {
    "model_name":
        "isolation_forest_water",

    "model_version":
        "1.0.0",

    "entity_id":
        "reservoir_42",

    "metric":
        "water_level",

    "timestamp":
        "2026-08-19T15:05:00+05:00",

    "anomaly_score":
        -0.71,

    "is_anomaly":
        True,

    "value":
        4.91,

    "unit":
        "m",
}


result = (
    orchestrator.ingest_payload(
        anomaly
    )
)


print()
print("=" * 70)
print("ANOMALY")
print("=" * 70)

print(
    json.dumps(
        result.model_dump(
            mode="json"
        ),
        ensure_ascii=False,
        indent=2,
    )
)


# ========================================================
# 3. FORECAST
# ========================================================

forecast = {
    "model_name":
        "water_level_forecaster",

    "model_version":
        "1.0.0",

    "entity_id":
        "reservoir_42",

    "metric":
        "water_level",

    "generated_at":
        "2026-08-19T15:00:00+05:00",

    "forecast_for":
        "2026-08-20T15:00:00+05:00",

    "value":
        4.31,

    "unit":
        "m",

    "lower_bound":
        4.12,

    "upper_bound":
        4.49,
}


result = (
    orchestrator.ingest_payload(
        forecast
    )
)


print()
print("=" * 70)
print("FORECAST")
print("=" * 70)

print(
    json.dumps(
        result.model_dump(
            mode="json"
        ),
        ensure_ascii=False,
        indent=2,
    )
)
