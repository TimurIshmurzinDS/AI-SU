import json
from pathlib import Path

import pytest

from backend.analytics import hydro_service


ROOT = Path(__file__).resolve().parents[2]


def feature(
    reference_id,
    coordinates,
    *,
    basin="IRTYSH",
    canonical_entity_ids=None,
    feature_type="RIVER_REACH",
    discharge=None,
):
    return {
        "reference_feature_id": reference_id,
        "source_feature_id": reference_id.removeprefix("reach-"),
        "feature_type": feature_type,
        "feature_name": f"River {reference_id}",
        "geometry_json": {"type": "LineString", "coordinates": coordinates},
        "geometry_crs": "EPSG:4326",
        "basin_ids": [basin],
        "canonical_entity_ids": list(canonical_entity_ids or []),
        "source_asset_id": "asset-hydrorivers",
        "source_checksum": "a" * 64,
        "source_version": "v1.0",
        "identity_status": "RESOLVED" if canonical_entity_ids else "UNRESOLVED",
        "source_properties": {"DIS_AV_CMS": discharge} if discharge is not None else {},
    }


def test_map_catalog_exposes_stable_layer_semantics_bounds_and_counts(monkeypatch):
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: [
        feature("reach-100", [[70, 50], [71, 50]], basin="ISHIM"),
        feature(
            "lake-200", [[80, 50], [81, 50]], basin="IRTYSH",
            feature_type="LAKE_POLYGON",
        ),
    ])
    catalog = hydro_service.map_catalog()

    assert catalog["country_code"] == "KZ"
    assert catalog["bounds"] == [46.0, 40.0, 88.0, 56.0]
    assert {layer["id"] for layer in catalog["layers"]} >= {
        "river_reaches", "water_basins", "hydro_entities", "observations"
    }
    assert all(layer["geometry_semantics"] for layer in catalog["layers"])
    assert catalog["total_features"] == 2
    assert catalog["feature_counts"] == {"lake_polygon": 1, "river_reach": 1}
    assert catalog["basin_counts"] == {"IRTYSH": 1, "ISHIM": 1}


def test_verified_waterbody_name_keeps_osm_provenance_and_does_not_name_other_objects():
    lake = feature("lake-123", [[80, 45], [81, 46]], feature_type="lake_polygon")
    lake["source_feature_id"] = "123"
    lake["feature_name"] = None
    river = feature("reach-123", [[80, 45], [81, 46]])
    river["source_feature_id"] = "123"
    enriched = hydro_service._apply_published_waterbody_names([lake, river], {"123": {
        "feature_name": "Алакөл", "name_source_feature_id": "way/42",
        "source_url": "https://www.openstreetmap.org/way/42", "intersection_over_union": .9,
    }})
    assert enriched[0]["feature_name"] == "Алакөл"
    assert enriched[0]["name_evidence"] == "OPENSTREETMAP_POLYGON_OVERLAP"
    assert enriched[1]["feature_name"] == "River reach-123"
    mapped = hydro_service._map_feature(enriched[0])
    assert mapped["properties"]["name_source_url"] == "https://www.openstreetmap.org/way/42"


def test_monitoring_network_names_reaches_and_propagates_only_within_same_river_system():
    direct = feature("reach-100", [[76.9, 43.8], [77.1, 43.9]], basin="BALKHASH_ALAKOL")
    direct["feature_name"] = None
    direct["source_properties"]["MAIN_RIV"] = 900
    same_system = feature("reach-101", [[77.1, 43.9], [77.4, 44.0]], basin="BALKHASH_ALAKOL")
    same_system["feature_name"] = None
    same_system["source_properties"]["MAIN_RIV"] = 900
    other = feature("reach-200", [[78, 44], [79, 44]], basin="BALKHASH_ALAKOL")
    other["feature_name"] = None
    other["source_properties"]["MAIN_RIV"] = 901

    enriched = hydro_service._enrich_river_names_from_monitoring([
        direct, same_system, other,
    ], [{
        "name": "р. Иле — г. Конаев",
        "lat": 43.88,
        "lon": 77.02,
        "basin_id": "BALKHASH_ALAKOL",
    }])

    assert enriched[0]["feature_name"] == "Иле"
    assert enriched[0]["name_evidence"] == "KAZHYDROMET_STATION_SPATIAL_MATCH"
    assert enriched[1]["feature_name"] == "Иле"
    assert enriched[1]["name_evidence"] == "HYDRORIVERS_MAIN_RIVER_SYSTEM_PROPAGATION"
    assert enriched[2]["feature_name"] is None


def test_named_osm_geometry_names_only_spatially_matching_reaches():
    matching = feature("reach-ile", [[76.9, 43.8], [77.1, 43.9]], basin="BALKHASH_ALAKOL")
    matching["feature_name"] = None
    remote = feature("reach-remote", [[78, 45], [79, 45]], basin="BALKHASH_ALAKOL")
    remote["feature_name"] = None
    osm_features = [{
        "type": "Feature",
        "id": "way/42",
        "geometry": {"type": "LineString", "coordinates": [[76.9, 43.8002], [77.1, 43.9002]]},
        "properties": {"name": "Иле", "osm_ref": "way/42", "waterway": "river"},
    }]

    enriched = hydro_service._enrich_river_names_from_osm(
        [matching, remote], osm_features,
    )

    assert enriched[0]["feature_name"] == "Иле"
    assert enriched[0]["name_evidence"] == "OPENSTREETMAP_GEOMETRY_MATCH"
    assert enriched[1]["feature_name"] is None


def test_published_osm_name_links_apply_by_exact_hydrorivers_id_only():
    matching = feature("reach-ile", [[76.9, 43.8], [77.1, 43.9]])
    matching["feature_name"] = None
    existing = feature("reach-existing", [[78, 45], [79, 45]])
    existing["feature_name"] = "Official existing name"
    links = {
        matching["source_feature_id"]: {
            "feature_name": "Ile",
            "name_source_feature_id": "way/42",
        },
        existing["source_feature_id"]: {
            "feature_name": "Must not replace",
            "name_source_feature_id": "way/99",
        },
    }

    enriched = hydro_service._apply_published_osm_name_links(
        [matching, existing], links,
    )

    assert enriched[0]["feature_name"] == "Ile"
    assert enriched[0]["name_evidence"] == "OPENSTREETMAP_GEOMETRY_MATCH"
    assert enriched[0]["name_source_feature_id"] == "way/42"
    assert enriched[1]["feature_name"] == "Official existing name"


def test_map_features_filters_bbox_category_basin_and_limit(monkeypatch):
    rows = [
        feature("reach-100", [[70, 50], [71, 50]], basin="ISHIM"),
        feature("reach-200", [[80, 50], [81, 50]], basin="IRTYSH"),
        feature("reach-300", [[82, 50], [83, 50]], basin="IRTYSH"),
    ]
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    result = hydro_service.map_features(
        bbox=(79, 49, 84, 51),
        zoom=7,
        categories={"river_reach"},
        basin_id="IRTYSH",
        region_id=None,
        limit=1,
    )

    assert result["count"] == 1
    assert result["truncated"] is True
    assert result["features"][0]["id"] == "reach-200"
    assert result["features"][0]["properties"]["geometry_semantics"] == "REFERENCE_FEATURE"
    assert result["metadata"]["query"]["bbox"] == [79.0, 49.0, 84.0, 51.0]


def test_map_features_accepts_multiple_selected_basins(monkeypatch):
    rows = [
        feature("reach-ishim", [[70, 50], [71, 50]], basin="ISHIM"),
        feature("reach-irtysh", [[80, 50], [81, 50]], basin="IRTYSH"),
        feature("reach-aral", [[65, 45], [66, 45]], basin="ARAL_SYRDARYA"),
    ]
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    result = hydro_service.map_features(
        bbox=(60, 40, 84, 52),
        zoom=7,
        categories={"river_reach"},
        basin_id="ISHIM,IRTYSH",
        region_id=None,
        limit=100,
    )

    assert {item["id"] for item in result["features"]} == {"reach-ishim", "reach-irtysh"}
    assert result["metadata"]["query"]["basin_ids"] == ["IRTYSH", "ISHIM"]


def test_national_overview_prioritizes_major_rivers_across_full_view(monkeypatch):
    rows = [
        feature("reach-local", [[80, 50], [81, 50]], discharge=0.02),
        feature("reach-major", [[60, 48], [72, 49]], basin="ISHIM", discharge=240.0),
    ]
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    result = hydro_service.map_features(
        bbox=(46, 40, 88, 56),
        zoom=4,
        categories={"river_reach"},
        basin_id=None,
        region_id=None,
        limit=1,
    )

    assert result["features"][0]["id"] == "reach-major"
    assert result["features"][0]["properties"]["hydrology"]["discharge_m3_s"] == 240.0
    assert result["metadata"]["selection_strategy"] == "BASIN_BALANCED_HYDROLOGIC_IMPORTANCE"


def test_zoom_budget_keeps_national_geojson_bounded_for_the_browser(monkeypatch):
    rows = [
        feature(
            f"reach-{index}",
            [[60 + index * 0.0001, 48], [60.05 + index * 0.0001, 48.05]],
            basin="ISHIM" if index % 2 else "IRTYSH",
            discharge=1000 - index * 0.01,
        )
        for index in range(2_000)
    ]
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    result = hydro_service.map_features(
        bbox=(46, 40, 88, 56), zoom=4, categories={"river_reach"},
        basin_id=None, region_id=None, limit=5_000,
    )

    assert result["count"] <= 600
    assert result["metadata"]["query"]["requested_limit"] == 5_000
    assert result["metadata"]["query"]["effective_limit"] == 600


def test_national_zoom_declutters_minor_reaches_without_removing_them_from_catalogue(monkeypatch):
    rows = [
        feature("reach-minor", [[70, 50], [70.2, 50]], basin="ISHIM", discharge=2.9),
        feature("reach-major", [[70, 50.2], [71, 50.2]], basin="ISHIM", discharge=3.0),
    ]
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    result = hydro_service.map_features(
        bbox=(69, 49, 72, 51),
        zoom=5,
        categories={"river_reach"},
        basin_id=None,
        region_id=None,
        limit=100,
    )

    assert result["matched_count"] == 2
    assert [feature["id"] for feature in result["features"]] == ["reach-major"]


def test_national_overview_reserves_render_budget_for_every_basin(monkeypatch):
    basin_ids = [
        "ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM",
        "NURA_SARYSU", "SHU_TALAS", "TOBOL_TORGAI", "ZHAYIK_CASPIAN",
    ]
    rows = [
        feature(
            f"reach-balkhash-{index}",
            [[76 + index * 0.01, 44], [76.5 + index * 0.01, 44.2]],
            basin="BALKHASH_ALAKOL",
            discharge=10_000 - index,
        )
        for index in range(12)
    ]
    rows.extend(
        feature(
            f"reach-{basin.casefold()}",
            [[60 + index, 48], [60.4 + index, 48.2]],
            basin=basin,
            discharge=1,
        )
        for index, basin in enumerate(basin_ids)
        if basin != "BALKHASH_ALAKOL"
    )
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    result = hydro_service.map_features(
        bbox=(46, 40, 88, 56),
        zoom=4,
        categories={"river_reach"},
        basin_id=None,
        region_id=None,
        limit=8,
    )

    rendered_basins = {
        basin_id
        for item in result["features"]
        for basin_id in item["properties"]["basin_ids"]
    }
    assert rendered_basins == set(basin_ids)


def test_national_overview_allocates_official_basins_before_unassigned_rows(monkeypatch):
    basin_ids = [
        "ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM",
        "NURA_SARYSU", "SHU_TALAS", "TOBOL_TORGAI", "ZHAYIK_CASPIAN",
    ]
    rows = [
        feature(
            f"reach-{basin.casefold()}",
            [[60 + index, 48], [60.4 + index, 48.2]],
            basin=basin,
            discharge=1,
        )
        for index, basin in enumerate(basin_ids)
    ]
    unassigned = feature(
        "reach-unassigned",
        [[70, 45], [71, 45.2]],
        basin="",
        discharge=100_000,
    )
    unassigned["basin_ids"] = []
    rows.append(unassigned)
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    result = hydro_service.map_features(
        bbox=(46, 40, 88, 56), zoom=4, categories={"river_reach"},
        basin_id=None, region_id=None, limit=8,
    )

    assert {item["id"] for item in result["features"]} == {
        f"reach-{basin.casefold()}" for basin in basin_ids
    }
    assert result["metadata"]["unassigned_count"] == 1


def test_hydro_search_queries_full_reference_index_and_paginates_by_stable_id(monkeypatch):
    rows = [
        feature("reach-001", [[70, 50], [71, 50]], basin="ISHIM"),
        feature("reach-002", [[71, 50], [72, 50]], basin="ISHIM"),
        feature("reach-9000", [[80, 50], [81, 50]], basin="IRTYSH"),
    ]
    rows[1]["feature_name"] = "Target River Alpha"
    rows[2]["feature_name"] = "Target River Beta"
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    first = hydro_service.search_reference_features(
        query="target river", categories={"river_reach"}, basin_id=None,
        offset=0, limit=1,
    )
    second = hydro_service.search_reference_features(
        query="target river", categories={"river_reach"}, basin_id=None,
        offset=1, limit=1,
    )

    assert first["total"] == 2
    assert first["has_more"] is True
    assert first["features"][0]["id"] == "reach-002"
    assert second["total"] == 2
    assert second["has_more"] is False
    assert second["features"][0]["id"] == "reach-9000"
    assert second["features"][0]["geometry"]["type"] == "LineString"


def test_hydro_search_filters_national_index_by_basin_and_category(monkeypatch):
    river = feature("reach-100", [[70, 50], [71, 50]], basin="ISHIM")
    lake = feature(
        "lake-200", [[72, 50], [73, 50]], basin="NURA_SARYSU",
        feature_type="lake_polygon",
    )
    lake["geometry_json"] = {
        "type": "Polygon",
        "coordinates": [[[72, 50], [73, 50], [73, 51], [72, 51], [72, 50]]],
    }
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: [river, lake])

    result = hydro_service.search_reference_features(
        query="", categories={"lake_polygon"}, basin_id="NURA_SARYSU",
        offset=0, limit=20,
    )

    assert result["total"] == 1
    assert result["features"][0]["id"] == "lake-200"


def test_hydro_search_understands_russian_and_kazakh_major_lake_names(monkeypatch):
    rows = []
    for identifier, name, longitude in (
        ("lake-balkhash", "Balkhash", 74.0),
        ("lake-alakol", "Alakol", 81.0),
    ):
        row = feature(
            identifier,
            [[longitude, 45], [longitude + 0.5, 45]],
            basin="BALKHASH_ALAKOL",
            feature_type="lake_polygon",
        )
        row["feature_name"] = name
        row["geometry_json"] = {
            "type": "Polygon",
            "coordinates": [[[longitude, 45], [longitude + 0.5, 45], [longitude + 0.5, 45.5], [longitude, 45.5], [longitude, 45]]],
        }
        rows.append(row)
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    russian = hydro_service.search_reference_features(
        query="Балхаш", categories={"lake_polygon"}, basin_id=None,
        offset=0, limit=20,
    )
    kazakh = hydro_service.search_reference_features(
        query="Алакөл", categories={"lake_polygon"}, basin_id=None,
        offset=0, limit=20,
    )

    assert [item["id"] for item in russian["features"]] == ["lake-balkhash"]
    assert [item["id"] for item in kazakh["features"]] == ["lake-alakol"]


def test_map_features_reports_scope_counts_before_layer_filtering(monkeypatch):
    river = feature("reach-river", [[70, 50], [71, 50]], basin="ISHIM", discharge=4)
    lake = feature(
        "lake-waterbody",
        [[72, 50], [73, 50]],
        basin="ISHIM",
        feature_type="lake_polygon",
    )
    lake["geometry_json"] = {
        "type": "Polygon",
        "coordinates": [[[72, 50], [73, 50], [73, 51], [72, 51], [72, 50]]],
    }
    lake["source_properties"] = {"Lake_area": 12.5}
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: [river, lake])

    result = hydro_service.map_features(
        bbox=(69, 49, 74, 52),
        zoom=7,
        categories={"river_reach"},
        basin_id="ISHIM",
        region_id=None,
        limit=10,
    )

    assert result["metadata"]["scope_counts"] == {
        "lake_polygon": 1,
        "river_reach": 1,
    }
    assert result["metadata"]["matched_counts"] == {"river_reach": 1}
    assert result["metadata"]["rendered_counts"] == {"river_reach": 1}


def test_national_file_loader_assigns_every_source_feature_to_official_basin(tmp_path, monkeypatch):
    source_root = tmp_path / "hydro_kazakhstan"
    source_root.mkdir()
    rivers = source_root / "asset-rivers_kazakhstan_subset.geojson"
    rivers.write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {
                "HYRIV_ID": 101,
                "NEXT_DOWN": 0,
                "DIS_AV_CMS": 12.5,
                "LENGTH_KM": 22.0,
            },
            "geometry": {"type": "LineString", "coordinates": [[70, 50], [71, 50]]},
        }],
    }), encoding="utf-8")
    rivers.with_suffix(".json").write_text(json.dumps({
        "source_asset_id": "asset-rivers",
        "source_name": "HydroRIVERS",
        "source_sha256": "a" * 64,
        "dataset_version": "v1.0",
        "feature_count": 1,
    }), encoding="utf-8")
    monkeypatch.setenv("KZ_REFERENCE_HYDROGRAPHY_ROOT", str(source_root))
    monkeypatch.setattr(
        hydro_service,
        "_official_basin_features",
        lambda: ({
            "type": "Feature",
            "properties": {"basin_id": "ISHIM"},
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[69, 49], [72, 49], [72, 51], [69, 51], [69, 49]]],
            },
        },),
    )

    rows = hydro_service._load_national_reference_rows()

    assert len(rows) == 1
    assert rows[0]["basin_ids"] == ["ISHIM"]
    assert rows[0]["source_feature_id"] == "101"
    assert rows[0]["source_properties"]["DIS_AV_CMS"] == 12.5


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"bbox": (80, 50, 79, 51)}, "bbox"),
        ({"bbox": (0, 0, 1, 1)}, "Kazakhstan"),
        ({"limit": 5001}, "limit"),
        ({"zoom": 2}, "zoom"),
    ],
)
def test_map_features_rejects_unbounded_or_invalid_queries(kwargs, message):
    defaults = {
        "bbox": (79, 49, 84, 51),
        "zoom": 7,
        "categories": None,
        "basin_id": None,
        "region_id": None,
        "limit": 100,
    }
    with pytest.raises(ValueError, match=message):
        hydro_service.map_features(**{**defaults, **kwargs})


def test_river_at_point_uses_exact_metric_distance_and_deterministic_tie(monkeypatch):
    rows = [
        feature("reach-b", [[80.0, 49.99], [81.0, 49.99]], canonical_entity_ids=["river-b"]),
        feature("reach-a", [[80.0, 50.01], [81.0, 50.01]], canonical_entity_ids=["river-a"]),
    ]
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    selected = hydro_service.river_at_point(50.0, 80.5, max_distance_m=2000)

    assert selected["reference_feature_id"] == "reach-a"
    assert selected["canonical_entity_id"] == "river-a"
    assert selected["distance_m"] == pytest.approx(1112, rel=0.03)
    assert selected["tie_break"]["rule"] == "DISTANCE_THEN_STABLE_REFERENCE_ID"
    assert selected["tie_break"]["candidate_count"] == 2


def test_explicitly_selected_visible_reach_is_not_replaced_with_a_nearer_hidden_reach(monkeypatch):
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: [
        feature("visible-reach", [[80, 50.001], [81, 50.001]]),
        feature("hidden-reach", [[80, 50], [81, 50]]),
    ])
    selected = hydro_service.river_at_point(50, 80.5, max_distance_m=500,
        reference_feature_id="visible-reach")
    assert selected["reference_feature_id"] == "visible-reach"


def test_river_at_point_returns_explicit_unresolved_identity_blocker(monkeypatch):
    monkeypatch.setattr(
        hydro_service,
        "_reference_feature_rows",
        lambda: [feature("reach-100", [[80, 50], [81, 50]])],
    )

    selected = hydro_service.river_at_point(50.0, 80.5, max_distance_m=100)

    assert selected["reference_feature_id"] == "reach-100"
    assert selected["canonical_entity_id"] is None
    assert selected["blockers"] == ["CANONICAL_RIVER_IDENTITY_UNRESOLVED"]


def test_river_at_point_reports_the_actual_osm_name_source(monkeypatch):
    named = feature("reach-ile", [[80, 50], [81, 50]])
    named["feature_name"] = "Ile"
    named["name_status"] = "SOURCE_LINKED"
    named["name_evidence"] = "OPENSTREETMAP_GEOMETRY_MATCH"
    named["name_source_feature_id"] = "way/42"
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: [named])

    selected = hydro_service.river_at_point(50.0, 80.5, max_distance_m=100)

    assert selected["reference_identity"]["source_name"] == "OpenStreetMap + HydroRIVERS"
    assert selected["reference_identity"]["name_source_feature_id"] == "way/42"


def test_river_at_point_exposes_source_topology_for_an_unnamed_reach(monkeypatch):
    selected_reach = feature("reach-100", [[80, 50], [81, 50]])
    selected_reach["feature_name"] = None
    selected_reach["source_properties"] = {
        "HYRIV_ID": 100,
        "NEXT_DOWN": 200,
        "MAIN_RIV": 300,
        "DIST_DN_KM": 148.8,
        "DIST_UP_KM": 19.6,
        "ENDORHEIC": 1,
        "ORD_STRA": 1,
        "DIS_AV_CMS": 0.015,
    }
    downstream = feature("reach-200", [[81, 50], [82, 50]])
    downstream["feature_name"] = None
    downstream["source_properties"] = {
        "HYRIV_ID": 200,
        "NEXT_DOWN": 300,
        "MAIN_RIV": 300,
        "ORD_STRA": 4,
        "DIS_AV_CMS": 0.422,
    }
    upstream = feature("reach-50", [[79, 50], [80, 50]])
    upstream["source_properties"] = {"HYRIV_ID": 50, "NEXT_DOWN": 100, "MAIN_RIV": 300}
    monkeypatch.setattr(
        hydro_service,
        "_reference_feature_rows",
        lambda: (selected_reach, downstream, upstream),
    )

    result = hydro_service.river_at_point(50.0, 80.5, max_distance_m=100)

    assert result["reference_identity"] == {
        "display_name": "Unnamed watercourse",
        "name_status": "UNRESOLVED",
        "source_name": "HydroRIVERS",
        "source_feature_id": "100",
    }
    assert result["hydrology"]["river_system_source_feature_id"] == 300
    assert result["hydrology"]["distance_to_outlet_km"] == 148.8
    assert result["hydrology"]["upstream_path_length_km"] == 19.6
    assert result["hydrology"]["endorheic"] is True
    assert result["topology"]["downstream"]["source_feature_id"] == "200"
    assert result["topology"]["downstream"]["hydrology"]["strahler_order"] == 4
    assert result["topology"]["upstream"][0]["source_feature_id"] == "50"
    assert [node["source_feature_id"] for node in result["topology"]["downstream_path"]] == ["200"]
    assert result["topology"]["covered_downstream_reach_count"] == 1
    assert result["topology"]["coverage_end"] == "SOURCE_CLIP_BOUNDARY"
    assert result["topology"]["next_source_feature_id_outside_coverage"] == "300"


def test_river_at_point_rejects_outside_kazakhstan_coordinates():
    with pytest.raises(ValueError, match="outside Kazakhstan"):
        hydro_service.river_at_point(35.0, 10.0)


def test_indirect_gauge_observation_is_not_presented_as_river_wide(monkeypatch):
    def query(sql, _params):
        if "fact_observation" in sql:
            return [{
                "canonical_fact_id": "obs-1",
                "station_entity_id": "station-1",
                "station_name": "Gauge 1",
                "parameter_name": "water_level",
                "observation_date": "2026-10-20",
                "value_numeric": 321.0,
                "value_text": None,
                "unit": "cm",
                "relation": "MONITORS",
                "relation_evidence_type": "DIRECT",
                "association_mode": "LINKED_STATION",
            }]
        return []

    monkeypatch.setattr(hydro_service, "_query_all", query)

    result = hydro_service.hydro_entity_observations("river-1")

    assert result["observations"][0]["measurement_scope"] == "STATION_OBSERVATION"
    assert result["observations"][0]["applies_to_entire_river"] is False
    assert result["observations"][0]["station_relation"] == "MONITORS"
    assert result["observations"][0]["parameter"] == "water_level"
    assert result["observations"][0]["value"] == 321.0
    assert result["observations"][0]["observed_at"] == "2026-10-20"
    assert result["metadata"]["association"] == "INDIRECT_GAUGE_RELATION"


def test_overlapping_sources_remain_distinct_but_bridge_repeats_do_not(monkeypatch):
    base = dict(station_entity_id="station-1", station_name="Gauge", parameter_name="discharge",
                observation_date="2025-01-01", value_numeric=10, unit="m3/s", association_mode="LINKED_STATION")
    def query(sql, params):
        assert "source_provenance" in sql
        assert "canonical_metadata" in sql
        return [dict(base, canonical_fact_id="history", source_name="archive", source_provenance=[{"asset_id":"a"}], relation="MONITORS"),
                dict(base, canonical_fact_id="history", source_name="archive", source_provenance=[{"asset_id":"a"}], relation="NEAR_REACH"),
                dict(base, canonical_fact_id="legacy", source_name="legacy", source_provenance=[{"asset_id":"b"}], relation="MONITORS", value_numeric=12)]
    monkeypatch.setattr(hydro_service, "_query_all", query)
    result = hydro_service.hydro_entity_observations("river-1")
    rows = result["observations"]
    assert len(rows) == 2
    assert [r["value"] for r in rows] == [10, 12]
    assert rows[0]["source_provenance"] == [{"asset_id":"a"}]
    assert len(rows[0]["station_relations"]) == 2


def test_station_entity_observations_are_returned_without_a_river_bridge(monkeypatch):
    def query(sql, _params):
        assert "DIRECT_ENTITY" in sql
        assert "CAST(:parameter AS TEXT) IS NULL" in sql
        assert "CAST(:start AS DATE) IS NULL" in sql
        assert "CAST(:end AS DATE) IS NULL" in sql
        assert "target.entity_type <> 'hydrological_station'" in sql
        assert "dated.observation_date IS NOT NULL" in sql
        return [{
            "canonical_fact_id": "obs-direct",
            "station_entity_id": "station-1",
            "station_name": "Ертіс — Павлодар",
            "parameter_name": "water_level",
            "observation_date": "2026-10-20",
            "value_numeric": 451.0,
            "value_text": None,
            "unit": "cm",
            "relation": "DIRECT_ENTITY_OBSERVATION",
            "relation_evidence_type": "SOURCE_PUBLISHED",
            "association_mode": "DIRECT_ENTITY",
        }]

    monkeypatch.setattr(hydro_service, "_query_all", query)

    result = hydro_service.hydro_entity_observations("station-1")

    assert result["status"] == "OK"
    assert result["observations"][0]["station_relation"] == "DIRECT_ENTITY_OBSERVATION"
    assert result["metadata"]["association"] == "DIRECT_ENTITY_OBSERVATION"


def test_climate_statistics_preserve_period_without_daily_date(monkeypatch):
    def query(sql, _params):
        assert "parameter.domain" in sql
        assert "'statistical_period'" in sql
        return [{"canonical_fact_id": "normal-1", "domain": "meteorology_climatology",
                 "statistical_period": "station opening through 2020", "aggregation_period": "January",
                 "observation_date": None, "value_numeric": -5, "association_mode": "DIRECT_ENTITY"}]
    monkeypatch.setattr(hydro_service, "_query_all", query)
    item = hydro_service.hydro_entity_observations("meteo-1")["observations"][0]
    assert item["observed_at"] is None
    assert item["measurement_scope"] == "HISTORICAL_CLIMATE_STATISTICS"
    assert item["statistical_period"] == "station opening through 2020"


def test_profile_returns_degraded_metadata_when_dwh_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        hydro_service,
        "_query_all",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("DWH offline")),
    )

    result = hydro_service.hydro_entity_profile("river-1")

    assert result["status"] == "DEGRADED"
    assert result["blockers"] == ["DWH_UNAVAILABLE"]
    assert "offline" not in str(result).lower()


def test_observations_return_degraded_metadata_when_dwh_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        hydro_service,
        "_query_all",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("private DSN")),
    )

    result = hydro_service.hydro_entity_observations("river-1")

    assert result["status"] == "DEGRADED"
    assert result["observations"] == []
    assert result["blockers"] == ["DWH_UNAVAILABLE"]
    assert "dsn" not in str(result).lower()


def test_routes_and_frontend_contract_expose_new_hydro_services():
    routes = (ROOT / "backend" / "analytics" / "routes.py").read_text(encoding="utf-8")
    frontend = (ROOT / "frontend" / "src" / "api" / "map.ts").read_text(encoding="utf-8")

    for path in (
        "/map/catalog",
        "/map/features/v2",
        "/map/hydro-search",
        "/map/river-at-point",
        "/hydro/entities/{entity_id}/profile",
        "/hydro/entities/{entity_id}/network",
        "/hydro/entities/{entity_id}/observations",
    ):
        assert path in routes
    for contract in (
        "HydroMapCatalog",
        "HydroMapFeatureCollection",
        "RiverAtPointResponse",
        "hydroEntityProfile",
        "hydroEntityNetwork",
        "hydroEntityObservations",
    ):
        assert contract in frontend

@pytest.mark.parametrize('name',[None,'','   ','Название в источниках не установлено','Unnamed watercourse','Unknown','HydroRIVERS:123','123'])
def test_unnamed_water_features_are_not_map_renderables(monkeypatch,name):
    unnamed=feature('123',[[70,50],[71,50]])
    unnamed['feature_name']=name
    named=feature('456',[[70,50],[71,50]])
    named.update(feature_name='Есіл',name_status='SOURCE_LINKED',name_source_url='https://example.org/source')
    monkeypatch.setattr(hydro_service,'_reference_feature_rows',lambda:[unnamed,named])
    monkeypatch.setattr(hydro_service,'_spatial_candidates',lambda viewport:[unnamed,named])
    result=hydro_service.map_features(bbox=(69,49,72,51),zoom=10,categories=None,basin_id=None,region_id=None,limit=100)
    assert [f['properties']['feature_name'] for f in result['features']]==['Есіл']
    assert hydro_service.map_catalog()['total_features']==1
    assert unnamed['feature_name']==name
