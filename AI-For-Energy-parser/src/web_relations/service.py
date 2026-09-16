from __future__ import annotations

import json
from pathlib import Path

from src.web_relations.generator import (
    WebRelationCandidateGenerator,
)
from src.web_relations.store import (
    WebRelationCandidateStore,
)
from src.web_relations.validator import (
    WebRelationValidator,
)


class WebRelationCandidateService:
    def __init__(self):
        self.generator = (
            WebRelationCandidateGenerator()
        )

        self.validator = (
            WebRelationValidator()
        )

        self.store = (
            WebRelationCandidateStore()
        )

    def run(
        self,
        *,
        offline: bool = False,
    ):
        candidates = (
            self.generator
            .generate_all(offline=offline)
        )

        validated = [
            self.validator.validate(
                candidate
            )
            for candidate
            in candidates
        ]

        path = (
            self.store.save(
                validated
            )
        )

        counts = {
            "total":
            len(
                validated
            ),

            "validated":
            sum(
                1
                for item
                in validated
                if item.status
                == "VALIDATED"
            ),

            "review":
            sum(
                1
                for item
                in validated
                if item.status
                == "REVIEW"
            ),

            "rejected":
            sum(
                1
                for item
                in validated
                if item.status
                == "REJECTED"
            ),
        }

        summary_path = Path(
            "storage/web_relations/summary.json"
        )

        summary_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        summary_path.write_text(
            json.dumps(
                {
                    "counts":
                    counts,

                    "candidate_path":
                    str(
                        path
                    ),

                    "graphdb_written":
                    False,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return (
            validated,
            counts,
            path,
        )
