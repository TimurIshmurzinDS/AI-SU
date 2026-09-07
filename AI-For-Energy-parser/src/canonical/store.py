from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src.canonical.models import CanonicalFact


def _dump(model):
    if hasattr(model, "model_dump"):
        return model.model_dump(mode="json")
    return model.dict()


class CanonicalStore:
    def __init__(
        self,
        root: str | Path = "storage/canonical/assets",
    ):
        self.root = Path(root)

    def directory(self, asset_id: str) -> Path:
        return self.root / asset_id

    def save_asset(
        self,
        asset_id: str,
        facts: list[CanonicalFact],
        *,
        stats: dict | None = None,
    ):
        directory = self.directory(asset_id)
        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        facts_path = directory / "canonical_facts.jsonl"
        manifest_path = directory / "manifest.json"

        with facts_path.open("w", encoding="utf-8") as handle:
            for fact in facts:
                handle.write(
                    json.dumps(
                        _dump(fact),
                        ensure_ascii=False,
                    )
                    + "\n"
                )

        domains = Counter(fact.domain for fact in facts)
        parameters = Counter(
            (fact.domain, fact.parameter)
            for fact in facts
        )

        manifest = {
            "asset_id": asset_id,
            "generated_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "total": len(facts),
            "domains": dict(domains),
            "parameters": {
                f"{domain}.{parameter}": count
                for (domain, parameter), count
                in parameters.items()
            },
            "stats": stats or {},
            "data_file": facts_path.name,
        }

        manifest_path.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return facts_path, manifest_path

    def load_asset(self, asset_id: str) -> list[CanonicalFact]:
        path = self.directory(asset_id) / "canonical_facts.jsonl"

        if not path.exists():
            return []

        result = []

        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue

                payload = json.loads(line)

                if hasattr(CanonicalFact, "model_validate"):
                    result.append(
                        CanonicalFact.model_validate(payload)
                    )
                else:
                    result.append(
                        CanonicalFact(**payload)
                    )

        return result
