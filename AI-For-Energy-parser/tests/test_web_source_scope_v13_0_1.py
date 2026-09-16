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


def test_kegoc_profile_stays_on_curated_official_electricity_pages():
    profile = (
        WebConnectorRegistry()
        .get(
            "kegoc"
        )
    )

    assert profile.allowed_path_prefixes == (
        "/ru/electric-power/elektroenergetika-kazakhstana/",
        "/ru/electric-power/natsionalnaya-energosistema/",
        "/ru/about/struktura-kompanii/filialy-mes/",
    )
