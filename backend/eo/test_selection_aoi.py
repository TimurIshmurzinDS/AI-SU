from __future__ import annotations

import pytest

from backend.eo import geometry
from backend.eo.geometry_registry import BESTYUBINSK_IRI


@pytest.fixture(autouse=True)
def no_registered_geometry(monkeypatch):
    monkeypatch.setattr("backend.eo.geometry_registry.load_validated_geometry", lambda _iri: None)
    monkeypatch.setattr("backend.gis.spatial_representations.preferred_physical_geometry", lambda _iri: None)
    monkeypatch.setattr("backend.gis.spatial_representations.preferred_analysis_zone", lambda _iri: None)


def test_missing_canonical_entity_is_not_misreported_as_wrong_type(monkeypatch):
    monkeypatch.setattr(geometry.graph_service, "graph_entity",
                        lambda _iri: {"type": "Entity", "properties": []})
    with pytest.raises(ValueError, match="^CANONICAL_ENTITY_NOT_FOUND$"):
        geometry.resolve_canonical_aoi(BESTYUBINSK_IRI)


def test_non_reservoir_type_is_rejected_without_using_nearby_geometry(monkeypatch):
    monkeypatch.setattr(geometry.graph_service, "graph_entity", lambda _iri: {
        "type": "HydropowerPlant", "properties": [{
            "predicate": "http://www.w3.org/1999/02/22-rdf-syntax-ns#type",
            "value": "https://aiforenergy.kz/ontology/HydropowerPlant",
        }],
    })
    with pytest.raises(ValueError, match="^CANONICAL_RESERVOIR_REQUIRED$"):
        geometry.resolve_canonical_aoi(BESTYUBINSK_IRI)


def test_any_asserted_reservoir_type_survives_display_type_mismatch(monkeypatch):
    monkeypatch.setattr(geometry.graph_service, "graph_entity", lambda _iri: {
        "type": "HydropowerPlant", "properties": [
            {"predicate": "http://www.w3.org/1999/02/22-rdf-syntax-ns#type",
             "value": "https://aiforenergy.kz/ontology/Reservoir"},
            {"predicate": "http://www.w3.org/1999/02/22-rdf-syntax-ns#type",
             "value": "https://aiforenergy.kz/ontology/HydropowerPlant"},
        ],
    })
    with pytest.raises(ValueError, match="^MISSING_GEOMETRY$"):
        geometry.resolve_canonical_aoi(BESTYUBINSK_IRI)


def test_river_requires_an_explicit_analysis_zone(monkeypatch):
    monkeypatch.setattr(geometry.graph_service, "graph_entity", lambda _iri: {
        "type": "River", "properties": [{
            "predicate": "http://www.w3.org/1999/02/22-rdf-syntax-ns#type",
            "value": "https://aiforenergy.kz/ontology/River",
        }],
    })
    with pytest.raises(ValueError, match="^MISSING_ANALYSIS_ZONE$"):
        geometry.resolve_canonical_aoi(BESTYUBINSK_IRI)
