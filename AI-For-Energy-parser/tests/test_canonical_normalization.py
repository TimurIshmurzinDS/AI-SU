from src.canonical.normalization import (
    canonical_display_name,
    normalized_entity_name,
)


def test_name_normalization_is_conservative():
    assert (
        normalized_entity_name(
            "Талас өз. — Жасөркен а."
        )
        == normalized_entity_name(
            "Талас өз. - Жасөркен а."
        )
    )

    assert (
        canonical_display_name(
            "  Талас   өз. — Жасөркен а. "
        )
        == "Талас өз. - Жасөркен а."
    )


def test_no_fuzzy_transliteration_merge():
    assert (
        normalized_entity_name("Талас өз.")
        != normalized_entity_name("Talas River")
    )
