from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RelationRule:
    source_name: str

    subject_name: str
    subject_type: str

    predicate: str

    object_name: str
    object_type: str

    required_evidence_terms: tuple[str, ...]
    confidence: float


RULES = [
    RelationRule(
        source_name="gem-hydropower",

        subject_name="Global Hydropower Tracker",
        subject_type="dataset",

        predicate="DESCRIBES",

        object_name="Global hydropower sector",
        object_type="global_hydropower_sector",

        required_evidence_terms=(
            "hydropower",
        ),

        confidence=0.90,
    ),

    RelationRule(
        source_name="iha-outlook-2025",

        subject_name="Global hydropower sector",
        subject_type="global_hydropower_sector",

        predicate="HAS_REGIONAL_METRIC",

        object_name="Europe",
        object_type="region",

        required_evidence_terms=(
            "Europe",
            "hydropower",
        ),

        confidence=0.92,
    ),
]
