from __future__ import annotations

import json
from pathlib import Path


class WebAssetStateStore:
    def __init__(
        self,
        path: str | Path = (
            "storage/web_assets/state.json"
        ),
    ):
        self.path = Path(
            path
        )

    def load(
        self,
    ) -> dict:
        if not self.path.exists():
            return {
                "by_url":
                {},

                "by_sha256":
                {},

                "assets":
                {},

                "lineage":
                {},
            }

        return json.loads(
            self.path.read_text(
                encoding="utf-8"
            )
        )

    def save(
        self,
        state: dict,
    ):
        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temp = self.path.with_suffix(
            ".json.tmp"
        )

        temp.write_text(
            json.dumps(
                state,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        temp.replace(
            self.path
        )
