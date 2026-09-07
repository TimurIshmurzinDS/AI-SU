from src.sources.automatic.web_harvester import WebSourceHarvester
from src.sources.models import DiscoveredResource
from src.orchestration.all_sources import build_plan
from src.backfill.full_pipeline import _merge_numeric_stats


def test_relevance_filter_excludes_non_hydropower_resources():
    resources = [
        DiscoveredResource(url="https://www.gem.wiki/Category:Coal_Issues", label="Coal Issues", metadata={"resource_kind": "page_snapshot"}),
        DiscoveredResource(url="https://www.gem.wiki/Global_Hydropower_Tracker", label="Global Hydropower Tracker", metadata={"resource_kind": "page_snapshot"}),
        DiscoveredResource(url="https://www.gem.wiki/Reservoir_example", label="Reservoir example", metadata={"resource_kind": "page_snapshot"}),
    ]
    selected = WebSourceHarvester.select_resources(
        resources,
        resource_kinds=None,
        relevance_terms={"hydropower", "reservoir"},
        limit=100,
    )
    assert [r.label for r in selected] == ["Global Hydropower Tracker", "Reservoir example"]


def test_relevance_filter_respects_resource_kind_too():
    resources = [
        DiscoveredResource(url="https://x/hydropower.pdf", label="Hydropower PDF", metadata={"resource_kind": "file"}),
        DiscoveredResource(url="https://x/hydropower", label="Hydropower page", metadata={"resource_kind": "page_snapshot"}),
    ]
    selected = WebSourceHarvester.select_resources(
        resources,
        resource_kinds={"file"},
        relevance_terms={"hydropower"},
        limit=100,
    )
    assert len(selected) == 1
    assert selected[0].metadata["resource_kind"] == "file"


def test_all_sources_gem_wiki_is_relevance_scoped_and_partial_strict():
    plan = build_plan(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=True,
        max_historical_items=3,
    )
    wiki = next(s for s in plan if s.name == "gem-wiki-datalake")
    assert "--relevance-term" in wiki.command
    assert "hydropower" in wiki.command
    assert "--fail-on-partial" in wiki.command
    assert wiki.required is False


def test_recursive_quality_aggregation():
    target = {}
    _merge_numeric_stats(target, {"facts": 5, "decisions": {"VALIDATED": 2, "REVIEW": 3}})
    _merge_numeric_stats(target, {"facts": 7, "decisions": {"VALIDATED": 4, "REJECTED": 3}})
    assert target == {
        "facts": 12,
        "decisions": {"VALIDATED": 6, "REVIEW": 3, "REJECTED": 3},
    }
