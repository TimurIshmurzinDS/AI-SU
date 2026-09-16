import mimetypes
from pathlib import Path

from src.core.enums import AssetFormat
from src.ingestion.models import DetectedFormat


EXTENSION_MAP: dict[str, AssetFormat] = {
    ".csv": AssetFormat.CSV,
    ".tsv": AssetFormat.TSV,

    ".xls": AssetFormat.XLS,
    ".xlsx": AssetFormat.XLSX,

    ".json": AssetFormat.JSON,
    ".jsonl": AssetFormat.JSONL,
    ".ndjson": AssetFormat.JSONL,

    ".xml": AssetFormat.XML,

    ".html": AssetFormat.HTML,
    ".htm": AssetFormat.HTML,

    ".txt": AssetFormat.TXT,

    ".pdf": AssetFormat.PDF,
    ".doc": AssetFormat.DOC,
    ".docx": AssetFormat.DOCX,

    ".png": AssetFormat.PNG,
    ".jpg": AssetFormat.JPEG,
    ".jpeg": AssetFormat.JPEG,
    ".tif": AssetFormat.TIFF,
    ".tiff": AssetFormat.TIFF,
    ".webp": AssetFormat.WEBP,

    ".geojson": AssetFormat.GEOJSON,
    ".shp": AssetFormat.SHP,
    ".gpkg": AssetFormat.GPKG,
    ".kml": AssetFormat.KML,
    ".kmz": AssetFormat.KMZ,

    ".parquet": AssetFormat.PARQUET,

    ".zip": AssetFormat.ZIP,
    ".tar": AssetFormat.TAR,
    ".gz": AssetFormat.GZIP,
}


class FormatDetector:
    def detect(self, path: str | Path) -> DetectedFormat:
        file_path = Path(path)

        if not file_path.exists():
            raise FileNotFoundError(file_path)

        extension = file_path.suffix.lower()

        evidence: list[str] = []

        detected_format = EXTENSION_MAP.get(
            extension,
            AssetFormat.UNKNOWN,
        )

        if detected_format != AssetFormat.UNKNOWN:
            evidence.append(
                f"extension:{extension}"
            )

        mime_type = self._detect_mime(file_path)

        if mime_type:
            evidence.append(
                f"mime:{mime_type}"
            )

        magic_format = self._detect_magic_bytes(
            file_path
        )

        if magic_format is not None:
            evidence.append(
                f"magic:{magic_format.value}"
            )

            if detected_format == AssetFormat.UNKNOWN:
                detected_format = magic_format

        if detected_format == AssetFormat.UNKNOWN:
            content_format = self._sniff_text_content(
                file_path
            )

            if content_format is not None:
                detected_format = content_format
                evidence.append(
                    f"content:{content_format.value}"
                )

        confidence = self._confidence(
            detected_format,
            extension,
            magic_format,
        )

        return DetectedFormat(
            format=detected_format,
            mime_type=mime_type,
            confidence=confidence,
            evidence=evidence,
        )

    def _detect_mime(
        self,
        path: Path,
    ) -> str | None:
        try:
            import magic

            detected = magic.from_file(
                str(path),
                mime=True,
            )

            if detected:
                return detected

        except Exception:
            pass

        mime_type, _ = mimetypes.guess_type(
            str(path)
        )

        return mime_type

    def _detect_magic_bytes(
        self,
        path: Path,
    ) -> AssetFormat | None:
        with path.open("rb") as file:
            header = file.read(16)

        if header.startswith(b"%PDF"):
            return AssetFormat.PDF

        if header.startswith(
            b"\x89PNG\r\n\x1a\n"
        ):
            return AssetFormat.PNG

        if header.startswith(
            b"\xff\xd8\xff"
        ):
            return AssetFormat.JPEG

        if header.startswith(
            b"PK\x03\x04"
        ):
            # OOXML/KMZ formats also use ZIP internally.
            if path.suffix.lower() == ".docx":
                return AssetFormat.DOCX

            # Extension detection has priority.
            if path.suffix.lower() == ".xlsx":
                return AssetFormat.XLSX

            if path.suffix.lower() == ".kmz":
                return AssetFormat.KMZ

            return AssetFormat.ZIP

        if header.startswith(
            b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        ):
            if path.suffix.lower() == ".doc":
                return AssetFormat.DOC
            return AssetFormat.XLS

        return None

    def _sniff_text_content(
        self,
        path: Path,
    ) -> AssetFormat | None:
        try:
            raw = path.read_bytes()[:8192]

            text = raw.decode(
                "utf-8",
                errors="ignore",
            ).lstrip()

        except Exception:
            return None

        if not text:
            return None

        if text.startswith("{") or text.startswith("["):
            return AssetFormat.JSON

        lower = text.lower()

        if lower.startswith("<!doctype html"):
            return AssetFormat.HTML

        if lower.startswith("<html"):
            return AssetFormat.HTML

        if text.startswith("<?xml"):
            return AssetFormat.XML

        return None

    def _confidence(
        self,
        detected_format: AssetFormat,
        extension: str,
        magic_format: AssetFormat | None,
    ) -> float:
        if detected_format == AssetFormat.UNKNOWN:
            return 0.0

        extension_format = EXTENSION_MAP.get(
            extension
        )

        if (
            extension_format is not None
            and magic_format is not None
            and extension_format == magic_format
        ):
            return 1.0

        if magic_format is not None:
            return 0.95

        if extension_format is not None:
            return 0.85

        return 0.7
