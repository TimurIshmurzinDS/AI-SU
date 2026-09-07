from __future__ import annotations

import json
from pathlib import Path

from src.web_relations.graph_projection import (
    WebRelationGraphProjector,
)


class WebRelationGraphService:
    def __init__(
        self,
    ):
        self.projector = (
            WebRelationGraphProjector()
        )

    def run(
        self,
        *,
        apply: bool,
    ):
        result = (
            self.projector.run(
                apply=apply
            )
        )

        target = Path(
            "storage/web_relations/"
            + (
                "graph_apply.json"
                if apply
                else "graph_dry_run.json"
            )
        )

        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        target.write_text(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        return (
            result,
            target,
        )
