from src.sources.connectors.web_registry import WebConnectorRegistry
from src.orchestration.all_sources import build_plan


def test_gem_wiki_uses_curated_kazakhstan_hydropower_category_seed():
    profile = WebConnectorRegistry().get("gem-wiki")
    assert profile.seed_urls == (
        "https://www.gem.wiki/Category%3AHydroelectric_power_plants_in_Kazakhstan",
    )
    assert not any("Special%3ASearch" in url for url in profile.seed_urls)


def test_gem_wiki_profile_is_kazakhstan_only():
    profile = WebConnectorRegistry().get("gem-wiki")
    assert profile.metadata.get("scope") == "kazakhstan_hydroplant_only"


def test_all_source_plan_uses_country_budget_and_guard():
    plan = build_plan(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=True,
        max_historical_items=3,
    )
    wiki = next(stage for stage in plan if stage.name == "gem-wiki-datalake")
    cmd = wiki.command
    assert cmd[cmd.index("--max-depth") + 1] == "1"
    assert cmd[cmd.index("--max-pages") + 1] == "30"
    assert cmd[cmd.index("--max-resources") + 1] == "50"
    assert cmd[cmd.index("--min-selected") + 1] == "1"
    assert "--fail-on-partial" in cmd


def test_gem_wiki_terms_prioritize_kazakhstan():
    plan = build_plan(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=True,
        max_historical_items=3,
    )
    wiki = next(stage for stage in plan if stage.name == "gem-wiki-datalake")
    cmd = wiki.command
    terms = [
        cmd[i + 1]
        for i, value in enumerate(cmd[:-1])
        if value == "--relevance-term"
    ]
    assert "Kazakhstan" in terms
    assert "Kazakh" in terms


def test_gem_wiki_remains_optional():
    plan = build_plan(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=True,
        max_historical_items=3,
    )
    wiki = next(stage for stage in plan if stage.name == "gem-wiki-datalake")
    assert wiki.required is False
