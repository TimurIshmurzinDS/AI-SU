import json

from scripts import harvest_osm_named_hydrography as harvester
from scripts.harvest_osm_named_hydrography import element_feature


def test_named_osm_way_becomes_source_backed_linestring():
    feature = element_feature({
        "type": "way",
        "id": 42,
        "tags": {"waterway": "river", "name": "Иле", "name:kk": "Іле"},
        "geometry": [{"lat": 43.1, "lon": 76.9}, {"lat": 43.2, "lon": 77.0}],
    })

    assert feature["id"] == "way/42"
    assert feature["geometry"]["type"] == "LineString"
    assert feature["properties"]["name"] == "Иле"
    assert feature["properties"]["name_kk"] == "Іле"


def test_named_osm_waterway_relation_preserves_member_geometries():
    feature = element_feature({
        "type": "relation",
        "id": 88,
        "tags": {"type": "waterway", "waterway": "river", "name:ru": "Иртыш"},
        "members": [
            {"type": "way", "geometry": [{"lat": 50, "lon": 80}, {"lat": 51, "lon": 81}]},
            {"type": "node", "lat": 50, "lon": 80},
            {"type": "way", "geometry": [{"lat": 51, "lon": 81}, {"lat": 52, "lon": 82}]},
        ],
    })

    assert feature["geometry"]["type"] == "MultiLineString"
    assert len(feature["geometry"]["coordinates"]) == 2
    assert feature["properties"]["name"] == "Иртыш"


def test_unnamed_or_non_linear_elements_are_not_published():
    assert element_feature({"type": "way", "id": 1, "tags": {"waterway": "river"}}) is None
    assert element_feature({
        "type": "node", "id": 2, "tags": {"waterway": "river", "name": "X"},
    }) is None


def test_balkhash_alakol_profile_is_explicitly_scoped(monkeypatch, tmp_path):
    body = json.dumps({"elements": [{
        "type": "way", "id": 42,
        "tags": {"waterway": "river", "name": "Ili"},
        "geometry": [{"lat": 43.5, "lon": 76.8}, {"lat": 43.8, "lon": 77.2}],
    }]}).encode()
    monkeypatch.setattr(harvester, "_fetch", lambda _query: (body, "fixture-overpass"))

    result = harvester.harvest(
        apply=True,
        bboxes=harvester.BALKHASH_ALAKOL_BBOXES[:1],
        scope_id="BALKHASH_ALAKOL",
        raw_root=tmp_path / "raw",
        publication_path=tmp_path / "named.geojson",
    )
    publication = json.loads((tmp_path / "named.geojson").read_text(encoding="utf-8"))

    assert result["scope_id"] == "BALKHASH_ALAKOL"
    assert result["tiles"] == 1
    assert publication["metadata"]["scope_id"] == "BALKHASH_ALAKOL"
    assert publication["metadata"]["coverage_status"] == "REGIONAL_PRIORITY_SCOPE"
