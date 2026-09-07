from src.sources.connectors.web_registry import (
    WebConnectorRegistry,
)


def test_initial_web_sources_registered():
    registry = (
        WebConnectorRegistry()
    )

    names = set(
        registry.names()
    )

    assert {
        "kegoc",
        "gem-hydropower",
        "iha-outlook-2025",
        "gem-wiki",
    } <= names


def test_kegoc_profile_is_domain_limited():
    profile = (
        WebConnectorRegistry()
        .get(
            "kegoc"
        )
    )

    policy = profile.policy()

    assert (
        "www.kegoc.kz"
        in policy.allowed_domains
    )

    assert (
        "/ru/electric-power/"
        "elektroenergetika-kazakhstana/"
        in policy.allowed_path_prefixes
    )
