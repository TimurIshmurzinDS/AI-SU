from pathlib import Path

import pytest
from rdflib import Graph, Literal, Namespace, RDF

from backend.analytics import service
from backend.analytics import routes
from backend.analytics.shacl_validation import validate_graph
from scripts.research_snapshot import build_snapshot


AE = Namespace("https://aiforenergy.kz/ontology/")
ID = Namespace("https://aiforenergy.kz/id/entity/")


def test_graph_search_is_bounded_and_type_disambiguated(monkeypatch):
    captured = []
    def fake_sparql(query):
        captured.append(query)
        return [
            {"entity": str(ID["ent_hpp"]), "label": "Moynak hydroelectric plant", "type": str(AE.HydropowerPlant)},
            {"entity": str(ID["ent_org"]), "label": "Moynak HPP", "type": str(AE.Organization)},
        ]
    monkeypatch.setattr(service, "sparql", fake_sparql)
    result = service.graph_search("Moynak", 20)
    assert {item["type"] for item in result["results"]} == {"HydropowerPlant", "Organization"}
    assert "LIMIT 20" in captured[0]
    assert "skos:altLabel" in captured[0]
    assert "https://aiforenergy.kz/id/entity/" in captured[0]
    with pytest.raises(ValueError):
        service.graph_search("x")


def test_cyrillic_search_uses_bounded_transliteration_and_route(monkeypatch):
    captured = []
    monkeypatch.setattr(service, "sparql", lambda query: captured.append(query) or [])
    result = routes.graph_search("Мойнак", 20, None)
    assert result["ok"] is True
    assert '"moynak"' in captured[0]
    assert '"мойнак"' in captured[0]
    assert "LIMIT 20" in captured[0]


def test_neighborhood_is_bounded_and_only_returns_asserted_edges(monkeypatch):
    iri = str(ID["ent_center"])
    seen = []
    def fake_sparql(query):
        seen.append(query)
        return [{"s": iri, "p": str(AE.locatedOn), "o": str(ID["ent_river"]),
                 "sType": str(AE.HydropowerPlant), "oType": str(AE.River)}]
    monkeypatch.setattr(service, "sparql", fake_sparql)
    result = service.graph_neighborhood(iri, 10, 2)
    assert result["depth"] == 2
    assert result["shown_relations"] == 1
    assert len(result["edges"]) == 1 and result["edges"][0]["kind"] == "DOMAIN"
    assert "LIMIT 11" in seen[0]
    with pytest.raises(ValueError):
        service.graph_neighborhood("https://outside.example/entity/1")


def test_ontology_class_neighborhood_links_asserted_members_and_parent(monkeypatch):
    class_iri = str(AE.HydropowerPlant)
    member = str(ID["ent_hpp"])
    parent = str(AE.EnergyAsset)
    captured = []
    def fake_sparql(query):
        captured.append(query)
        if "SELECT ?label" in query:
            return [{"label": "HydropowerPlant"}]
        return [
            {"s": member, "sLabel": "Moynak", "p": str(RDF.type), "o": class_iri,
             "oLabel": "HydropowerPlant"},
            {"s": class_iri, "p": "http://www.w3.org/2000/01/rdf-schema#subClassOf",
             "o": parent, "oLabel": "EnergyAsset"},
        ]
    monkeypatch.setattr(service, "sparql", fake_sparql)
    result = service.graph_neighborhood(class_iri, 10)
    assert result["center"] == class_iri
    assert {edge["kind"] for edge in result["edges"]} == {"INSTANCE_OF", "SUBCLASS_OF"}
    assert {node["kind"] for node in result["nodes"]} == {"INSTANCE", "ONTOLOGY_CLASS"}
    assert "LIMIT 11" in captured[1]
    assert "rdf:type owl:Class" in captured[0]
    with pytest.raises(ValueError):
        service._ontology_class_label("https://evil.example/Class")


def test_versioned_shapes_detect_type_violation_and_do_not_claim_truth():
    data = Graph()
    data.add((ID["hpp"], RDF.type, AE.HydropowerPlant))
    data.add((ID["wrong"], RDF.type, AE.Organization))
    data.add((ID["hpp"], AE.usesReservoir, ID["wrong"]))
    report = validate_graph(data)
    assert report["shapes_version"] == "hydro-core-v1"
    assert report["violation_count"] == 1
    assert report["conforms"] is False
    assert "does not prove factual truth" in report["caveat"]


def test_research_snapshot_has_hashes_and_no_secrets():
    snapshot = build_snapshot()
    assert snapshot["application_scope"] == "Ile-Balkhash Basin"
    assert len(snapshot["ontology_sha256"]) == 64
    assert snapshot["git_commit"]
    assert "password" not in str(snapshot).lower()
    assert "connection_string" not in str(snapshot).lower()
