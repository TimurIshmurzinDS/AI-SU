from src.sources.connectors.web_registry import (
    WebConnectorRegistry,
)


def test_gem_hydropower_does_not_allow_other_tracker_paths():
    profile = (
        WebConnectorRegistry()
        .get(
            "gem-hydropower"
        )
    )

    assert (
        profile.allowed_path_prefixes
        == (
            "/projects/global-hydropower-tracker",
        )
    )


def test_kegoc_profile_stays_on_electricity_overview_page():
    profile = (
        WebConnectorRegistry()
        .get(
            "kegoc"
        )
    )

    assert (
        profile.allowed_path_prefixes
        == (
            "/ru/electric-power/"
            "elektroenergetika-kazakhstana/",
        )
    )
