from __future__ import annotations

from collections import defaultdict

from src.web_pipeline.global_service import (
    WebGlobalEntityIntegrationService,
)
from src.web_relations.ids import (
    stable_relation_candidate_id,
)
from src.web_relations.models import (
    RelationCandidate,
    RelationEvidence,
)
from src.web_relations.rules import RULES


class WebRelationCandidateGenerator:
    def __init__(self):
        self.global_service = (
            WebGlobalEntityIntegrationService()
        )

    @staticmethod
    def _entity_index(
        entities: list[dict],
    ) -> dict[tuple[str, str], dict]:
        output = {}

        for entity in entities:
            name = (
                entity.get(
                    "resolved_name"
                )
                or entity.get(
                    "requested_name"
                )
                or ""
            )

            entity_type = (
                entity.get(
                    "entity_type"
                )
                or ""
            )

            output[
                (
                    entity_type,
                    name,
                )
            ] = entity

        return output

    @staticmethod
    def _evidence_bundle(
        facts: list[dict],
    ) -> tuple[str, list[str], str]:
        evidence_parts = []
        fact_ids = []
        source_url = ""

        for fact in facts:
            text = (
                fact.get(
                    "evidence_text"
                )
                or ""
            ).strip()

            if text:
                evidence_parts.append(
                    text
                )

            fact_id = (
                fact.get(
                    "canonical_fact_id"
                )
            )

            if fact_id:
                fact_ids.append(
                    fact_id
                )

            if (
                not source_url
                and fact.get(
                    "source_url"
                )
            ):
                source_url = (
                    fact[
                        "source_url"
                    ]
                )

        # Stable de-duplication while preserving order.
        seen = set()
        unique_parts = []

        for item in evidence_parts:
            if item in seen:
                continue

            seen.add(
                item
            )

            unique_parts.append(
                item
            )

        return (
            "\n\n".join(
                unique_parts
            ),
            fact_ids,
            source_url,
        )

    def generate_for_source(
        self,
        source_name: str,
        *,
        offline: bool = False,
    ) -> list[RelationCandidate]:
        output, _path = (
            self.global_service
            .resolve(
                source_name,
                apply=False,
                offline=offline,
            )
        )

        entities = (
            output[
                "entities"
            ]
        )

        facts = (
            output[
                "canonical_facts"
            ]
        )

        entity_index = (
            self._entity_index(
                entities
            )
        )

        evidence_text, fact_ids, source_url = (
            self._evidence_bundle(
                facts
            )
        )

        candidates = []

        for rule in RULES:
            if (
                rule.source_name
                != source_name
            ):
                continue

            subject = (
                entity_index.get(
                    (
                        rule.subject_type,
                        rule.subject_name,
                    )
                )
            )

            object_ = (
                entity_index.get(
                    (
                        rule.object_type,
                        rule.object_name,
                    )
                )
            )

            if (
                subject is None
                or object_ is None
            ):
                continue

            subject_id = (
                subject[
                    "entity_id"
                ]
            )

            object_id = (
                object_[
                    "entity_id"
                ]
            )

            candidate = RelationCandidate(
                relation_candidate_id=(
                    stable_relation_candidate_id(
                        source_name=source_name,
                        subject_entity_id=subject_id,
                        predicate=rule.predicate,
                        object_entity_id=object_id,
                    )
                ),

                subject_entity_id=subject_id,
                subject_name=rule.subject_name,
                subject_type=rule.subject_type,

                predicate=rule.predicate,

                object_entity_id=object_id,
                object_name=rule.object_name,
                object_type=rule.object_type,

                evidence=RelationEvidence(
                    source_name=source_name,
                    source_url=source_url,
                    evidence_text=evidence_text,
                    canonical_fact_ids=fact_ids,
                    metadata={
                        "required_evidence_terms":
                        list(
                            rule.required_evidence_terms
                        ),
                    },
                ),

                confidence=rule.confidence,

                metadata={
                    "generator":
                    "rule_based_evidence_backed_v13_6a",

                    "required_evidence_terms":
                    list(
                        rule.required_evidence_terms
                    ),
                },
            )

            candidates.append(
                candidate
            )

        return candidates

    def generate_all(self, *, offline: bool = False) -> list[RelationCandidate]:
        candidates = []

        for source_name in [
            "gem-hydropower",
            "iha-outlook-2025",
        ]:
            candidates.extend(
                self.generate_for_source(
                    source_name, offline=offline
                )
            )

        return candidates
