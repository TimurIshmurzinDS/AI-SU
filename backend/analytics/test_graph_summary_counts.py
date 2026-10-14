from __future__ import annotations

from backend.analytics import service


def test_graph_summary_separates_application_and_repository_triples(monkeypatch):
    calls: list[str] = []

    def fake_sparql(query: str):
        calls.append(query)
        if "GROUP BY ?g" in query:
            return [
                {"g": service.GRAPH_SEMANTIC, "count": "10"},
                {"g": service.GRAPH_PROVENANCE, "count": "20"},
                {"g": "https://aiforenergy.kz/graph/hydro-reference", "count": "100"},
                {"g": "https://aiforenergy.kz/graph/web-relations", "count": "5"},
            ]
        return [{
            "instances": "4",
            "classes": "3",
            "domainRelations": "2",
            "subclasses": "1",
        }]

    monkeypatch.setattr(service, "sparql", fake_sparql)

    summary = service.graph_summary()

    assert summary["semantic_triples"] == 10
    assert summary["provenance_triples"] == 20
    assert summary["application_knowledge_triples"] == 30
    assert summary["hydro_reference_triples"] == 100
    assert summary["total_triples"] == 135
    assert summary["entity_instances"] == 4
    assert summary["relations"] == 2
    assert len(calls) == 2
