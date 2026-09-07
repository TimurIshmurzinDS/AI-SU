import json

from .service import (
    KnowledgeIngestionService,
)


service = (
    KnowledgeIngestionService()
)


def print_result(
    title,
    result,
):
    print()
    print("=" * 80)
    print(title)
    print("=" * 80)

    print(
        json.dumps(
            result.model_dump(
                mode="json"
            ),
            ensure_ascii=False,
            indent=2,
        )
    )


# ============================================================
# Sensor batch
# ============================================================

sensor_batch = {
    "sensor_id":
        "water_sensor_017",

    "asset_id":
        "IleRiver",

    "measurements": [
        {
            "timestamp":
                "2026-08-19T16:00:00+05:00",

            "metric":
                "water_level",

            "value":
                4.72,

            "unit":
                "m",
        },

        {
            "timestamp":
                "2026-08-19T16:01:00+05:00",

            "metric":
                "water_level",

            "value":
                4.76,

            "unit":
                "m",
        },
    ],
}


result = (
    service.ingest_payload(
        sensor_batch
    )
)

print_result(
    "AGENT #1 / SENSOR BATCH",
    result,
)


# ============================================================
# Isolation Forest
# ============================================================

anomaly = {
    "model_name":
        "isolation_forest_water",

    "model_version":
        "1.0.0",

    "entity_id":
        "IleRiver",

    "metric":
        "water_level",

    "timestamp":
        "2026-08-19T16:05:00+05:00",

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
    service.ingest_payload(
        anomaly
    )
)

print_result(
    "AGENT #1 / ANOMALY",
    result,
)


# ============================================================
# Forecast
# ============================================================

forecast = {
    "model_name":
        "water_level_forecaster",

    "model_version":
        "1.0.0",

    "entity_id":
        "IleRiver",

    "metric":
        "water_level",

    "generated_at":
        "2026-08-19T16:00:00+05:00",

    "forecast_for":
        "2026-08-20T16:00:00+05:00",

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
    service.ingest_payload(
        forecast
    )
)

print_result(
    "AGENT #1 / FORECAST",
    result,
)
