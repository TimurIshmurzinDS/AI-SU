from src.web_relations.validator import (
    ALLOWED_PREDICATES,
)


def test_unsafe_inferred_relations_not_allowed():
    assert (
        "OPERATED_BY"
        not in ALLOWED_PREDICATES
    )

    assert (
        "LOCATED_IN"
        not in ALLOWED_PREDICATES
    )

    assert (
        "PART_OF"
        not in ALLOWED_PREDICATES
    )
