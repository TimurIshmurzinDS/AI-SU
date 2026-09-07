from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from typing import Any

from backend.ingestion.schemas import TableData
from backend.ingestion.semantic.schemas import (
    KnowledgeKind,
    SemanticRole,
    TableSemanticProfile,
)


# ============================================================
# Temporary semantic hints
#
# Later these rules will move into SchemaManager / ontology
# metadata so the system can learn canonical concept semantics.
#
# These are NOT source-column mappings.
# They operate on canonical concepts already inferred by LLM.
# ============================================================

STATE_LIKE_CONCEPTS = {
    "installedCapacity",
    "availableCapacity",
    "ratedCapacity",
    "turbineCount",
    "generatorCount",
    "generatingUnitCount",
    "operationalStatus",
    "ownershipStatus",
}


STATE_LIKE_SUFFIXES = (
    "Capacity",
    "Count",
    "Status",
    "Configuration",
)


class TemporalPatternAnalyzer:
    """
    Refines temporal semantics using the FULL table.

    Claude understands semantic meaning from a sample.
    This class checks actual temporal patterns across
    all rows.

    Important:
    - observations remain historical;
    - temporal states remain historical;
    - nothing is overwritten;
    - static facts remain static unless evidence shows
      temporal change.
    """

    @staticmethod
    def _is_state_like_concept(
        concept: str | None,
    ) -> bool:

        if not concept:
            return False

        if concept in STATE_LIKE_CONCEPTS:
            return True

        return concept.endswith(
            STATE_LIKE_SUFFIXES
        )

    @staticmethod
    def _primary_entity_columns(
        profile: TableSemanticProfile,
    ) -> list[str]:

        if not profile.primary_entity_type:
            return []

        result = []

        for entity in profile.entities:

            if (
                entity.entity_type
                != profile.primary_entity_type
            ):
                continue

            candidates = (
                entity.identifier_columns
                or entity.label_columns
                or entity.source_columns
            )

            result.extend(candidates)

        return list(
            dict.fromkeys(result)
        )

    @staticmethod
    def _row_entity_key(
        row: dict[str, Any],
        columns: list[str],
    ) -> tuple[Any, ...]:

        return tuple(
            row.get(column)
            for column in columns
        )

    def refine(
        self,
        *,
        table: TableData,
        profile: TableSemanticProfile,
    ) -> TableSemanticProfile:

        refined = deepcopy(profile)

        if not table.rows:
            return refined

        entity_columns = (
            self._primary_entity_columns(
                refined
            )
        )

        if not entity_columns:
            return refined

        if not refined.time_columns:
            return refined

        # ----------------------------------------------------
        # Group all rows belonging to the same primary entity.
        # ----------------------------------------------------

        groups: dict[
            tuple[Any, ...],
            list[dict[str, Any]],
        ] = defaultdict(list)

        for row in table.rows:

            key = self._row_entity_key(
                row,
                entity_columns,
            )

            if all(
                value in (None, "")
                for value in key
            ):
                continue

            groups[key].append(row)

        # ----------------------------------------------------
        # Analyze each meaningful column.
        # ----------------------------------------------------

        for column_profile in refined.columns:

            if column_profile.role not in {
                SemanticRole.ATTRIBUTE,
                SemanticRole.MEASUREMENT,
            }:
                continue

            source_column = column_profile.column

            repeated_with_time = False
            repeated_with_changes = False

            for rows in groups.values():

                if len(rows) < 2:
                    continue

                observations = []

                for row in rows:

                    value = row.get(
                        source_column
                    )

                    if value in (None, ""):
                        continue

                    timestamp = None

                    for time_column in (
                        refined.time_columns
                    ):
                        candidate_time = row.get(
                            time_column
                        )

                        if candidate_time not in (
                            None,
                            "",
                        ):
                            timestamp = (
                                candidate_time
                            )
                            break

                    if timestamp is None:
                        continue

                    observations.append(
                        (
                            timestamp,
                            value,
                        )
                    )

                if len(observations) < 2:
                    continue

                repeated_with_time = True

                unique_values = {
                    str(value)
                    for _, value
                    in observations
                }

                if len(unique_values) > 1:
                    repeated_with_changes = True
                    break

            concept_is_state_like = (
                self._is_state_like_concept(
                    column_profile.concept
                )
            )

            # =================================================
            # State-like concept
            #
            # Example:
            # installedCapacity:
            # 364 MW (2024)
            # 400 MW (2026)
            #
            # This is a changing STATE, not a sensor-like
            # observation.
            # =================================================

            if (
                repeated_with_changes
                and concept_is_state_like
            ):
                column_profile.role = (
                    SemanticRole.ATTRIBUTE
                )

                column_profile.knowledge_kind = (
                    KnowledgeKind.TEMPORAL_STATE
                )

                column_profile.time_column = (
                    column_profile.time_column
                    or refined.time_columns[0]
                )

                message = (
                    f"Column '{source_column}' was "
                    f"refined to temporal_state: "
                    f"canonical concept "
                    f"'{column_profile.concept}' is "
                    f"state-like and changes for the "
                    f"same entity across time."
                )

                if message not in refined.warnings:
                    refined.warnings.append(
                        message
                    )

                continue

            # =================================================
            # Ordinary attributes changing over time
            # =================================================

            if (
                repeated_with_changes
                and column_profile.role
                == SemanticRole.ATTRIBUTE
            ):
                column_profile.knowledge_kind = (
                    KnowledgeKind.TEMPORAL_STATE
                )

                column_profile.time_column = (
                    column_profile.time_column
                    or refined.time_columns[0]
                )

                continue

            # =================================================
            # Measurements
            #
            # Example:
            # generation
            # water level
            # flow
            # temperature
            #
            # A timestamped measurement is an Observation.
            # =================================================

            if (
                column_profile.role
                == SemanticRole.MEASUREMENT
            ):
                column_profile.knowledge_kind = (
                    KnowledgeKind.OBSERVATION
                )

                column_profile.time_column = (
                    column_profile.time_column
                    or refined.time_columns[0]
                )

                continue

            # =================================================
            # Unknown temporal attribute
            # =================================================

            if (
                repeated_with_time
                and column_profile.knowledge_kind
                == KnowledgeKind.UNKNOWN
            ):
                message = (
                    f"Column '{source_column}' appears "
                    f"in repeated time-indexed records "
                    f"but no clear changing state was "
                    f"detected."
                )

                if message not in refined.warnings:
                    refined.warnings.append(
                        message
                    )

        return refined
