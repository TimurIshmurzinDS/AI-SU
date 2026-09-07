import json
from collections import Counter
from pathlib import Path

from src.core.config import settings
from src.facts.models import (
    CandidateFact,
)


class CandidateFactStore:
    def __init__(
        self,
        root: Path | None = None,
    ):
        self.root = (
            root
            or settings.storage_root
            / "candidates"
        )

        self.root.mkdir(
            parents=True,
            exist_ok=True,
        )

    def save(
        self,
        asset_id: str,
        facts: list[
            CandidateFact
        ],
        *,
        channel_stats: dict | None = None,
        warnings: list[str] | None = None,
        pending_channels: dict | None = None,
    ):
        target = (
            self.root
            / asset_id
        )

        target.mkdir(
            parents=True,
            exist_ok=True,
        )

        path = (
            target
            / "facts.jsonl"
        )

        manifest_path = (
            target
            / "manifest.json"
        )

        with path.open(
            "w",
            encoding="utf-8",
        ) as handle:
            for fact in facts:
                handle.write(
                    json.dumps(
                        fact.model_dump(
                            mode="json"
                        ),
                        ensure_ascii=False,
                        default=str,
                    )
                    + "\n"
                )

        parameters = Counter(
            fact.parameter
            for fact
            in facts
        )

        methods = Counter(
            fact.extraction_method
            for fact
            in facts
        )

        manifest = {
            "asset_id":
            asset_id,

            "fact_count":
            len(facts),

            "parameters":
            dict(
                parameters
            ),

            "methods":
            dict(
                methods
            ),

            "channel_stats":
            channel_stats
            or {},

            "pending_channels":
            pending_channels
            or {},

            "warnings":
            warnings
            or [],

            "validated_count":
            sum(
                fact.status
                == "validated"
                for fact
                in facts
            ),

            "candidate_count":
            sum(
                fact.status
                == "candidate"
                for fact
                in facts
            ),

            "facts_path":
            str(
                path.resolve()
            ),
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
            path,
            manifest_path,
            manifest,
        )

    def load(
        self,
        asset_id: str,
    ):
        path = (
            self.root
            / asset_id
            / "facts.jsonl"
        )

        if not path.exists():
            raise FileNotFoundError(
                path
            )

        facts = []

        with path.open(
            "r",
            encoding="utf-8",
        ) as handle:
            for line in handle:
                if not line.strip():
                    continue

                facts.append(
                    CandidateFact
                    .model_validate_json(
                        line
                    )
                )

        return facts
