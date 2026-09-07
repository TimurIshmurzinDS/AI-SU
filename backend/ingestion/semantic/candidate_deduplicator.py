from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from typing import Any

from backend.ingestion.semantic.schemas import (
    KnowledgeKind,
)

from backend.ingestion.semantic.knowledge_builder import (
    CandidateEntity,
    CandidateFact,
    CandidateRelation,
    KnowledgeBatch,
)


class CandidateDeduplicator:
    """
    Canonicalizes candidates inside ONE ingestion batch.

    This is NOT GraphDB entity resolution.

    Responsibilities:

    1. Merge duplicate entity candidates produced by
       repeated table rows.

    2. Merge duplicate static facts.

    3. Merge duplicate relations.

    4. Preserve temporal history.

    GraphDB EntityResolver runs AFTER this layer and
    checks whether the canonical candidate already
    exists in the real knowledge graph.
    """

    TEMPORAL_KINDS = {
        KnowledgeKind.OBSERVATION,
        KnowledgeKind.TEMPORAL_STATE,
        KnowledgeKind.EVENT,
        KnowledgeKind.FORECAST,
    }

    # --------------------------------------------------------
    # Normalization
    # --------------------------------------------------------

    @staticmethod
    def _normalize_text(
        value: Any,
    ) -> str:

        text = str(value).strip().lower()

        text = re.sub(
            r"\s+",
            " ",
            text,
        )

        return text

    def _entity_key(
        self,
        entity: CandidateEntity,
    ) -> tuple[str, str]:

        # Prefer true external identifier when available.
        # At the moment some table profiles use the label
        # column as identifier too, which is still fine for
        # within-batch canonicalization.

        identity = (
            entity.external_id
            or entity.label
            or entity.temp_id
        )

        return (
            entity.entity_type,
            self._normalize_text(
                identity
            ),
        )

    @staticmethod
    def _canonical_temp_id(
        *,
        entity_type: str,
        identity: str,
    ) -> str:

        payload = json.dumps(
            {
                "type": entity_type,
                "identity": identity,
            },
            ensure_ascii=False,
            sort_keys=True,
        )

        digest = hashlib.sha1(
            payload.encode("utf-8")
        ).hexdigest()[:12]

        return (
            f"tmp_{entity_type}_{digest}"
        )

    @staticmethod
    def _normalize_value(
        value: Any,
    ) -> str:

        if isinstance(
            value,
            (dict, list),
        ):
            return json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
            )

        return str(value).strip()

    # --------------------------------------------------------
    # Main
    # --------------------------------------------------------

    def deduplicate(
        self,
        batch: KnowledgeBatch,
    ) -> KnowledgeBatch:

        result = KnowledgeBatch(
            source_filename=(
                batch.source_filename
            ),
            sheet_name=batch.sheet_name,
            warnings=list(batch.warnings),
        )

        # ====================================================
        # ENTITIES
        # ====================================================

        entity_by_key = {}

        old_to_new_id: dict[
            str,
            str,
        ] = {}

        for entity in batch.entities:

            key = self._entity_key(
                entity
            )

            identity = key[1]

            canonical_id = (
                self._canonical_temp_id(
                    entity_type=key[0],
                    identity=identity,
                )
            )

            old_to_new_id[
                entity.temp_id
            ] = canonical_id

            existing = entity_by_key.get(
                key
            )

            if existing is None:

                canonical = deepcopy(
                    entity
                )

                canonical.temp_id = (
                    canonical_id
                )

                source_rows = []

                if entity.source_row is not None:
                    source_rows.append(
                        entity.source_row
                    )

                canonical.metadata = {
                    **canonical.metadata,
                    "source_rows": (
                        source_rows
                    ),
                }

                entity_by_key[
                    key
                ] = canonical

                continue

            # ------------------------------------------------
            # Merge provenance from duplicates.
            # ------------------------------------------------

            rows = existing.metadata.setdefault(
                "source_rows",
                [],
            )

            if (
                entity.source_row is not None
                and entity.source_row not in rows
            ):
                rows.append(
                    entity.source_row
                )

            existing.confidence = max(
                existing.confidence,
                entity.confidence,
            )

            for column in entity.source_columns:
                if (
                    column
                    not in existing.source_columns
                ):
                    existing.source_columns.append(
                        column
                    )

        result.entities = list(
            entity_by_key.values()
        )

        # ====================================================
        # FACTS
        # ====================================================

        fact_keys = set()

        for fact in batch.facts:

            canonical_subject = (
                old_to_new_id.get(
                    fact.subject_temp_id,
                    fact.subject_temp_id,
                )
            )

            new_fact = deepcopy(
                fact
            )

            new_fact.subject_temp_id = (
                canonical_subject
            )

            # ------------------------------------------------
            # Temporal knowledge:
            #
            # timestamp is part of identity.
            #
            # 364 MW @ 2024
            # 364 MW @ 2025
            #
            # are TWO records and must both survive.
            # ------------------------------------------------

            if (
                fact.knowledge_kind
                in self.TEMPORAL_KINDS
            ):
                key = (
                    canonical_subject,
                    fact.concept,
                    self._normalize_value(
                        fact.value
                    ),
                    fact.unit,
                    str(fact.observed_at),
                    fact.knowledge_kind.value,
                )

            else:
                # --------------------------------------------
                # Static facts:
                #
                # turbineCount=4 repeated on ten historical
                # rows should become one static fact.
                # --------------------------------------------

                key = (
                    canonical_subject,
                    fact.concept,
                    self._normalize_value(
                        fact.value
                    ),
                    fact.unit,
                    fact.knowledge_kind.value,
                )

            if key in fact_keys:
                continue

            fact_keys.add(key)

            result.facts.append(
                new_fact
            )

        # ====================================================
        # RELATIONS
        # ====================================================

        relation_keys = set()

        for relation in batch.relations:

            canonical_subject = (
                old_to_new_id.get(
                    relation.subject_temp_id,
                    relation.subject_temp_id,
                )
            )

            canonical_object = (
                old_to_new_id.get(
                    relation.object_temp_id,
                    relation.object_temp_id,
                )
            )

            key = (
                canonical_subject,
                relation.predicate,
                canonical_object,
            )

            if key in relation_keys:
                continue

            relation_keys.add(
                key
            )

            new_relation = deepcopy(
                relation
            )

            new_relation.subject_temp_id = (
                canonical_subject
            )

            new_relation.object_temp_id = (
                canonical_object
            )

            result.relations.append(
                new_relation
            )

        return result
