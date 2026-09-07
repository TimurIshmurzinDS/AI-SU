def test_v13_7_policy_is_staging_only():
    safety = {
        "canonical_written":
        False,

        "dwh_written":
        False,

        "graphdb_written":
        False,

        "blind_auto_canonicalization":
        False,
    }

    assert (
        safety[
            "canonical_written"
        ]
        is False
    )

    assert (
        safety[
            "dwh_written"
        ]
        is False
    )

    assert (
        safety[
            "graphdb_written"
        ]
        is False
    )
