import pytest

from scripts.extract_national_osm_relations import extract, select_relations


def feature(osm_ref, name):
    return {
        "type": "Feature",
        "id": osm_ref,
        "geometry": {"type": "MultiLineString", "coordinates": [[[1, 2], [3, 4]]]},
        "properties": {"osm_ref": osm_ref, "name": name, "waterway": "river"},
    }


def test_select_relations_uses_exact_osm_ids_and_preserves_reference_geometry():
    source = {"type": "FeatureCollection", "features": [
        feature("relation/3953832", "Esentay"),
        feature("relation/39538320", "Different river"),
        feature("way/3953832", "Different object"),
    ]}

    selected = select_relations(source, ["relation/3953832"])

    assert [item["id"] for item in selected] == ["relation/3953832"]
    assert selected[0]["geometry"]["type"] == "MultiLineString"
    assert selected[0]["properties"]["name"] == "Esentay"


def test_select_relations_fails_closed_on_missing_or_duplicate_source_id():
    source = {"type": "FeatureCollection", "features": [feature("relation/1", "A"), feature("relation/1", "A")]}

    with pytest.raises(ValueError, match="OSM_RELATION_NOT_UNIQUE"):
        select_relations(source, ["relation/1"])
    with pytest.raises(ValueError, match="OSM_RELATION_NOT_UNIQUE"):
        select_relations({"type": "FeatureCollection", "features": []}, ["relation/1"])


def test_extract_writes_source_hashed_reference_only_artifacts_without_overwrite(tmp_path):
    import hashlib
    import json

    refs = ["relation/3953832", "relation/214415", "relation/1206456"]
    source = tmp_path / "named.geojson"
    source.write_text(json.dumps({"type": "FeatureCollection", "features": [
        feature(ref, f"name-{index}") for index, ref in enumerate(refs)
    ]}), encoding="utf-8")
    output = tmp_path / "extract"

    manifest = extract(source, output)

    assert manifest["source_snapshot_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert manifest["extracted_relation_count"] == 3
    assert manifest["processing_jobs_started"] == 0
    assert any("not water-surface polygons" in item for item in manifest["limitations"])
    for artifact in manifest["artifacts"]:
        document = json.loads((output / artifact["path"]).read_text(encoding="utf-8"))
        assert len(document["features"]) == 1
        assert document["metadata"]["complete_reference_geometry"] is False
        assert document["metadata"]["review_status"].startswith("REFERENCE_ONLY")
    with pytest.raises(FileExistsError):
        extract(source, output)
