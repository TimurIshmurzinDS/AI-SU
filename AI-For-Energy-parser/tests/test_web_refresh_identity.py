from src.web_refresh.identity import (
    fact_identity_key,
    fact_value_signature,
)


def test_value_change_does_not_change_identity_key():
    first = {
        "global_entity_id":
        "e1",

        "parameter":
        "capacity",

        "observed_date":
        "2026-01-01",

        "period_year":
        None,

        "value":
        10.0,

        "unit":
        "MW",
    }

    second = {
        **first,
        "value":
        11.0,
    }

    assert (
        fact_identity_key(
            first
        )
        == fact_identity_key(
            second
        )
    )

    assert (
        fact_value_signature(
            first
        )
        != fact_value_signature(
            second
        )
    )


def test_different_period_year_is_different_identity():
    first = {
        "global_entity_id":
        "e1",

        "parameter":
        "generation",

        "period_year":
        2024,
    }

    second = {
        **first,
        "period_year":
        2025,
    }

    assert (
        fact_identity_key(
            first
        )
        != fact_identity_key(
            second
        )
    )
