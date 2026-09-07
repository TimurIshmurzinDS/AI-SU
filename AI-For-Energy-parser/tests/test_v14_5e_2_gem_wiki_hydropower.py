from src.sources.connectors.web_registry import WebConnectorRegistry
from src.orchestration.all_sources import build_plan


def test_gem_wiki_uses_kazakhstan_hydropower_category_seed():
    profile = WebConnectorRegistry().get("gem-wiki")
    assert profile.seed_urls == (
        "https://www.gem.wiki/Category%3AHydroelectric_power_plants_in_Kazakhstan",
    )
    assert all("Main_Page" not in url for url in profile.seed_urls)
    assert all("Special%3ASearch" not in url for url in profile.seed_urls)


def test_gem_wiki_source_is_still_domain_scoped():
    profile = WebConnectorRegistry().get("gem-wiki")
    policy = profile.policy(max_depth=1)
    assert "www.gem.wiki" in policy.allowed_domains
    assert "gem.wiki" in policy.allowed_domains


def test_all_source_plan_uses_kazakhstan_scoped_wiki_crawl():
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
    terms = [
        cmd[i + 1]
        for i, value in enumerate(cmd[:-1])
        if value == "--relevance-term"
    ]
    assert "Kazakhstan" in terms
    assert "Kazakh" in terms


def test_wiki_remains_optional_in_all_source_ingestion():
    plan = build_plan(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=True,
        max_historical_items=3,
    )
    wiki = next(stage for stage in plan if stage.name == "gem-wiki-datalake")
    assert wiki.required is False
