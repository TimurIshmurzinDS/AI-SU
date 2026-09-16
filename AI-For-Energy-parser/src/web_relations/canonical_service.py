from __future__ import annotations

import json
from pathlib import Path

from src.web_relations.canonical_bridge import (
    WebCanonicalRelationBridge,
)
from src.web_relations.service import (
    WebRelationCandidateService,
)


class WebCanonicalRelationService:
    def __init__(
        self,
    ):
        self.candidates = (
            WebRelationCandidateService()
        )

        self.bridge = (
            WebCanonicalRelationBridge()
        )

    def run(
        self,
        *,
        apply: bool,
        offline: bool = False,
    ):
        candidates, candidate_counts, candidate_path = (
            self.candidates.run(offline=offline)
        )

        result = (
            self.bridge.apply(
                candidates=candidates,
                apply=apply,
            )
        )

        result[
            "candidate_counts"
        ] = candidate_counts

        result[
            "candidate_path"
        ] = str(
            candidate_path
        )

        target = Path(
            "storage/web_relations/"
            + (
                "canonical_apply.json"
                if apply
                else "canonical_dry_run.json"
            )
        )

        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        serializable = {
            key:
            value
            for key, value
            in result.items()
            if key != "built"
        }

        serializable[
            "built"
        ] = [
            {
                "relation":
                item[
                    "relation"
                ].model_dump(
                    mode="json"
                ),

                "assertion":
                item[
                    "assertion"
                ].model_dump(
                    mode="json"
                ),
            }
            for item
            in result[
                "built"
            ]
        ]

        target.write_text(
            json.dumps(
                serializable,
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
