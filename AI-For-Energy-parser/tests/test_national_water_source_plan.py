import json
from datetime import date
from pathlib import Path

from src.orchestration.all_sources import SOURCE_PLAN, build_plan
from src.orchestration.registry_ingest import plan as registry_plan


ROOT = Path(__file__).resolve().parents[1]


def test_all_sources_declares_auditable_national_water_pipeline():
    assert {
        "kazhydromet-water",
        "data-egov-water",
        "geonames-kazakhstan-hydro",
        "hydrolakes-kazakhstan",
        "openstreetmap-kazakhstan-hydro",
        "copernicus-kazakhstan",
    } <= set(SOURCE_PLAN)

    stages = build_plan(
        from_date="2026-10-01",
        to_date="2026-10-20",
        apply=True,
    )
    national = next(stage for stage in stages if stage.name == "kazakhstan-water-national")
    assert national.command[-1] == "--apply"
    assert national.source == "national-water-registry"


def test_registry_plan_is_country_wide_and_keeps_blocked_sources_explicit():
    stages = registry_plan(
        apply=True,
        start=date(2026, 10, 1),
        end=date(2026, 10, 20),
    )
    by_source = {stage.source: stage for stage in stages}

    assert "national" in by_source["kegoc"].name
    current = next(stage for stage in stages if stage.source == "kazhydromet" and stage.name == "acquire-current")
    assert current.command[current.command.index("--region") + 1] == "all"
    assert by_source["global-dam-watch"].status == "SKIPPED"
    assert by_source["global-dam-watch"].blocker
    assert by_source["nisvr"].status == "SKIPPED"
    assert by_source["nisvr"].blocker == "EXCLUDED_FROM_AUTOMATED_INGESTION"


def test_enabled_water_reference_and_eo_sources_are_described_at_kazakhstan_scope():
    registry = json.loads((ROOT / "src" / "sources" / "registry.json").read_text(encoding="utf-8"))
    by_id = {item["source_id"]: item for item in registry}

    for source_id in (
        "kazhydromet", "hydrolakes", "hydrorivers", "hydrobasins",
        "osm_eo_hydro", "geonames", "copernicus",
    ):
        source = by_id[source_id]
        assert source["enabled"] is True
        assert "kazakhstan" in source["scope"].casefold()
        assert "ile-balkhash" not in source["scope"].casefold()
