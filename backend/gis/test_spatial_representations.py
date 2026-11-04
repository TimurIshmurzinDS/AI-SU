import hashlib
import json

import pytest

from backend.gis.spatial_representations import (
    _source_manifest,
    preferred_analysis_zone, preferred_physical_geometry,
    register_representation, register_river_analysis_zone,
    register_waterbody_analysis_zone,
)


IRI = "https://aiforenergy.kz/id/entity/river_123"


@pytest.mark.parametrize("historic_path", [
    r"C:\old-checkout\AI-For-Energy-parser\storage\bronze\objects\original.json",
    "/home/old-checkout/AI-For-Energy-parser/storage/bronze/objects/original.json",
])
def test_relocated_geometry_source_uses_checksum_addressed_object(tmp_path, historic_path):
    payload = b"source-backed geometry"
    checksum = hashlib.sha256(payload).hexdigest()
    manifests = tmp_path / "bronze" / "manifests"
    manifests.mkdir(parents=True)
    object_path = manifests.parent / "objects" / checksum[:2] / checksum / "original.json"
    object_path.parent.mkdir(parents=True)
    object_path.write_bytes(payload)
    (manifests / "asset.json").write_text(json.dumps({
        "asset_id": "asset-relocated", "stored_path": historic_path, "sha256": checksum,
    }))

    assert _source_manifest("asset-relocated", manifests)["stored_path"] == str(object_path.resolve())

    object_path.write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="SOURCE_ASSET_CHECKSUM_MISMATCH"):
        _source_manifest("asset-relocated", manifests)


def test_reviewed_source_line_is_preferred_and_detects_source_change(tmp_path):
    source = tmp_path / "source.geojson"
    source.write_text('{"type":"FeatureCollection","features":[]}', encoding="utf-8")
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    (manifests / "source.json").write_text(json.dumps({
        "asset_id": "asset-river-1", "stored_path": str(source),
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "retrieved_at": "2026-01-01T00:00:00Z",
    }), encoding="utf-8")
    store = tmp_path / "spatial"
    line = {"type": "LineString", "coordinates": [[76.0, 43.0], [76.1, 43.1]]}
    data = register_representation(
        canonical_entity_iri=IRI, entity_type="river", geometry_role="PHYSICAL_GEOMETRY",
        geometry=line, source_asset_id="asset-river-1", source_dataset="test rivers",
        source_feature_id="river-123", mapping_method="EXPLICIT_SOURCE_ID",
        identity_basis="Stable identifier from source registry", reviewer="reviewer",
        store=store, manifests=manifests,
    )
    assert data["geometry_type"] == "LineString"
    assert preferred_physical_geometry(IRI, store=store, manifests=manifests)["spatial_id"] == data["spatial_id"]
    source.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="SOURCE_ASSET_CHECKSUM_MISMATCH"):
        preferred_physical_geometry(IRI, store=store, manifests=manifests)


def test_scene_footprint_cannot_become_physical_geometry(tmp_path):
    with pytest.raises(ValueError, match="PHYSICAL_SOURCE_GEOMETRY_REQUIRED"):
        register_representation(
            canonical_entity_iri=IRI, entity_type="river", geometry_role="SENSOR_COVERAGE",
            geometry={"type": "Polygon", "coordinates": [[[76, 43], [77, 43], [77, 44], [76, 43]]]},
            source_asset_id="asset", source_dataset="STAC", source_feature_id="scene",
            mapping_method="EXPLICIT_SOURCE_ID", identity_basis="A sufficiently long basis",
            reviewer="reviewer", store=tmp_path,
        )


def test_river_analysis_zone_is_derived_and_kept_separate(tmp_path):
    source = tmp_path / "source.geojson"
    source.write_text('{"type":"FeatureCollection","features":[]}', encoding="utf-8")
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    checksum = hashlib.sha256(source.read_bytes()).hexdigest()
    (manifests / "source.json").write_text(json.dumps({
        "asset_id": "asset-river-zone", "stored_path": str(source),
        "sha256": checksum, "retrieved_at": "2026-01-01T00:00:00Z",
    }), encoding="utf-8")
    store = tmp_path / "spatial"
    physical = register_representation(
        canonical_entity_iri=IRI, entity_type="river", geometry_role="PHYSICAL_GEOMETRY",
        geometry={"type": "LineString", "coordinates": [[76.0, 43.0], [76.1, 43.1]]},
        source_asset_id="asset-river-zone", source_dataset="named rivers",
        source_feature_id="way/123", mapping_method="REVIEWED_IDENTITY_MATCH",
        identity_basis="Exact multilingual name and reviewed regional identity",
        reviewer="reviewer", store=store, manifests=manifests,
    )
    zone = register_river_analysis_zone(
        physical_representation=physical, buffer_m=500, reviewer="reviewer",
        store=store, manifests=manifests,
    )
    assert zone["geometry_role"] == "EO_ANALYSIS_ZONE"
    assert zone["geometry_type"] == "Polygon"
    assert zone["derived_from_spatial_id"] == physical["spatial_id"]
    assert zone["segment_radius_m"] == 9000
    assert preferred_physical_geometry(IRI, store=store, manifests=manifests)["geometry_type"] == "LineString"
    assert preferred_analysis_zone(IRI, store=store, manifests=manifests)["spatial_id"] == zone["spatial_id"]


def test_new_source_version_can_supersede_previous_geometry(tmp_path):
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    for asset_id, content in (("asset-old", "old"), ("asset-new", "new")):
        source = tmp_path / f"{asset_id}.geojson"
        source.write_text(content, encoding="utf-8")
        (manifests / f"{asset_id}.json").write_text(json.dumps({
            "asset_id": asset_id, "stored_path": str(source),
            "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "retrieved_at": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
    store = tmp_path / "spatial"
    common = dict(
        canonical_entity_iri=IRI, entity_type="river",
        geometry_role="PHYSICAL_GEOMETRY", source_dataset="OSM test",
        source_feature_id="way/1", mapping_method="REVIEWED_IDENTITY_MATCH",
        identity_basis="Reviewed exact source identity for the fixture river",
        reviewer="test", store=store, manifests=manifests,
    )
    old = register_representation(
        **common, source_asset_id="asset-old",
        geometry={"type": "LineString", "coordinates": [[77, 43], [78, 44]]},
    )
    new = register_representation(
        **common, source_asset_id="asset-new", supersede_existing=True,
        geometry={"type": "LineString", "coordinates": [[77, 43], [78.1, 44.1]]},
    )

    old_document = json.loads(
        (store / f"{old['spatial_id']}.json").read_text(encoding="utf-8")
    )
    assert old_document["validation_status"] == "SUPERSEDED"
    assert old_document["superseded_by_spatial_id"] == new["spatial_id"]
    assert preferred_physical_geometry(
        IRI, store=store, manifests=manifests
    )["spatial_id"] == new["spatial_id"]


def test_large_waterbody_analysis_zone_is_explicitly_derived(tmp_path):
    source = tmp_path / "source.geojson"
    source.write_text("waterbody", encoding="utf-8")
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    (manifests / "source.json").write_text(json.dumps({
        "asset_id": "asset-lake", "stored_path": str(source),
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "retrieved_at": "2026-01-01T00:00:00Z",
    }), encoding="utf-8")
    store = tmp_path / "spatial"
    physical = register_representation(
        canonical_entity_iri=IRI, entity_type="lake", geometry_role="PHYSICAL_GEOMETRY",
        geometry={"type": "Polygon", "coordinates": [[[76, 43], [78, 43], [78, 45], [76, 45], [76, 43]]]},
        source_asset_id="asset-lake", source_dataset="named lakes", source_feature_id="way/2",
        mapping_method="REVIEWED_IDENTITY_MATCH",
        identity_basis="Exact multilingual name and reviewed lake identity",
        reviewer="reviewer", store=store, manifests=manifests,
    )
    zone = register_waterbody_analysis_zone(
        physical_representation=physical, reviewer="reviewer",
        store=store, manifests=manifests,
    )

    assert zone["geometry_role"] == "EO_ANALYSIS_ZONE"
    assert zone["derived_from_spatial_id"] == physical["spatial_id"]
    assert "not the total waterbody extent" in zone["interpretation"]
