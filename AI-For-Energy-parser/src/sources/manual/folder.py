from __future__ import annotations

from pathlib import Path

from src.core.enums import AssetFormat
from src.ingestion.service import IngestionService


class FolderIngestionService:
    def __init__(self):
        self.ingestion = IngestionService()

    def iter_files(
        self,
        root: str | Path,
        *,
        recursive: bool = True,
    ):
        path = Path(root).resolve()

        if not path.exists():
            raise FileNotFoundError(path)

        if not path.is_dir():
            raise ValueError(f"Not a directory: {path}")

        iterator = path.rglob("*") if recursive else path.glob("*")

        for child in sorted(iterator):
            if child.is_file():
                yield child

    def ingest_folder(
        self,
        root: str | Path,
        *,
        recursive: bool = True,
        parse: bool = True,
        max_files: int | None = None,
    ) -> list[dict]:
        results = []

        for index, file_path in enumerate(
            self.iter_files(root, recursive=recursive),
            start=1,
        ):
            if max_files is not None and max_files > 0 and index > max_files:
                break

            try:
                inspection = self.ingestion.inspect_local_file(file_path)

                if inspection["detected_format"] == AssetFormat.UNKNOWN.value:
                    results.append(
                        {
                            "path": str(file_path),
                            "status": "unsupported",
                            "format": "unknown",
                            "error": None,
                        }
                    )
                    continue

                if parse:
                    result = self.ingestion.ingest_and_parse(file_path)
                    results.append(
                        {
                            "path": str(file_path),
                            "status": "parsed",
                            "format": result["asset"].detected_format.value,
                            "asset_id": result["asset"].asset_id,
                            "parser": result["document"].parser_name,
                            "valid": result["validation"].valid,
                            "error": None,
                        }
                    )
                else:
                    asset = self.ingestion.ingest_local_file(file_path)
                    results.append(
                        {
                            "path": str(file_path),
                            "status": "ingested",
                            "format": asset.detected_format.value,
                            "asset_id": asset.asset_id,
                            "error": None,
                        }
                    )

            except Exception as exc:
                results.append(
                    {
                        "path": str(file_path),
                        "status": "failed",
                        "format": None,
                        "error": str(exc),
                    }
                )

        return results
