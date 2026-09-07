from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src.canonical.relations import (
    CanonicalAssertion,
    CanonicalRelation,
)


def _dump(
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


class SemanticStore:
    def __init__(
        self,
        root: str | Path = (
            "storage/canonical/semantic"
        ),
    ):
        self.root = Path(
            root
        )

        self.relations_path = (
            self.root
            / "relations.jsonl"
        )

        self.assertions_path = (
            self.root
            / "assertions.jsonl"
        )

    def load_relations(
        self,
    ) -> list[
        CanonicalRelation
    ]:
        return self._load_models(
            self.relations_path,
            CanonicalRelation,
        )

    def load_assertions(
        self,
    ) -> list[
        CanonicalAssertion
    ]:
        return self._load_models(
            self.assertions_path,
            CanonicalAssertion,
        )

    def _load_models(
        self,
        path: Path,
        model_type,
    ):
        if not path.exists():
            return []

        result = []

        with path.open(
            "r",
            encoding="utf-8",
        ) as handle:
            for line in handle:
                line = line.strip()

                if not line:
                    continue

                payload = json.loads(
                    line
                )

                if hasattr(
                    model_type,
                    "model_validate",
                ):
                    result.append(
                        model_type
                        .model_validate(
                            payload
                        )
                    )
                else:
                    result.append(
                        model_type(
                            **payload
                        )
                    )

        return result

    def save(
        self,
        *,
        relations: list[
            CanonicalRelation
        ],
        assertions: list[
            CanonicalAssertion
        ],
        stats: dict | None = None,
    ):
        self.root.mkdir(
            parents=True,
            exist_ok=True,
        )

        with self.relations_path.open(
            "w",
            encoding="utf-8",
        ) as handle:
            for relation in sorted(
                relations,
                key=lambda item: (
                    item.predicate,
                    item.subject_entity_id,
                    item.object_entity_id,
                ),
            ):
                handle.write(
                    json.dumps(
                        _dump(
                            relation
                        ),
                        ensure_ascii=False,
                    )
                    + "\n"
                )

        with self.assertions_path.open(
            "w",
            encoding="utf-8",
        ) as handle:
            for assertion in sorted(
                assertions,
                key=lambda item: (
                    item.relation_id,
                    item.asset_id,
                ),
            ):
                handle.write(
                    json.dumps(
                        _dump(
                            assertion
                        ),
                        ensure_ascii=False,
                    )
                    + "\n"
                )

        predicates = Counter(
            relation.predicate
            for relation
            in relations
        )

        manifest = {
            "generated_at":
            datetime.now(
                timezone.utc
            ).isoformat(),

            "relations":
            len(
                relations
            ),

            "assertions":
            len(
                assertions
            ),

            "predicates":
            dict(
                predicates
            ),

            "stats":
            stats
            or {},
        }

        (
            self.root
            / "manifest.json"
        ).write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return manifest
