from __future__ import annotations

from backend.analytics import evidence_map


IRI = "https://aiforenergy.kz/id/entity/{}"


def feature(entity_id, category, lon, lat, geometry=None):
    result = {
        "id": f"map:{entity_id}", "iri": IRI.format(entity_id),
        "canonical_entity_id": entity_id, "category": category,
        "lon": lon, "lat": lat,
    }
    if geometry:
        result.update({
            "geometry": geometry, "geometry_type": geometry["type"],
            "geometry_role": "PHYSICAL_GEOMETRY",
        })
    return result


def relation(relation_type, source="source", target="target", **extra):
    return {
        "relation_type": relation_type, "source_id": source, "target_id": target,
        "source_iri": IRI.format(source), "target_iri": IRI.format(target),
        "source_label": source, "target_label": target,
        "predicate": "locatedOn", "evidence_type": "DIRECT",
        "provenance": "fixture-source", **extra,
    }


def project(monkeypatch, features, kg=(), analytical=()):
    monkeypatch.setattr(evidence_map, "_kg_evidence", lambda *_: list(kg))
    monkeypatch.setattr(evidence_map, "_enrich_direct_provenance", lambda *_: None)
    monkeypatch.setattr(evidence_map, "_hpp_station_evidence", lambda *_: list(analytical))
    return evidence_map.project_evidence_relations(
        features, sparql=lambda _: [], semantic_graph="fixture",
        engine_factory=lambda: None,
    )


def test_hpp_and_station_river_connectors_anchor_on_confirmed_physical_line(monkeypatch):
    river = feature("river", "river", 5, 0, {
        "type": "LineString", "coordinates": [[0, 0], [10, 0]],
    })
    result = project(monkeypatch, [
        feature("hpp", "hpp", 4, 4), feature("station", "station", 7, 3), river,
    ], kg=[
        relation("HPP_RIVER", "hpp", "river"),
        relation("STATION_RIVER", "station", "river"),
    ])

    assert result["coverage"]["HPP_RIVER"]["RENDERED"] == 1
    assert result["coverage"]["STATION_RIVER"]["RENDERED"] == 1
    assert result["links"][0]["geometry"]["coordinates"][-1] == (4.0, 0.0)
    assert result["links"][1]["geometry"]["coordinates"][-1] == (7.0, 0.0)
    assert all(link["rendering_mode"] == "NEAREST_POINT_ON_VALIDATED_RIVER_GEOMETRY"
               for link in result["links"])


def test_hpp_reservoir_connector_anchors_on_validated_polygon_boundary(monkeypatch):
    polygon = {"type": "Polygon", "coordinates": [[
        [0, 0], [10, 0], [10, 10], [0, 10], [0, 0],
    ]]}
    result = project(monkeypatch, [
        feature("hpp", "hpp", 5, 15), feature("reservoir", "reservoir", 5, 5, polygon),
    ], kg=[relation("HPP_RESERVOIR", "hpp", "reservoir")])

    link = result["links"][0]
    assert link["geometry"]["coordinates"][-1] == (5.0, 10.0)
    assert link["rendering_mode"] == "NEAREST_POINT_ON_VALIDATED_RESERVOIR_BOUNDARY"


def test_hpp_station_uses_river_path_only_with_same_confirmed_river_geometry(monkeypatch):
    evidence = relation(
        "HPP_STATION", "hpp", "station", shared_river_id="river",
        shared_river="Fixture river", station_role="RELATED_SAME_RIVER",
        evidence_type="COMPUTED", available_parameters=["discharge"],
    )
    endpoints = [feature("hpp", "hpp", 2, 2), feature("station", "station", 8, -2)]
    aligned = project(monkeypatch, endpoints + [feature("river", "river", 5, 0, {
        "type": "LineString", "coordinates": [[0, 0], [10, 0]],
    })], analytical=[evidence])["links"][0]
    fallback = project(monkeypatch, endpoints, analytical=[evidence])["links"][0]

    assert aligned["rendering_mode"] == "ALIGNED_ALONG_VALIDATED_RIVER_GEOMETRY"
    assert [2.0, 0.0] in [list(item) for item in aligned["geometry"]["coordinates"]]
    assert [8.0, 0.0] in [list(item) for item in aligned["geometry"]["coordinates"]]
    assert fallback["rendering_mode"] == "DIRECT_SEMANTIC_CONNECTOR"
    assert fallback["not_physical_infrastructure"] is True


def test_missing_endpoint_is_inventory_blocker_not_fictitious_geometry(monkeypatch):
    result = project(
        monkeypatch, [feature("hpp", "hpp", 2, 2)],
        analytical=[relation("HPP_STATION", "hpp", "missing", shared_river_id="river")],
    )

    assert result["links"] == []
    assert result["inventory"][0]["map_status"] == "RELATION_EXISTS_SPATIAL_RENDER_BLOCKED"
    assert result["inventory"][0]["blocker"] == "SPATIAL_ENDPOINT_MISSING"
    assert result["coverage"]["HPP_STATION"] == {
        "TOTAL_EVIDENCE_RELATIONS": 1, "BOTH_SPATIAL_ENDPOINTS": 0,
        "SPATIALLY_RENDERABLE": 0,
        "RENDERED": 0, "BLOCKED": 1,
    }


def test_relation_type_counts_and_tooltip_payload_reconcile(monkeypatch):
    river = feature("river", "river", 5, 0, {
        "type": "LineString", "coordinates": [[0, 0], [10, 0]],
    })
    evidence = relation("HPP_RIVER", "hpp", "river")
    result = project(monkeypatch, [feature("hpp", "hpp", 4, 4), river], kg=[evidence])

    assert sum(row["RENDERED"] for row in result["coverage"].values()) == len(result["links"])
    assert result["coverage"]["HPP_RIVER"]["TOTAL_EVIDENCE_RELATIONS"] == 1
    link = result["links"][0]
    assert link["relation_type"] == "HPP_RIVER"
    assert link["evidence_type"] == "DIRECT"
    assert link["provenance"] == "fixture-source"
    assert link["geometry_semantics"] == "SEMANTIC_RELATION"
