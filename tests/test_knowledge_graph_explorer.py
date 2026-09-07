from backend.analytics import service


def test_graph_explorer_separates_classes_instances_and_predicates(monkeypatch):
    base = "https://aiforenergy.kz/ontology/"
    entity = "https://aiforenergy.kz/id/entity/ile"

    monkeypatch.setattr(
        service,
        "graph_summary",
        lambda: {"available": True, "semantic_triples": 12},
    )

    def fake_sparql(query: str):
        if "?s rdf:type ?o" in query:
            return [{
                "s": entity,
                "sLabel": "Ile River",
                "o": base + "River",
                "oLabel": "River",
            }]
        if "rdfs:subClassOf ?o" in query:
            return [{
                "s": base + "River",
                "sLabel": "River",
                "o": base + "WaterBody",
                "oLabel": "WaterBody",
            }]
        return [{
            "s": entity,
            "sLabel": "Ile River",
            "sType": base + "River",
            "p": base + "flowsInto",
            "o": "https://aiforenergy.kz/id/entity/balkhash",
            "oLabel": "Lake Balkhash",
            "oType": base + "Lake",
        }]

    monkeypatch.setattr(service, "sparql", fake_sparql)
    result = service.graph_explorer()

    nodes = {node["id"]: node for node in result["nodes"]}
    assert nodes[entity]["kind"] == "INSTANCE"
    assert nodes[base + "River"]["kind"] == "ONTOLOGY_CLASS"
    assert base + "flowsInto" not in nodes

    edge_kinds = {edge["kind"] for edge in result["edges"]}
    assert edge_kinds == {"INSTANCE_OF", "SUBCLASS_OF", "DOMAIN"}

