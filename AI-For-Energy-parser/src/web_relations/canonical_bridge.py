from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from src.canonical.relations import (
    CanonicalAssertion,
    CanonicalRelation,
)
from src.web_projection.ids import (
    asset_id,
    evidence_id,
)
from src.web_relations.models import (
    RelationCandidate,
)


NAMESPACE = uuid.UUID(
    "6900267b-98e4-482b-bc98-e4c70bba6a90"
)


def stable_relation_id(
    candidate: RelationCandidate,
) -> str:
    payload = "|".join(
        [
            candidate.subject_entity_id,
            candidate.predicate,
            candidate.object_entity_id,
        ]
    )

    return (
        "rel_"
        + uuid.uuid5(
            NAMESPACE,
            payload,
        ).hex
    )


def stable_assertion_id(
    *,
    relation_id: str,
    candidate: RelationCandidate,
) -> str:
    payload = "|".join(
        [
            relation_id,
            candidate.evidence.source_name,
            candidate.evidence.source_url,
            candidate.relation_candidate_id,
        ]
    )

    return (
        "assert_"
        + uuid.uuid5(
            NAMESPACE,
            payload,
        ).hex
    )


class CanonicalRelationAssertionStore:
    def __init__(
        self,
        *,
        relations_path: str | Path = (
            "storage/canonical/semantic/relations.jsonl"
        ),
        assertions_path: str | Path = (
            "storage/canonical/semantic/assertions.jsonl"
        ),
    ):
        self.relations_path = Path(
            relations_path
        )

        self.assertions_path = Path(
            assertions_path
        )

    @staticmethod
    def _load_models(
        path: Path,
        model_cls,
    ):
        result = {}

        if not path.exists():
            return result

        for line_number, line in enumerate(
            path.read_text(
                encoding="utf-8"
            ).splitlines(),
            start=1,
        ):
            if not line.strip():
                continue

            payload = json.loads(
                line
            )

            try:
                model = model_cls.model_validate(
                    payload
                )
            except Exception as exc:
                raise RuntimeError(
                    f"Invalid canonical record in {path} "
                    f"at line {line_number}: {exc}"
                ) from exc

            key = (
                model.relation_id
                if isinstance(
                    model,
                    CanonicalRelation,
                )
                else model.assertion_id
            )

            result[
                key
            ] = model

        return result

    def load_relations(
        self,
    ):
        return self._load_models(
            self.relations_path,
            CanonicalRelation,
        )

    def load_assertions(
        self,
    ):
        return self._load_models(
            self.assertions_path,
            CanonicalAssertion,
        )

    @staticmethod
    def _backup(
        path: Path,
    ):
        if not path.exists():
            return None

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        backup = path.with_name(
            path.stem
            + "_before_v13_6b_"
            + timestamp
            + path.suffix
        )

        shutil.copy2(
            path,
            backup,
        )

        return backup

    @staticmethod
    def _write_models(
        path: Path,
        models: dict,
    ):
        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temp = path.with_suffix(
            path.suffix
            + ".tmp"
        )

        with temp.open(
            "w",
            encoding="utf-8",
        ) as handle:
            for model in models.values():
                handle.write(
                    json.dumps(
                        model.model_dump(
                            mode="json"
                        ),
                        ensure_ascii=False,
                    )
                    + "\n"
                )

        temp.replace(
            path
        )

    def save(
        self,
        *,
        relations: dict,
        assertions: dict,
        backup: bool = True,
    ):
        backups = {}

        if backup:
            backups[
                "relations"
            ] = self._backup(
                self.relations_path
            )

            backups[
                "assertions"
            ] = self._backup(
                self.assertions_path
            )

        self._write_models(
            self.relations_path,
            relations,
        )

        self._write_models(
            self.assertions_path,
            assertions,
        )

        return backups


class WebCanonicalRelationBridge:
    def __init__(
        self,
        store: CanonicalRelationAssertionStore
        | None = None,
    ):
        self.store = (
            store
            or CanonicalRelationAssertionStore()
        )

    @staticmethod
    def build_relation(
        candidate: RelationCandidate,
    ) -> CanonicalRelation:
        relation_id = stable_relation_id(
            candidate
        )

        return CanonicalRelation(
            relation_id=relation_id,
            subject_entity_id=(
                candidate.subject_entity_id
            ),
            predicate=candidate.predicate,
            object_entity_id=(
                candidate.object_entity_id
            ),
            status="ACTIVE",
            metadata={
                "projection_source":
                "web_relations_v13_6b",

                "source_name":
                candidate.evidence.source_name,

                "source_url":
                candidate.evidence.source_url,

                "relation_candidate_id":
                candidate.relation_candidate_id,

                "confidence":
                candidate.confidence,
            },
        )

    @staticmethod
    def build_assertion(
        candidate: RelationCandidate,
        relation: CanonicalRelation,
    ) -> CanonicalAssertion:
        aid = asset_id(
            candidate.evidence.source_name,
            candidate.evidence.source_url,
        )

        ev_id = evidence_id(
            relation.relation_id,
            candidate.evidence.source_name,
        )

        return CanonicalAssertion(
            assertion_id=stable_assertion_id(
                relation_id=relation.relation_id,
                candidate=candidate,
            ),
            relation_id=relation.relation_id,
            asset_id=aid,
            source_name=(
                candidate.evidence.source_name
            ),
            evidence_ids=[
                ev_id,
                *candidate.evidence.canonical_fact_ids,
            ],
            confidence=candidate.confidence,
            extraction_method=(
                "rule_based_evidence_backed_v13_6a"
            ),
            source_text=(
                candidate.evidence.evidence_text
            ),
            metadata={
                "projection_source":
                "web_relations_v13_6b",

                "source_url":
                candidate.evidence.source_url,

                "relation_candidate_id":
                candidate.relation_candidate_id,

                "candidate_status":
                candidate.status,
            },
        )

    def apply(
        self,
        *,
        candidates: list[RelationCandidate],
        apply: bool,
    ):
        relations = (
            self.store.load_relations()
        )

        assertions = (
            self.store.load_assertions()
        )

        before = {
            "relations":
            len(
                relations
            ),

            "assertions":
            len(
                assertions
            ),
        }

        summary = {
            "eligible":
            0,

            "relations_inserted":
            0,

            "relations_reused":
            0,

            "assertions_inserted":
            0,

            "assertions_reused":
            0,

            "review_skipped":
            0,

            "rejected_skipped":
            0,
        }

        built = []

        for candidate in candidates:
            if candidate.status == "REVIEW":
                summary[
                    "review_skipped"
                ] += 1
                continue

            if candidate.status == "REJECTED":
                summary[
                    "rejected_skipped"
                ] += 1
                continue

            if candidate.status != "VALIDATED":
                continue

            summary[
                "eligible"
            ] += 1

            relation = (
                self.build_relation(
                    candidate
                )
            )

            assertion = (
                self.build_assertion(
                    candidate,
                    relation,
                )
            )

            if (
                relation.relation_id
                in relations
            ):
                summary[
                    "relations_reused"
                ] += 1
            else:
                relations[
                    relation.relation_id
                ] = relation

                summary[
                    "relations_inserted"
                ] += 1

            if (
                assertion.assertion_id
                in assertions
            ):
                summary[
                    "assertions_reused"
                ] += 1
            else:
                assertions[
                    assertion.assertion_id
                ] = assertion

                summary[
                    "assertions_inserted"
                ] += 1

            built.append(
                {
                    "candidate":
                    candidate,

                    "relation":
                    relation,

                    "assertion":
                    assertion,
                }
            )

        backups = {
            "relations":
            None,

            "assertions":
            None,
        }

        if apply:
            backups = (
                self.store.save(
                    relations=relations,
                    assertions=assertions,
                    backup=True,
                )
            )

        after = {
            "relations":
            len(
                relations
            ),

            "assertions":
            len(
                assertions
            ),
        }

        # Final schema validation from disk after actual write.
        if apply:
            disk_relations = (
                self.store
                .load_relations()
            )

            disk_assertions = (
                self.store
                .load_assertions()
            )

            if (
                len(
                    disk_relations
                )
                != after[
                    "relations"
                ]
            ):
                raise RuntimeError(
                    "Relation persistence count mismatch"
                )

            if (
                len(
                    disk_assertions
                )
                != after[
                    "assertions"
                ]
            ):
                raise RuntimeError(
                    "Assertion persistence count mismatch"
                )

        return {
            "mode":
            (
                "APPLY"
                if apply
                else "DRY_RUN"
            ),

            "before":
            before,

            "after":
            after,

            "summary":
            summary,

            "built":
            built,

            "backups":
            {
                key:
                str(
                    value
                )
                if value
                else None
                for key, value
                in backups.items()
            },

            "graphdb_written":
            False,
        }
