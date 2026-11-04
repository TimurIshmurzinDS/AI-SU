import hashlib
import json

import pytest
from shapely.geometry import box, mapping, shape

from backend.eo import aoi_registry as registry


def source(kind="PHYSICAL_POLYGON"):
    return {
        "source_name": "fixture",
        "source_url": "https://example.test/source",
        "source_sha256": "a" * 64,
        "retrieved_at": "2026-10-21T00:00:00Z",
        "evidence_geometry_kind": kind,
    }


def component(**overrides):
    values = {
        "component_id": "balkhash-physical-v1",
        "object_scope": "BALKHASH_LAKE",
        "geometry_role": "PHYSICAL_REFERENCE_GEOMETRY",
        "geometry": mapping(box(73.5, 45.0, 79.0, 46.8)),
        "source": source(),
        "method": "Source polygon normalized to EPSG:4326 without changing its boundary.",
        "limitations": ["Reference shoreline is not a measured shoreline for every date."],
        "complete_reference_geometry": True,
    }
    values.update(overrides)
    return values


def test_component_is_canonical_hashed_and_measured_in_equal_area_crs():
    first = registry.build_component(**component())
    second = registry.build_component(**component())

    assert first == second
    assert first["geometry_sha256"] == hashlib.sha256(
        json.dumps(first["geometry"], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert 80_000 < first["area_km2"] < 90_000
    assert first["crs"] == "EPSG:4326"
    assert first["area_crs"] == "EPSG:6933"


@pytest.mark.parametrize("kind", ["POINT_ONLY", "CENTROID_ONLY", "CONTROL_POINTS_ONLY", "PILOT_CORRIDOR"])
def test_incomplete_evidence_cannot_be_labelled_complete_reference_geometry(kind):
    with pytest.raises(ValueError, match="INCOMPLETE_EVIDENCE_CANNOT_BE_COMPLETE_REFERENCE"):
        registry.build_component(**component(source=source(kind)))


def test_search_envelopes_cannot_masquerade_as_physical_boundaries():
    with pytest.raises(ValueError, match="SEARCH_ENVELOPE_CANNOT_BE_COMPLETE_REFERENCE"):
        registry.build_component(**component(
            geometry_role="SEARCH_ENVELOPE",
            complete_reference_geometry=True,
        ))


def test_metric_buffer_is_measured_in_metres_and_keeps_original_separate():
    original = mapping(box(76.8, 44.0, 76.81, 44.01))
    buffered = registry.metric_buffer(original, 1_000)

    assert shape(buffered).contains(shape(original))
    assert shape(buffered).area > shape(original).area
    assert original == mapping(box(76.8, 44.0, 76.81, 44.01))


def test_country_clip_rejects_empty_result_and_records_clipping_separately():
    target = mapping(box(75, 44, 77, 46))
    country = mapping(box(76, 43, 80, 47))
    clipped = registry.clip_geometry(target, country)
    assert shape(clipped).equals(box(76, 44, 77, 46))

    with pytest.raises(ValueError, match="AOI_COUNTRY_CLIP_EMPTY"):
        registry.clip_geometry(target, mapping(box(50, 50, 51, 51)))


def test_registry_requires_distinct_lake_river_and_delta_targets():
    lake = registry.build_component(**component())
    river = registry.build_component(**component(
        component_id="ili-river-corridor-v1",
        object_scope="ILI_KAZAKHSTAN_RIVER",
        geometry_role="SEARCH_ENVELOPE",
        geometry=mapping(box(74, 43.7, 80.5, 45.8)),
        source=source("LINE_DERIVED_CORRIDOR"),
        complete_reference_geometry=False,
    ))
    delta = registry.build_component(**component(
        component_id="ili-delta-analytical-v1",
        object_scope="ILI_DELTA",
        geometry_role="ANALYTICAL_BOUNDARY",
        geometry=mapping(box(74, 45, 76, 46.7)),
        source=source("CONTROL_POINTS_DERIVED_POLYGON"),
        complete_reference_geometry=False,
    ))

    result = registry.build_registry([lake, river, delta], registry_version="2026-10-21.1")
    assert result["object_scopes"] == ["BALKHASH_LAKE", "ILI_DELTA", "ILI_KAZAKHSTAN_RIVER"]
    assert result["analysis_contract"] == "DISTINCT_TARGETS_NO_AREA_CONFLATION"
    assert [item["component_id"] for item in result["components"]] == [
        "balkhash-physical-v1", "ili-delta-analytical-v1", "ili-river-corridor-v1"
    ]


def test_registry_rejects_missing_scope_duplicate_ids_and_union_as_target():
    lake = registry.build_component(**component())
    with pytest.raises(ValueError, match="AOI_REQUIRED_SCOPES_MISSING"):
        registry.build_registry([lake], registry_version="v1")

    river = dict(lake, object_scope="ILI_KAZAKHSTAN_RIVER")
    delta = dict(lake, component_id="delta", object_scope="ILI_DELTA")
    with pytest.raises(ValueError, match="AOI_COMPONENT_ID_DUPLICATE"):
        registry.build_registry([lake, river, delta], registry_version="v1")

    invalid = component(object_scope="BALKHASH_AND_ILI_UNION")
    with pytest.raises(ValueError, match="AOI_OBJECT_SCOPE_INVALID"):
        registry.build_component(**invalid)


def test_versioned_registry_files_are_checksum_verified_and_select_exact_component(tmp_path):
    lake = registry.build_component(**component())
    river = registry.build_component(**component(
        component_id="river", object_scope="ILI_KAZAKHSTAN_RIVER",
        geometry_role="SEARCH_ENVELOPE", geometry=mapping(box(74, 43, 75, 44)),
        source=source("LINE_DERIVED_CORRIDOR"), complete_reference_geometry=False,
    ))
    delta = registry.build_component(**component(
        component_id="delta", object_scope="ILI_DELTA",
        geometry_role="ANALYTICAL_BOUNDARY", geometry=mapping(box(74, 45, 75, 46)),
        source=source("CONTROL_POINTS_DERIVED_POLYGON"), complete_reference_geometry=False,
    ))
    document = registry.build_registry([lake, river, delta], registry_version="v1")
    feature_collection = {
        "type": "FeatureCollection", "registry_version": "v1",
        "components_sha256": document["components_sha256"],
        "features": [
            {"type": "Feature", "properties": {k: v for k, v in item.items() if k != "geometry"},
             "geometry": item["geometry"]}
            for item in document["components"]
        ],
    }
    manifest = {
        **{k: v for k, v in document.items() if k != "components"},
        "components": [
            {**{k: v for k, v in item.items() if k != "geometry"},
             "geometry_ref": f"aoi-registry-v1.geojson#{item['component_id']}"}
            for item in document["components"]
        ],
    }
    (tmp_path / "aoi-registry-v1.json").write_text(json.dumps(manifest), encoding="utf-8")
    geojson = tmp_path / "aoi-registry-v1.geojson"
    geojson.write_text(json.dumps(feature_collection), encoding="utf-8")

    loaded = registry.load_registry(tmp_path)
    selected = registry.select_component(loaded, component_id="river")
    assert selected["object_scope"] == "ILI_KAZAKHSTAN_RIVER"
    assert registry.job_provenance(selected)["scope"] == "ILI_KAZAKHSTAN_RIVER"
    assert registry.job_provenance(selected)["geometry_role"] == "SEARCH_ENVELOPE"

    tampered = json.loads(json.dumps(feature_collection))
    tampered["features"][0]["geometry"]["coordinates"][0][1][0] += 0.1
    geojson.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="AOI_REGISTRY_GEOMETRY_CHECKSUM_MISMATCH"):
        registry.load_registry(tmp_path)


def test_selection_never_silently_picks_between_multiple_components():
    document = {"components": [
        {"component_id": "one", "object_scope": "BALKHASH_LAKE", "geometry_role": "SEARCH_ENVELOPE"},
        {"component_id": "two", "object_scope": "BALKHASH_LAKE", "geometry_role": "SEARCH_ENVELOPE"},
    ]}
    with pytest.raises(ValueError, match="AOI_COMPONENT_SELECTION_AMBIGUOUS"):
        registry.select_component(document, object_scope="BALKHASH_LAKE", geometry_role="SEARCH_ENVELOPE")
