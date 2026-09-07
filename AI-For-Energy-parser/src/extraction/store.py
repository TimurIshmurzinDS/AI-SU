import json
from pathlib import Path

from src.core.config import settings
from src.extraction.models import ExtractedDocument


class ExtractedStore:
    def __init__(
        self,
        root: Path | None = None,
    ):
        self.root = (
            root
            or settings.extracted_dir
        )

        self.root.mkdir(
            parents=True,
            exist_ok=True,
        )

    def save(
        self,
        document: ExtractedDocument,
    ) -> Path:
        target_dir = (
            self.root
            / document.asset_id
        )

        target_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        path = (
            target_dir
            / "document.json"
        )

        path.write_text(
            json.dumps(
                document.model_dump(
                    mode="json"
                ),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return path

    def load(
        self,
        asset_id: str,
    ) -> ExtractedDocument:
        path = (
            self.root
            / asset_id
            / "document.json"
        )

        if not path.exists():
            raise FileNotFoundError(
                f"Extracted document not found "
                f"for asset {asset_id}: {path}"
            )

        data = json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )

        return (
            ExtractedDocument
            .model_validate(data)
        )
