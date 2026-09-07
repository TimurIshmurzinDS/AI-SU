from src.sources.connectors.web_registry import WebConnectorRegistry
from src.orchestration.all_sources import build_plan


def test_gem_wiki_is_kazakhstan_only():
    profile = WebConnectorRegistry().get("gem-wiki")
    assert profile.seed_urls == (
        "https://www.gem.wiki/Category%3AHydroelectric_power_plants_in_Kazakhstan",
    )
    assert profile.metadata.get("scope") == "kazakhstan_hydroplant_only"


def test_global_hydropower_seed_is_removed():
    profile = WebConnectorRegistry().get("gem-wiki")
    assert not any(
        url.rstrip("/").endswith("Category%3AHydroelectric_power_plants")
        for url in profile.seed_urls
    )


def test_ingest_all_uses_small_kazakhstan_wiki_budget():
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


def test_ingest_all_requires_kazakhstan_relevance():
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


def test_gem_wiki_is_optional_but_nonempty_guarded():
    plan = build_plan(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=True,
        max_historical_items=3,
    )
    wiki = next(stage for stage in plan if stage.name == "gem-wiki-datalake")
    assert wiki.required is False
    cmd = wiki.command
    assert cmd[cmd.index("--min-selected") + 1] == "1"
