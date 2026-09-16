from enum import StrEnum


class SourceOrigin(StrEnum):
    MANUAL = "manual"
    LOCAL_FILE = "local_file"
    AUTO_DOWNLOAD = "auto_download"
    API = "api"
    CRAWLER = "crawler"


class AssetFormat(StrEnum):
    UNKNOWN = "unknown"

    CSV = "csv"
    TSV = "tsv"

    XLS = "xls"
    XLSX = "xlsx"

    JSON = "json"
    JSONL = "jsonl"
    XML = "xml"

    HTML = "html"
    TXT = "txt"

    PDF = "pdf"
    DOC = "doc"
    DOCX = "docx"

    PNG = "png"
    JPEG = "jpeg"
    TIFF = "tiff"
    WEBP = "webp"

    GEOJSON = "geojson"
    SHP = "shp"
    GPKG = "gpkg"
    KML = "kml"
    KMZ = "kmz"

    PARQUET = "parquet"

    ZIP = "zip"
    TAR = "tar"
    GZIP = "gzip"


class IngestionStatus(StrEnum):
    RECEIVED = "received"
    RAW_SAVED = "raw_saved"
    DETECTED = "detected"
    EXTRACTED = "extracted"
    PROFILED = "profiled"
    MAPPED = "mapped"
    NORMALIZED = "normalized"
    VALIDATED = "validated"
    SILVER_READY = "silver_ready"

    NEEDS_REVIEW = "needs_review"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"
    QUARANTINED = "quarantined"
