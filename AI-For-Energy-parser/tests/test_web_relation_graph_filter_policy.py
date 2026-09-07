from src.canonical.relations import (
    CanonicalRelation,
)


def test_projection_source_metadata_is_explicit():
    relation = CanonicalRelation(
        relation_id="r1",
        subject_entity_id="e1",
        predicate="DESCRIBES",
        object_entity_id="e2",
        metadata={
            "projection_source":
            "web_relations_v13_6b",
        },
    )

    assert (
        relation.metadata[
            "projection_source"
        ]
        == "web_relations_v13_6b"
    )
