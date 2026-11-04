from shapely.geometry import shape

from scripts import build_open_water_aois as builder


def test_real_registry_keeps_balkhash_ili_and_delta_as_distinct_targets():
    result = builder.build_registry_document()
    components = {item["component_id"]: item for item in result["components"]}

    assert result["analysis_contract"] == "DISTINCT_TARGETS_NO_AREA_CONFLATION"
    assert set(result["object_scopes"]) == {
        "BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"
    }
    assert set(components) == {
        "balkhash-physical-reference-v1",
        "balkhash-search-envelope-5km-v1",
        "ili-kazakhstan-search-corridor-1.5km-v1",
        "ili-delta-ramsar-west-analytical-envelope-v1",
    }
    assert components["balkhash-physical-reference-v1"]["complete_reference_geometry"] is True
    assert components["balkhash-search-envelope-5km-v1"]["analysis_policy"] == {
        "target_association": "CONNECTED_TO_REFERENCE_SEED",
        "reference_component_id": "balkhash-physical-reference-v1",
        "reported_metric": "associated_surface_water_area",
    }
    assert components["ili-kazakhstan-search-corridor-1.5km-v1"]["analysis_policy"]["target_association"] == "ALL_CLASSIFIED_WATER_WITHIN_AOI"
    assert all(
        not item["complete_reference_geometry"]
        for key, item in components.items()
        if key != "balkhash-physical-reference-v1"
    )


def test_real_components_have_plausible_nonempty_extents_and_honest_evidence():
    result = builder.build_registry_document()
    components = {item["component_id"]: item for item in result["components"]}
    lake = components["balkhash-physical-reference-v1"]
    lake_search = components["balkhash-search-envelope-5km-v1"]
    river = components["ili-kazakhstan-search-corridor-1.5km-v1"]
    delta = components["ili-delta-ramsar-west-analytical-envelope-v1"]

    assert 15_000 < lake["area_km2"] < 20_000
    assert lake_search["area_km2"] > lake["area_km2"]
    assert 1_000 < river["area_km2"] < 10_000
    assert 1_000 < delta["area_km2"] < 10_000
    assert shape(river["geometry"]).bounds[2] <= 80.6
    assert shape(delta["geometry"]).intersection(shape(lake["geometry"])).area < 1e-10
    assert delta["source"]["evidence_geometry_kind"] == "CONTROL_POINTS_DERIVED_POLYGON"
    assert delta["source"]["official_polygon_publicly_available"] is False
    assert delta["source"]["official_reported_site_area_km2"] == 9766.303
    assert "not an exact official boundary" in " ".join(delta["limitations"]).lower()


def test_geojson_export_retains_registry_checksums_and_target_identity():
    registry = builder.build_registry_document()
    feature_collection = builder.as_feature_collection(registry)

    assert feature_collection["type"] == "FeatureCollection"
    assert feature_collection["registry_version"] == registry["registry_version"]
    assert len(feature_collection["features"]) == 4
    for feature, component in zip(feature_collection["features"], registry["components"], strict=True):
        assert feature["geometry"] == component["geometry"]
        assert feature["properties"]["component_id"] == component["component_id"]
        assert feature["properties"]["geometry_sha256"] == component["geometry_sha256"]


def test_compact_manifest_references_geojson_instead_of_duplicating_geometry():
    registry = builder.build_registry_document()
    manifest = builder.as_compact_manifest(registry, geojson_name="aoi-registry-v1.geojson")

    assert manifest["components_sha256"] == registry["components_sha256"]
    assert all("geometry" not in item for item in manifest["components"])
    assert all(item["geometry_ref"].startswith("aoi-registry-v1.geojson#") for item in manifest["components"])
