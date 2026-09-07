from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

from backend.analytics.service import GRAPH_SEMANTIC, short_iri, sparql


RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
RDFS_SUBCLASS = "http://www.w3.org/2000/01/rdf-schema#subClassOf"
OWL_CLASS = "http://www.w3.org/2002/07/owl#Class"
OWL_OBJECT_PROPERTY = "http://www.w3.org/2002/07/owl#ObjectProperty"
STRUCTURAL = {
    RDF_TYPE,
    RDFS_SUBCLASS,
    "http://www.w3.org/2000/01/rdf-schema#domain",
    "http://www.w3.org/2000/01/rdf-schema#range",
    "http://www.w3.org/2002/07/owl#inverseOf",
}


def components(nodes: set[str], edges: list[tuple[str, str]]) -> list[set[str]]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    for left, right in edges:
        adjacency[left].add(right)
        adjacency[right].add(left)
    unseen = set(nodes)
    output: list[set[str]] = []
    while unseen:
        root = unseen.pop()
        component = {root}
        queue = deque([root])
        while queue:
            current = queue.popleft()
            for neighbor in adjacency.get(current, ()):
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    component.add(neighbor)
                    queue.append(neighbor)
        output.append(component)
    return sorted(output, key=lambda item: (-len(item), sorted(item)[0]))


def audit() -> dict:
    rows = sparql(f"""
SELECT ?s ?p ?o WHERE {{
  GRAPH <{GRAPH_SEMANTIC}> {{
    ?s ?p ?o .
    FILTER(isIRI(?s) && isIRI(?o))
  }}
}}
""")
    triples = [(r["s"], r["p"], r["o"]) for r in rows]
    label_rows = sparql(f"""
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?s ?label WHERE {{
  GRAPH <{GRAPH_SEMANTIC}> {{ ?s rdfs:label ?label }}
}}
""")
    labels = {row["s"]: row["label"] for row in label_rows}
    classes = {s for s, p, o in triples if p == RDF_TYPE and o == OWL_CLASS}
    predicates = {s for s, p, o in triples if p == RDF_TYPE and o == OWL_OBJECT_PROPERTY}
    instance_types = {
        s: o
        for s, p, o in triples
        if p == RDF_TYPE and o in classes and s not in classes
    }
    instances = set(instance_types)
    type_edges = [(s, o) for s, o in instance_types.items()]
    subclass_edges = [
        (s, o) for s, p, o in triples
        if p == RDFS_SUBCLASS and s in classes and o in classes
    ]
    domain_triples = [
        (s, p, o) for s, p, o in triples
        if s in instances and o in instances and p not in STRUCTURAL
    ]

    full_nodes = classes | instances
    full_edges = type_edges + subclass_edges + [(s, o) for s, _, o in domain_triples]
    full_components = components(full_nodes, full_edges)
    domain_components = components(instances, [(s, o) for s, _, o in domain_triples])

    def summarize(items: list[set[str]], with_classes: bool) -> list[dict]:
        result = []
        for index, item in enumerate(items[:20], start=1):
            type_counts = Counter(
                "ONTOLOGY_CLASS" if iri in classes else short_iri(instance_types.get(iri)) or "UNTYPED"
                for iri in item
            )
            result.append({
                "rank": index,
                "size": len(item),
                "entity_types": dict(sorted(type_counts.items())),
                "examples": sorted(short_iri(iri) for iri in item)[:15],
                "includes_classes": with_classes and any(iri in classes for iri in item),
            })
        return result

    missing_by_type = Counter(short_iri(instance_types[i]) for i in instances)
    linked_instances: set[str] = set()
    for s, _, o in domain_triples:
        linked_instances.update((s, o))
    linked_by_type = Counter(
        short_iri(instance_types[item]) for item in linked_instances
    )

    def display(iri: str) -> str:
        return labels.get(iri) or short_iri(iri)

    def path_samples(
        predicate_names: set[str],
        limit: int = 10,
        subject_types: set[str] | None = None,
    ) -> list[dict]:
        return [
            {
                "subject": display(s),
                "predicate": short_iri(p),
                "object": display(o),
            }
            for s, p, o in domain_triples
            if short_iri(p) in predicate_names
            and (
                subject_types is None
                or short_iri(instance_types[s]) in subject_types
            )
        ][:limit]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "semantic_graph": GRAPH_SEMANTIC,
        "iri_triples": len(triples),
        "nodes": len(full_nodes),
        "ontology_classes": len(classes),
        "instances": len(instances),
        "predicate_resources_excluded_from_main_graph": len(predicates),
        "edges": {
            "instance_of": len(type_edges),
            "subclass_of": len(subclass_edges),
            "domain": len(domain_triples),
            "domain_by_predicate": dict(sorted(Counter(short_iri(p) for _, p, _ in domain_triples).items())),
        },
        "full_graph": {
            "components": len(full_components),
            "isolated_nodes": sum(len(item) == 1 for item in full_components),
            "largest_component": len(full_components[0]) if full_components else 0,
            "top_components": summarize(full_components, True),
        },
        "instance_domain_graph": {
            "components": len(domain_components),
            "isolated_nodes": sum(len(item) == 1 for item in domain_components),
            "largest_component": len(domain_components[0]) if domain_components else 0,
            "top_components": summarize(domain_components, False),
        },
        "instances_without_domain_relation_by_type": dict(sorted(
            (kind, count - linked_by_type.get(kind, 0))
            for kind, count in missing_by_type.items()
            if count - linked_by_type.get(kind, 0) > 0
        )),
        "sample_instance_types": [
            {"instance": short_iri(s), "class": short_iri(o)}
            for s, o in sorted(instance_types.items())[:20]
        ],
        "sample_domain_relations": [
            {"subject": display(s), "predicate": short_iri(p), "object": display(o)}
            for s, p, o in domain_triples[:20]
        ],
        "path_smoke": {
            "station_to_water": path_samples({"locatedOn"}, subject_types={"HydrologicalStation"}),
            "river_network": path_samples({"tributaryOf", "flowsInto"}, subject_types={"River"}),
            "hpp_to_water": path_samples({"locatedOn", "usesReservoir"}, subject_types={"HydropowerPlant"}),
            "hpp_to_organization": path_samples({"ownedBy", "operatedBy", "registeredTo"}, subject_types={"HydropowerPlant"}),
            "administrative_context": path_samples({"locatedIn"}),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="audit")
    parser.add_argument("--output-root", default="storage/audits/kg_connectivity")
    args = parser.parse_args()
    payload = audit()
    root = Path(args.output_root)
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = root / f"{args.label}_{stamp}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (root / f"latest_{args.label}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(path)
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
