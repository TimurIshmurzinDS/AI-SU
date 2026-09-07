from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, Field

from backend.ingestion.schemas import TableData
from backend.ingestion.semantic.schemas import (
    KnowledgeKind,
    SemanticRole,
    TableSemanticProfile,
)


# ============================================================
# Intermediate knowledge contract
# ============================================================

class CandidateEntity(BaseModel):
    temp_id: str

    entity_type: str

    label: str | None = None
    external_id: str | None = None

    source_columns: list[str] = Field(
        default_factory=list
    )

    source_row: int | None = None

    confidence: float = 1.0

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class CandidateFact(BaseModel):
    subject_temp_id: str

    concept: str

    value: Any

    datatype: str | None = None
    unit: str | None = None

    knowledge_kind: KnowledgeKind

    observed_at: Any | None = None

    source_column: str
    source_row: int

    confidence: float = 1.0

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class CandidateRelation(BaseModel):
    subject_temp_id: str

    predicate: str

    object_temp_id: str

    source_column: str
    source_row: int

    confidence: float = 1.0

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class KnowledgeBatch(BaseModel):
    source_filename: str | None = None
    sheet_name: str | None = None

    entities: list[CandidateEntity] = Field(
        default_factory=list
    )

    facts: list[CandidateFact] = Field(
        default_factory=list
    )

    relations: list[CandidateRelation] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )


# ============================================================
# Builder
# ============================================================

class KnowledgeBuilder:
    """
    Converts a semantic profile + full table into
    deterministic knowledge candidates.

    No LLM calls occur here.
    """

    @staticmethod
    def _make_temp_id(
        *,
        entity_type: str,
        label: Any,
        row_number: int,
        column: str,
    ) -> str:

        raw = json.dumps(
            {
                "entity_type": entity_type,
                "label": str(label),
                "row": row_number,
                "column": column,
            },
            ensure_ascii=False,
            sort_keys=True,
        )

        digest = hashlib.sha1(
            raw.encode("utf-8")
        ).hexdigest()[:12]

        return f"tmp_{entity_type}_{digest}"

    @staticmethod
    def _value_is_empty(value: Any) -> bool:
        return value is None or value == ""

    @staticmethod
    def _find_primary_entity_definition(
        profile: TableSemanticProfile,
    ):
        if not profile.primary_entity_type:
            return None

        for entity in profile.entities:
            if (
                entity.entity_type
                == profile.primary_entity_type
            ):
                return entity

        return None

    @staticmethod
    def _entity_label_from_row(
        *,
        row: dict[str, Any],
        entity_profile,
    ) -> tuple[str | None, str | None]:

        label = None
        external_id = None

        for column in entity_profile.label_columns:
            value = row.get(column)

            if value not in (None, ""):
                label = str(value).strip()
                break

        if label is None:
            for column in entity_profile.source_columns:
                value = row.get(column)

                if value not in (None, ""):
                    label = str(value).strip()
                    break

        for column in entity_profile.identifier_columns:
            value = row.get(column)

            if value not in (None, ""):
                external_id = str(value).strip()
                break

        return label, external_id

    def build(
        self,
        *,
        table: TableData,
        profile: TableSemanticProfile,
        filename: str | None = None,
    ) -> KnowledgeBatch:

        batch = KnowledgeBatch(
            source_filename=filename,
            sheet_name=table.name,
        )

        primary_entity_profile = (
            self._find_primary_entity_definition(
                profile
            )
        )

        if primary_entity_profile is None:
            batch.warnings.append(
                "No primary entity definition found."
            )
            return batch

        # ----------------------------------------------------
        # Process every row deterministically.
        # ----------------------------------------------------

        for row_index, row in enumerate(
            table.rows,
            start=1,
        ):

            primary_label, primary_external_id = (
                self._entity_label_from_row(
                    row=row,
                    entity_profile=(
                        primary_entity_profile
                    ),
                )
            )

            if not primary_label:
                batch.warnings.append(
                    f"Row {row_index}: primary entity "
                    f"label is missing."
                )
                continue

            primary_temp_id = self._make_temp_id(
                entity_type=(
                    primary_entity_profile.entity_type
                ),
                label=primary_label,
                row_number=row_index,
                column=(
                    primary_entity_profile
                    .label_columns[0]
                    if primary_entity_profile.label_columns
                    else primary_entity_profile.source_columns[0]
                ),
            )

            batch.entities.append(
                CandidateEntity(
                    temp_id=primary_temp_id,
                    entity_type=(
                        primary_entity_profile.entity_type
                    ),
                    label=primary_label,
                    external_id=primary_external_id,
                    source_columns=(
                        primary_entity_profile.source_columns
                    ),
                    source_row=row_index,
                    confidence=(
                        primary_entity_profile.confidence
                    ),
                )
            )

            # ------------------------------------------------
            # Column-based knowledge extraction.
            # ------------------------------------------------

            for column_profile in profile.columns:

                column = column_profile.column
                value = row.get(column)

                if self._value_is_empty(value):
                    continue

                # --------------------------------------------
                # Relations
                # --------------------------------------------

                if (
                    column_profile.role
                    == SemanticRole.RELATION
                ):

                    if (
                        not column_profile.target_entity_type
                        or not column_profile.predicate
                    ):
                        batch.warnings.append(
                            f"Row {row_index}, column '{column}': "
                            f"relation is missing target type "
                            f"or predicate."
                        )
                        continue

                    object_label = str(value).strip()

                    object_temp_id = self._make_temp_id(
                        entity_type=(
                            column_profile.target_entity_type
                        ),
                        label=object_label,
                        row_number=row_index,
                        column=column,
                    )

                    batch.entities.append(
                        CandidateEntity(
                            temp_id=object_temp_id,
                            entity_type=(
                                column_profile
                                .target_entity_type
                            ),
                            label=object_label,
                            source_columns=[column],
                            source_row=row_index,
                            confidence=(
                                column_profile.confidence
                            ),
                        )
                    )

                    batch.relations.append(
                        CandidateRelation(
                            subject_temp_id=(
                                primary_temp_id
                            ),
                            predicate=(
                                column_profile.predicate
                            ),
                            object_temp_id=(
                                object_temp_id
                            ),
                            source_column=column,
                            source_row=row_index,
                            confidence=(
                                column_profile.confidence
                            ),
                        )
                    )

                    continue

                # --------------------------------------------
                # Attributes / measurements
                # --------------------------------------------

                if column_profile.role not in {
                    SemanticRole.ATTRIBUTE,
                    SemanticRole.MEASUREMENT,
                }:
                    continue

                if not column_profile.concept:
                    batch.warnings.append(
                        f"Row {row_index}, column '{column}': "
                        f"semantic concept missing."
                    )
                    continue

                observed_at = None

                if column_profile.time_column:
                    observed_at = row.get(
                        column_profile.time_column
                    )

                elif (
                    column_profile.knowledge_kind
                    in {
                        KnowledgeKind.OBSERVATION,
                        KnowledgeKind.TEMPORAL_STATE,
                        KnowledgeKind.EVENT,
                        KnowledgeKind.FORECAST,
                    }
                    and profile.time_columns
                ):
                    observed_at = row.get(
                        profile.time_columns[0]
                    )

                batch.facts.append(
                    CandidateFact(
                        subject_temp_id=primary_temp_id,
                        concept=column_profile.concept,
                        value=value,
                        datatype=(
                            column_profile.datatype
                        ),
                        unit=column_profile.unit,
                        knowledge_kind=(
                            column_profile.knowledge_kind
                        ),
                        observed_at=observed_at,
                        source_column=column,
                        source_row=row_index,
                        confidence=(
                            column_profile.confidence
                        ),
                    )
                )

        return batch
