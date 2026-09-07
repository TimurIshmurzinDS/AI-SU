from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src.validation.models import (
    ValidatedFact,
)


def _dump_model(
    model,
):
    if hasattr(
        model,
        "model_dump",
    ):
        return model.model_dump(
            mode="json"
        )

    return model.dict()


class ValidationStore:
    def __init__(
        self,
        root: str | Path = (
            "storage/validated"
        ),
    ):
        self.root = Path(
            root
        )

    def directory(
        self,
        asset_id: str,
    ) -> Path:
        return (
            self.root
            / asset_id
        )

    def save(
        self,
        asset_id: str,
        items: list[
            ValidatedFact
        ],
        *,
        stats: dict | None = None,
    ):
        directory = (
            self.directory(
                asset_id
            )
        )

        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        jsonl_path = (
            directory
            / "validated_facts.jsonl"
        )

        manifest_path = (
            directory
            / "manifest.json"
        )

        with jsonl_path.open(
            "w",
            encoding="utf-8",
        ) as handle:
            for item in items:
                handle.write(
                    json.dumps(
                        _dump_model(
                            item
                        ),
                        ensure_ascii=False,
                    )
                    + "\n"
                )

        decisions = Counter(
            item.decision
            for item
            in items
        )

        issue_codes = Counter(
            issue.code
            for item
            in items
            for issue
            in item.issues
        )

        manifest = {
            "asset_id":
            asset_id,

            "generated_at":
            datetime.now(
                timezone.utc
            ).isoformat(),

            "total":
            len(items),

            "decisions":
            dict(
                decisions
            ),

            "issue_codes":
            dict(
                issue_codes
            ),

            "stats":
            stats or {},

            "data_file":
            jsonl_path.name,
        }

        manifest_path.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return (
            jsonl_path,
            manifest_path,
        )

    def load(
        self,
        asset_id: str,
    ) -> list[
        ValidatedFact
    ]:
        path = (
            self.directory(
                asset_id
            )
            / "validated_facts.jsonl"
        )

        if not path.exists():
            return []

        result = []

        with path.open(
            "r",
            encoding="utf-8",
        ) as handle:
            for line in handle:
                line = (
                    line.strip()
                )

                if not line:
                    continue

                payload = (
                    json.loads(
                        line
                    )
                )

                if hasattr(
                    ValidatedFact,
                    "model_validate",
                ):
                    result.append(
                        ValidatedFact
                        .model_validate(
                            payload
                        )
                    )

                else:
                    result.append(
                        ValidatedFact(
                            **payload
                        )
                    )

        return result
