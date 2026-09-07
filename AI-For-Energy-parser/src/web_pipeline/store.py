from __future__ import annotations

import json
from pathlib import Path

from src.web_pipeline.models import WebPipelineRun


class WebPipelineStore:
    def __init__(
        self,
        root: str | Path = "storage/web_pipeline",
    ):
        self.root = Path(root)

    def save(
        self,
        run: WebPipelineRun,
    ) -> Path:
        source_dir = (
            self.root
            / run.source_name
        )

        source_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        path = (
            source_dir
            / "latest.json"
        )

        path.write_text(
            json.dumps(
                run.model_dump(
                    mode="json"
                ),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return path
