from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from src.web_semantics.models import WebSemanticPreview


class WebSemanticPreviewStore:
    def __init__(
        self,
        root: str | Path = (
            "storage/web_semantics/previews"
        ),
    ):
        self.root = Path(
            root
        )

    def save(
        self,
        preview: WebSemanticPreview,
    ) -> Path:
        source_dir = (
            self.root
            / preview.source_name
        )

        source_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        stamp = (
            datetime.now(
                timezone.utc
            )
            .strftime(
                "%Y%m%dT%H%M%SZ"
            )
        )

        path = (
            source_dir
            / f"{stamp}.json"
        )

        path.write_text(
            json.dumps(
                preview.model_dump(
                    mode="json"
                ),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return path
