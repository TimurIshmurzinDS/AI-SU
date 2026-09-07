from src.web_semantics.consistency import (
    ensure_fact_subject_entities,
    unresolved_fact_subjects,
)
from src.web_semantics.models import (
    WebSemanticFact,
    WebSemanticPreview,
)


def test_fact_subject_is_materialized_as_entity():
    preview = WebSemanticPreview(
        source_name="test",
        source_url="https://example.org",
        facts=[
            WebSemanticFact(
                subject_type="region",
                subject_name="Europe",
                parameter="hydropower_generation",
                value=680.0,
                unit="TWh",
                source_text="Europe saw 680 TWh.",
            )
        ],
    )

    added = (
        ensure_fact_subject_entities(
            preview
        )
    )

    assert added == [
        (
            "region",
            "Europe",
        )
    ]

    assert (
        unresolved_fact_subjects(
            preview
        )
        == []
    )

    assert any(
        entity.entity_type
        == "region"
        and entity.canonical_name
        == "Europe"
        for entity
        in preview.entities
    )
