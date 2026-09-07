from __future__ import annotations

from pathlib import Path
from typing import Any

from .detector import SourceDetector
from .enums import SourceType

from .knowledge_mapper import (
    KnowledgeMapper,
)

from .normalizer import (
    PayloadNormalizer,
)

from .schemas import (
    KnowledgeCandidate,
)

from .parsers.csv_parser import (
    CSVParser,
)

from .parsers.excel_parser import (
    ExcelParser,
)

from .parsers.json_parser import (
    JSONParser,
)

from .parsers.sensor_parser import (
    SensorBatchParser,
)

from .parsers.forecast_parser import (
    ForecastParser,
)

from .parsers.anomaly_parser import (
    AnomalyParser,
)


class IngestionOrchestrator:

    def __init__(self):
        self.detector = (
            SourceDetector()
        )

        self.normalizer = (
            PayloadNormalizer()
        )

        self.mapper = (
            KnowledgeMapper()
        )

        self.parsers = {
            SourceType.CSV:
                CSVParser(),

            SourceType.XLSX:
                ExcelParser(),

            SourceType.JSON:
                JSONParser(),

            SourceType.SENSOR_BATCH:
                SensorBatchParser(),

            SourceType.FORECAST:
                ForecastParser(),

            SourceType.ANOMALY:
                AnomalyParser(),
        }


    def ingest_file(
        self,
        path: str | Path,
    ) -> KnowledgeCandidate:

        source_type = (
            self.detector
            .detect_file(path)
        )

        if (
            source_type
            ==
            SourceType.PDF
        ):
            raise NotImplementedError(
                "PDF parser will be added "
                "in the LLM/document stage."
            )


        parser = self.parsers.get(
            source_type
        )

        if parser is None:
            raise ValueError(
                f"Unsupported source: "
                f"{source_type}"
            )


        parsed = parser.parse_file(
            path
        )

        normalized = (
            self.normalizer
            .normalize(parsed)
        )

        return self.mapper.map(
            normalized
        )


    def ingest_payload(
        self,
        payload: Any,
    ) -> KnowledgeCandidate:

        source_type = (
            self.detector
            .detect_payload(
                payload
            )
        )

        parser = self.parsers.get(
            source_type
        )

        if parser is None:
            raise ValueError(
                f"Unsupported payload: "
                f"{source_type}"
            )


        parsed = (
            parser.parse_payload(
                payload
            )
        )

        normalized = (
            self.normalizer
            .normalize(parsed)
        )

        return self.mapper.map(
            normalized
        )
