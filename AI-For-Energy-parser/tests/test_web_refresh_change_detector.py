from src.web_refresh.change_detector import (
    WebChangeDetector,
)


def make_fact(
    *,
    value: float,
    fact_id: str,
):
    return {
        "canonical_fact_id":
        fact_id,

        "global_entity_id":
        "entity-1",

        "resolved_canonical_name":
        "Example",

        "subject_name":
        "Example",

        "parameter":
        "capacity",

        "value":
        value,

        "value_text":
        None,

        "unit":
        "MW",

        "observed_date":
        "2026-01-01",

        "period_year":
        None,

        "comparator":
        None,

        "source_name":
        "kegoc",

        "source_url":
        "https://example.org",

        "metadata":
        {},
    }


def test_first_seen_fact_is_new():
    events, state = (
        WebChangeDetector()
        .compare(
            current_facts=[
                make_fact(
                    value=10.0,
                    fact_id="f1",
                )
            ],
            prior_state={
                "facts":
                {},

                "sources":
                {},
            },
            snapshot_by_source={
                "kegoc":
                "abc",
            },
        )
    )

    assert (
        events[
            0
        ][
            "event"
        ]
        == "NEW"
    )

    fact = next(
        iter(
            state[
                "facts"
            ].values()
        )
    )

    assert (
        fact[
            "status"
        ]
        == "CURRENT"
    )

    assert (
        fact[
            "version"
        ]
        == 1
    )


def test_changed_value_supersedes_previous_version():
    detector = (
        WebChangeDetector()
    )

    _events, first_state = (
        detector.compare(
            current_facts=[
                make_fact(
                    value=10.0,
                    fact_id="f1",
                )
            ],
            prior_state={
                "facts":
                {},

                "sources":
                {},
            },
            snapshot_by_source={
                "kegoc":
                "abc",
            },
        )
    )

    events, second_state = (
        detector.compare(
            current_facts=[
                make_fact(
                    value=11.0,
                    fact_id="f2",
                )
            ],
            prior_state=first_state,
            snapshot_by_source={
                "kegoc":
                "def",
            },
        )
    )

    assert (
        events[
            0
        ][
            "event"
        ]
        == "CHANGED"
    )

    fact = next(
        iter(
            second_state[
                "facts"
            ].values()
        )
    )

    assert (
        fact[
            "version"
        ]
        == 2
    )

    assert (
        fact[
            "supersedes"
        ]
        == "f1"
    )

    assert (
        fact[
            "history"
        ][
            0
        ][
            "status"
        ]
        == "SUPERSEDED"
    )
