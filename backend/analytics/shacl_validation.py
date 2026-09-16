"""Versioned local SHACL-core subset for a small, documented shape vocabulary.

This intentionally supports only sh:targetClass, sh:targetSubjectsOf,
sh:path, sh:class, sh:or and sh:pattern. It is not a general SHACL engine.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rdflib import Graph, RDF, RDFS, URIRef
from rdflib.namespace import Namespace
from rdflib.collection import Collection

SH = Namespace("http://www.w3.org/ns/shacl#")
SHAPES_PATH = Path(__file__).resolve().parent / "shapes" / "hydro_core_v1.ttl"
SHAPES_VERSION = "hydro-core-v1"


def validate_graph(data: Graph, shapes_path: Path = SHAPES_PATH) -> dict[str, Any]:
    shapes = Graph()
    shapes.parse(shapes_path, format="turtle")
    violations: list[dict[str, str]] = []

    def instance_of(node: URIRef, expected: URIRef) -> bool:
        actual = list(data.objects(node, RDF.type))
        if expected in actual:
            return True
        visited = set(actual)
        pending = list(actual)
        while pending:
            current = pending.pop()
            for parent in data.objects(current, RDFS.subClassOf):
                if parent == expected:
                    return True
                if parent not in visited:
                    visited.add(parent)
                    pending.append(parent)
        return False

    for shape in shapes.subjects(RDF.type, SH.NodeShape):
        targets: set[URIRef] = set()
        for target_class in shapes.objects(shape, SH.targetClass):
            targets.update(data.subjects(RDF.type, target_class))
        for target_predicate in shapes.objects(shape, SH.targetSubjectsOf):
            targets.update(data.subjects(target_predicate, None))
        for target in targets:
            for prop in shapes.objects(shape, SH.property):
                path = shapes.value(prop, SH.path)
                if not isinstance(path, URIRef):
                    continue
                for value in data.objects(target, path):
                    expected = shapes.value(prop, SH["class"])
                    options = shapes.value(prop, SH["or"])
                    pattern = shapes.value(prop, SH.pattern)
                    valid = True
                    if expected is not None:
                        valid = isinstance(value, URIRef) and instance_of(value, expected)
                    if options is not None:
                        choices = [shapes.value(entry, SH["class"]) for entry in Collection(shapes, options)]
                        valid = isinstance(value, URIRef) and any(choice and instance_of(value, choice) for choice in choices)
                    if pattern is not None:
                        valid = bool(re.match(str(pattern), str(value)))
                    if not valid:
                        violations.append({
                            "shape": str(shape), "focus_node": str(target),
                            "path": str(path), "value": str(value),
                        })
    return {
        "ontology_version": "operational-hydro-ontology-current",
        "shapes_version": SHAPES_VERSION,
        "shapes_sha256": hashlib.sha256(shapes_path.read_bytes()).hexdigest(),
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "conforms": not violations,
        "violation_count": len(violations),
        "violations": violations,
        "engine": "documented SHACL-core subset (not pySHACL)",
        "caveat": "Shape conformance does not prove factual truth or source reliability.",
    }


def validate_local_export(path: Path) -> dict[str, Any]:
    data = Graph()
    data.parse(path, format="nt")
    return validate_graph(data)
