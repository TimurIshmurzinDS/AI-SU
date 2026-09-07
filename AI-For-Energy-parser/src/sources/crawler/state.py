from __future__ import annotations

import json
from pathlib import Path

from src.sources.crawler.models import CrawlRun


class CrawlStateStore:
    def __init__(
        self,
        root: str | Path = (
            "storage/crawl/runs"
        ),
    ):
        self.root = Path(
            root
        )

        self.root.mkdir(
            parents=True,
            exist_ok=True,
        )

    def save(
        self,
        run: CrawlRun,
    ) -> Path:
        run_dir = (
            self.root
            / run.run_id
        )

        run_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        path = (
            run_dir
            / "manifest.json"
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
