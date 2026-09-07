from src.web_relations.ids import (
    stable_relation_candidate_id,
)


def test_relation_candidate_id_is_deterministic():
    first = stable_relation_candidate_id(
        source_name="gem-hydropower",
        subject_entity_id="e1",
        predicate="DESCRIBES",
        object_entity_id="e2",
    )

    second = stable_relation_candidate_id(
        source_name="gem-hydropower",
        subject_entity_id="e1",
        predicate="DESCRIBES",
        object_entity_id="e2",
    )

    assert first == second
