from __future__ import annotations

import json
from pathlib import Path

from src.web_relations.models import (
    RelationCandidate,
)


class WebRelationCandidateStore:
    def __init__(
        self,
        path: str | Path = (
            "storage/web_relations/candidates.jsonl"
        ),
    ):
        self.path = Path(
            path
        )

    def save(
        self,
        candidates: list[RelationCandidate],
    ):
        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with self.path.open(
            "w",
            encoding="utf-8",
        ) as handle:
            for candidate in candidates:
                handle.write(
                    json.dumps(
                        candidate.model_dump(
                            mode="json"
                        ),
                        ensure_ascii=False,
                    )
                    + "\n"
                )

        return self.path
