from __future__ import annotations

from pathlib import Path
from typing import Any

from .enums import SourceType


class SourceDetector:

    FILE_MAPPING = {
        ".pdf": SourceType.PDF,
        ".csv": SourceType.CSV,
        ".xlsx": SourceType.XLSX,
        ".xls": SourceType.XLSX,
        ".json": SourceType.JSON,
    }


    def detect_file(
        self,
        path: str | Path,
    ) -> SourceType:

        suffix = (
            Path(path)
            .suffix
            .lower()
        )

        return self.FILE_MAPPING.get(
            suffix,
            SourceType.UNKNOWN,
        )


    def detect_payload(
        self,
        payload: Any,
    ) -> SourceType:

        if not isinstance(
            payload,
            dict,
        ):
            return SourceType.UNKNOWN


        # ----------------------------------------
        # Sensor batch
        # ----------------------------------------

        if (
            "sensor_id" in payload
            and
            "measurements" in payload
        ):
            return (
                SourceType.SENSOR_BATCH
            )


        # ----------------------------------------
        # Isolation Forest / anomaly model
        # ----------------------------------------

        if (
            "anomaly_score" in payload
            and
            "is_anomaly" in payload
        ):
            return SourceType.ANOMALY


        # ----------------------------------------
        # Forecast model
        # ----------------------------------------

        if (
            "forecast_for" in payload
            and
            "model_name" in payload
            and
            "value" in payload
        ):
            return SourceType.FORECAST


        return SourceType.JSON
