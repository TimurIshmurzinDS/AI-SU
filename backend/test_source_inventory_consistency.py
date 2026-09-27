from backend.source_inventory import source_inventory


def test_registry_exposes_typed_metrics_and_reconciles_scope():
    sources = source_inventory()

    assert sources
    for source in sources:
        assert source["basin_records"] == (
            source["record_scope_breakdown"]["BASIN_DIRECT"]
            + source["record_scope_breakdown"]["BASIN_ENTITY_LINKED"]
        )
        assert source["parsed_records"] >= 0
        assert source["canonical_created_entities"] >= 0
        assert source["canonical_linked_entities"] >= 0
        assert source["application_entities"] >= 0
        assert source["reference_spatial_features"] >= 0


def test_excluded_nisvr_has_no_automated_assets():
    nisvr = next(source for source in source_inventory() if source["source_id"] == "nisvr")

    assert nisvr["status"] == "EXCLUDED"
    assert nisvr["raw_assets"] == 0
    assert nisvr["parsed_records"] == 0


def test_copernicus_keeps_eo_metrics_separate_from_aoi_assets():
    copernicus = next(
        source for source in source_inventory() if source["source_id"] == "copernicus"
    )

    assert copernicus["eo_metrics"] is not None
    assert copernicus["eo_metrics"]["raw_catalog_assets"] == copernicus["raw_assets"]
    assert copernicus["eo_metrics"]["eo_ready_entities"] >= copernicus["raw_assets"]

