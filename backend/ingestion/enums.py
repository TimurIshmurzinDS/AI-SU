from enum import Enum


class SourceType(str, Enum):
    PDF = "pdf"
    CSV = "csv"
    XLSX = "xlsx"
    JSON = "json"

    SENSOR_BATCH = "sensor_batch"
    FORECAST = "forecast"
    ANOMALY = "anomaly"

    UNKNOWN = "unknown"


class KnowledgeEventType(str, Enum):
    DOCUMENT = "document"
    TABLE = "table"

    MEASUREMENT = "measurement"
    MEASUREMENT_BATCH = "measurement_batch"

    FORECAST = "forecast"
    ANOMALY = "anomaly"

    EXTRACTED_FACT = "extracted_fact"

    UNKNOWN = "unknown"
