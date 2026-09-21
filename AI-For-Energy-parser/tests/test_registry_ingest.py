from datetime import date

from src.orchestration.registry_ingest import plan


def test_registry_ingest_plan_covers_allowed_sources_and_excludes_nisvr():
    stages = plan(apply=True, start=date(2026, 9, 15), end=date(2026, 9, 21))
    sources = {stage.source for stage in stages}

    assert {
        "kazhydromet", "data-egov", "samruk-energy", "korem", "geonames",
        "hydrolakes", "hydrorivers+hydrobasins+hydrolakes", "openstreetmap",
        "copernicus", "global-dam-watch", "nisvr",
    } <= sources
    nisvr = next(stage for stage in stages if stage.source == "nisvr")
    assert nisvr.status == "SKIPPED"
    assert nisvr.command == []
    assert nisvr.blocker == "EXCLUDED_FROM_AUTOMATED_INGESTION"
