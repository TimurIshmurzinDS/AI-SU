import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import geopandas as gpd
import pyogrio
import pytest
from shapely.geometry import LineString, box

from src.hydrography import hydrosheds_ingest
from src.hydrography.kazakhstan import (
    assign_basin_membership,
    build_reach_adjacency,
    parse_official_basin_boundaries,
)
from src.hydrography import hydrolakes
from src.sources.connectors.official_basin_boundaries import (
    parse as parse_official_boundary_connector,
)


FIXTURE = Path(__file__).parent / "fixtures" / "kazakhstan_hydrography.geojson"
EXPECTED_BASINS = {
    "ARAL_SYRDARYA",
    "BALKHASH_ALAKOL",
    "IRTYSH",
    "ISHIM",
    "NURA_SARYSU",
    "TOBOL_TORGAI",
    "ZHAYIK_CASPIAN",
    "SHU_TALAS",
}


def boundary_asset(path=FIXTURE):
    return SimpleNamespace(
        asset_id="asset-order-1-od",
        stored_path=str(path),
        sha256="a" * 64,
        source_url="https://www.gov.kz/org/maidd/documents/details/744463",
        source_name="MWRI basin inspection boundaries — Order No. 1-OD",
    )


def test_official_publication_requires_eight_reviewed_basin_geometries():
    publication = parse_official_basin_boundaries(boundary_asset())
    connector_publication = parse_official_boundary_connector(boundary_asset())

    assert {feature["properties"]["basin_id"] for feature in publication.features} == EXPECTED_BASINS
    assert publication.source_asset_id == "asset-order-1-od"
    assert publication.source_version == "Order No. 1-OD/2024-07-23"
    assert publication.derivation_method == "OFFICIAL_TEXT_DERIVED_GEOMETRY"
    assert publication.review_status == "VALIDATED"
    assert publication.reviewers == ("fixture-reviewer-a", "fixture-reviewer-b")
    assert connector_publication.features == publication.features


def test_official_publication_rejects_single_reviewer(tmp_path):
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload["metadata"]["reviewers"] = ["only-reviewer"]
    path = tmp_path / "unreviewed.geojson"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="two independent reviewers"):
        parse_official_basin_boundaries(boundary_asset(path))


def test_multi_basin_intersection_is_ranked_without_forcing_one_identity():
    basins = [
        {"type": "Feature", "properties": {"basin_id": "IRTYSH"}, "geometry": box(0, 0, 5, 5).__geo_interface__},
        {"type": "Feature", "properties": {"basin_id": "ISHIM"}, "geometry": box(5, 0, 10, 5).__geo_interface__},
    ]

    memberships = assign_basin_membership(LineString([(1, 2), (9, 2)]), basins)

    assert [item["basin_id"] for item in memberships] == ["IRTYSH", "ISHIM"]
    assert memberships[0]["overlap_ratio"] == pytest.approx(0.5)
    assert memberships[1]["overlap_ratio"] == pytest.approx(0.5)
    assert all(item["ambiguous"] is True for item in memberships)


def test_reach_adjacency_uses_stable_source_ids_not_proximity():
    features = [
        {"type": "Feature", "properties": {"HYRIV_ID": 100, "NEXT_DOWN": 200}, "geometry": {"type": "LineString", "coordinates": [[0, 0], [1, 0]]}},
        {"type": "Feature", "properties": {"HYRIV_ID": 200, "NEXT_DOWN": 0}, "geometry": {"type": "LineString", "coordinates": [[9, 9], [10, 9]]}},
        {"type": "Feature", "properties": {"HYRIV_ID": 300, "NEXT_DOWN": 999}, "geometry": {"type": "LineString", "coordinates": [[1, 0], [2, 0]]}},
    ]

    assert build_reach_adjacency(features) == [{
        "upstream_source_feature_id": "100",
        "downstream_source_feature_id": "200",
        "relation": "FLOWS_INTO",
        "evidence_type": "DIRECT",
        "evidence_method": "SOURCE_NEXT_DOWN_ID",
    }]


def _write_hydrorivers_archive(tmp_path):
    source_dir = tmp_path / "source" / "HydroRIVERS_v10_as_shp"
    source_dir.mkdir(parents=True)
    frame = gpd.GeoDataFrame(
        {"HYRIV_ID": [1, 2], "NEXT_DOWN": [0, 0]},
        geometry=[LineString([(-1, 1), (1, 1)]), LineString([(-5, -5), (-4, -4)])],
        crs="EPSG:4326",
    )
    shape_path = source_dir / "HydroRIVERS_v10_as.shp"
    pyogrio.write_dataframe(frame, shape_path, driver="ESRI Shapefile")
    archive = tmp_path / "hydrorivers.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
        for path in source_dir.iterdir():
            bundle.write(path, f"HydroRIVERS_v10_as_shp/{path.name}")
    return archive


def test_country_subset_clips_border_reach_and_preserves_source_id(tmp_path, monkeypatch):
    archive = _write_hydrorivers_archive(tmp_path)
    asset = SimpleNamespace(
        asset_id="asset-hydrorivers",
        source_name="HydroRIVERS",
        stored_path=str(archive),
        sha256="b" * 64,
        source_url="https://www.hydrosheds.org/products/hydrorivers",
        detected_format=SimpleNamespace(value="zip"),
        metadata={"discovery_metadata": {"dataset_version": "v1.0"}},
    )
    monkeypatch.setattr(
        hydrosheds_ingest,
        "AssetCatalog",
        lambda: SimpleNamespace(find_asset=lambda _asset_id: asset),
    )
    boundary_path = tmp_path / "country.geojson"
    boundary_path.write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "properties": {}, "geometry": box(0, 0, 2, 2).__geo_interface__}],
    }), encoding="utf-8")

    manifest = hydrosheds_ingest.extract_country_subset(
        asset.asset_id,
        boundary_path=boundary_path,
        output_root=tmp_path / "out",
    )
    published = json.loads(Path(manifest["artifact_path"]).read_text(encoding="utf-8"))

    assert manifest["feature_count"] == 1
    assert manifest["scope_status"] == "KAZAKHSTAN_BOUNDARY_INTERSECTION"
    assert published["features"][0]["properties"]["HYRIV_ID"] == 1
    assert published["features"][0]["geometry"]["coordinates"] == [[0.0, 1.0], [1.0, 1.0]]


def test_country_subset_uses_country_feature_in_display_mask(tmp_path, monkeypatch):
    archive = _write_hydrorivers_archive(tmp_path)
    asset = SimpleNamespace(
        asset_id="asset-hydrorivers-mask",
        source_name="HydroRIVERS",
        stored_path=str(archive),
        sha256="d" * 64,
        source_url="https://www.hydrosheds.org/products/hydrorivers",
        detected_format=SimpleNamespace(value="zip"),
        metadata={"discovery_metadata": {"dataset_version": "v1.0"}},
    )
    monkeypatch.setattr(
        hydrosheds_ingest,
        "AssetCatalog",
        lambda: SimpleNamespace(find_asset=lambda _asset_id: asset),
    )
    boundary_path = tmp_path / "country-mask.geojson"
    boundary_path.write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"role": "OUTSIDE_KAZAKHSTAN_MASK"},
                "geometry": box(-180, -85, 180, 85).difference(box(0, 0, 2, 2)).__geo_interface__,
            },
            {
                "type": "Feature",
                "properties": {"role": "KAZAKHSTAN_BOUNDARY", "iso_a3": "KAZ"},
                "geometry": box(0, 0, 2, 2).__geo_interface__,
            },
        ],
    }), encoding="utf-8")

    manifest = hydrosheds_ingest.extract_country_subset(
        asset.asset_id,
        boundary_path=boundary_path,
        output_root=tmp_path / "mask-out",
    )
    published = json.loads(Path(manifest["artifact_path"]).read_text(encoding="utf-8"))

    assert manifest["feature_count"] == 1
    assert manifest["boundary_selection"] == "KAZAKHSTAN_BOUNDARY"
    assert published["features"][0]["geometry"]["coordinates"] == [[0.0, 1.0], [1.0, 1.0]]


def test_hydrolakes_reports_existing_national_subset(tmp_path, monkeypatch):
    asset = SimpleNamespace(
        asset_id="asset-lakes",
        source_url=hydrolakes.SOURCE_URL,
        sha256="c" * 64,
        size_bytes=123,
    )
    monkeypatch.setattr(hydrolakes, "_existing_asset", lambda: asset)
    output_root = tmp_path / "hydro"
    output_root.mkdir()
    manifest = {
        "source_asset_id": asset.asset_id,
        "scope_status": "KAZAKHSTAN_BOUNDARY_INTERSECTION",
        "feature_count": 3,
    }
    (output_root / f"{asset.asset_id}_kazakhstan_subset.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )

    result = hydrolakes.harvest(
        apply=False,
        output_root=output_root,
        country_boundary=tmp_path / "not-required-for-existing-publication.geojson",
    )

    assert result["status"] == "READY_KAZAKHSTAN"
    assert result["country_subset"] == manifest
