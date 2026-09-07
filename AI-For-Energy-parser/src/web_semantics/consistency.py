from __future__ import annotations

from src.web_semantics.models import (
    WebSemanticEntity,
    WebSemanticPreview,
)


def ensure_fact_subject_entities(
    preview: WebSemanticPreview,
) -> list[
    tuple[
        str,
        str,
    ]
]:
    """
    Guarantee that every fact subject has an entity candidate.

    This does not perform fuzzy matching or cross-source resolution.
    It only materializes the exact subject identity already asserted by
    the deterministic adapter.

    Returns a list of (entity_type, canonical_name) items that were added.
    """

    existing = {
        (
            entity.entity_type,
            entity.canonical_name,
        )
        for entity
        in preview.entities
    }

    added = []

    for fact in preview.facts:
        key = (
            fact.subject_type,
            fact.subject_name,
        )

        if key in existing:
            continue

        preview.entities.append(
            WebSemanticEntity(
                entity_type=(
                    fact.subject_type
                ),
                canonical_name=(
                    fact.subject_name
                ),
                confidence=(
                    fact.confidence
                ),
                source_text=(
                    fact.source_text
                ),
                metadata={
                    "materialized_from":
                    "fact_subject",
                },
            )
        )

        existing.add(
            key
        )

        added.append(
            key
        )

    return added


def unresolved_fact_subjects(
    preview: WebSemanticPreview,
) -> list[
    tuple[
        str,
        str,
    ]
]:
    existing = {
        (
            entity.entity_type,
            entity.canonical_name,
        )
        for entity
        in preview.entities
    }

    missing = []

    for fact in preview.facts:
        key = (
            fact.subject_type,
            fact.subject_name,
        )

        if (
            key not in existing
            and key not in missing
        ):
            missing.append(
                key
            )

    return missing
