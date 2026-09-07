from src.canonical.name_cleanup import EntityNameCleaner


def test_kazhydromet_trailing_footnote_is_not_identity():
    result = EntityNameCleaner().clean(
        source_name="kazhydromet",
        raw_name="Токташ өз.-Жауғаш-Батыр а.***",
    )

    assert (
        result.canonical_name
        == "Токташ өз.-Жауғаш-Батыр а."
    )

    assert (
        result.annotations[
            "source_footnote_marker"
        ]
        == "***"
    )


def test_generic_source_keeps_stars():
    result = EntityNameCleaner().clean(
        source_name="other_source",
        raw_name="Station ***",
    )

    assert (
        result.canonical_name
        == "Station ***"
    )
