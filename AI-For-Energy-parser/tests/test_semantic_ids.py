from src.semantics.ids import (
    assertion_id,
    relation_id,
)


def test_relation_id_is_stable():
    first = relation_id(
        subject_entity_id="station",
        predicate="OBSERVES",
        object_entity_id="river",
    )

    second = relation_id(
        subject_entity_id="station",
        predicate="observes",
        object_entity_id="river",
    )

    assert first == second
    assert first.startswith(
        "rel_"
    )


def test_assertion_id_is_asset_specific():
    first = assertion_id(
        relation_id_value="rel_1",
        asset_id="asset_1",
        source_name="kazhydromet",
    )

    second = assertion_id(
        relation_id_value="rel_1",
        asset_id="asset_2",
        source_name="kazhydromet",
    )

    assert first != second
