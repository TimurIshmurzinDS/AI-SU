"""Compact EO provenance projection; never emits pixel-level graph nodes."""
from __future__ import annotations

import json
import os
import re
from typing import Any

from backend.graph.client import GraphDBClient


PROVENANCE_GRAPH = os.getenv("GRAPHDB_PROVENANCE_GRAPH", "https://aiforenergy.kz/graph/provenance")
ENTITY = re.compile(r"https://aiforenergy\.kz/id/entity/[A-Za-z0-9_-]+\Z")
SAFE_ID = re.compile(r"[A-Za-z0-9_-]+\Z")


def _literal(value: Any) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def publish_provenance(scene: dict[str, Any], run: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    entity = run["canonical_entity_id"]
    if not ENTITY.fullmatch(entity):
        raise ValueError("INVALID_CANONICAL_ENTITY")
    identifiers = [scene["scene_id"], run["processing_run_id"], run["aoi_spatial_id"]]
    identifiers += [row["observation_id"] for row in rows]
    if any(not SAFE_ID.fullmatch(str(value)) for value in identifiers):
        raise ValueError("INVALID_EO_PROVENANCE_IDENTIFIER")
    scene_iri = f"https://aiforenergy.kz/id/eo-scene/{scene['scene_id']}"
    run_iri = f"https://aiforenergy.kz/id/eo-run/{run['processing_run_id']}"
    aoi_iri = f"https://aiforenergy.kz/id/geometry/{run['aoi_spatial_id']}"
    triples = [
        f"<{scene_iri}> a <https://aiforenergy.kz/ontology/EarthObservationScene> ; "
        f"<https://aiforenergy.kz/ontology/acquisitionTime> {_literal(scene['acquisition_datetime'])} ; "
        f"<https://aiforenergy.kz/ontology/coversEntity> <{entity}> .",
        f"<{run_iri}> a <https://aiforenergy.kz/ontology/EOProcessingRun> ; "
        f"<http://www.w3.org/ns/prov#used> <{scene_iri}> ; "
        f"<https://aiforenergy.kz/ontology/aboutEntity> <{entity}> ; "
        f"<https://aiforenergy.kz/ontology/usesAOI> <{aoi_iri}> ; "
        f"<https://aiforenergy.kz/ontology/methodVersion> {_literal(run['method_version'])} .",
    ]
    subjects = [scene_iri, run_iri]
    artifacts: set[str] = set()
    for row in rows:
        observation_iri = f"https://aiforenergy.kz/id/eo-observation/{row['observation_id']}"
        subjects.append(observation_iri)
        artifact = row.get("derived_artifact_id")
        artifact_triple = ""
        if artifact and SAFE_ID.fullmatch(str(artifact)):
            artifact_iri = f"https://aiforenergy.kz/id/eo-artifact/{artifact}"
            artifacts.add(artifact_iri)
            artifact_triple = (f" ; <http://www.w3.org/ns/prov#generated> "
                               f"<{artifact_iri}>")
        triples.append(
            f"<{observation_iri}> a <https://aiforenergy.kz/ontology/DerivedEOObservation> ; "
            f"<http://www.w3.org/ns/prov#wasGeneratedBy> <{run_iri}> ; "
            f"<https://aiforenergy.kz/ontology/aboutEntity> <{entity}> ; "
            f"<https://aiforenergy.kz/ontology/metric> {_literal(row['metric'])} ; "
            f"<https://aiforenergy.kz/ontology/qualityStatus> {_literal(row['quality_status'])} ; "
            f"<https://aiforenergy.kz/ontology/scientificValidationStatus> "
            f"{_literal(row['scientific_validation_status'])}"
            f"{artifact_triple} ."
        )
        triples.append(
            f"<{entity}> <https://aiforenergy.kz/ontology/HAS_EO> <{observation_iri}> ."
        )
    for artifact_iri in sorted(artifacts):
        subjects.append(artifact_iri)
        triples.append(
            f"<{run_iri}> <http://www.w3.org/ns/prov#generated> <{artifact_iri}> . "
            f"<{artifact_iri}> a <https://aiforenergy.kz/ontology/EODerivedArtifact> ; "
            f"<http://www.w3.org/ns/prov#wasGeneratedBy> <{run_iri}> ; "
            f"<https://aiforenergy.kz/ontology/aboutEntity> <{entity}> ; "
            f"<https://aiforenergy.kz/ontology/derivedFromScene> <{scene_iri}> ."
        )
    values = " ".join(f"<{subject}>" for subject in subjects)
    update = f"""
        DELETE {{ GRAPH <{PROVENANCE_GRAPH}> {{ ?subject ?predicate ?object }} }}
        WHERE {{ GRAPH <{PROVENANCE_GRAPH}> {{ VALUES ?subject {{ {values} }} ?subject ?predicate ?object }} }};
        INSERT DATA {{ GRAPH <{PROVENANCE_GRAPH}> {{ {' '.join(triples)} }} }}
    """
    client = GraphDBClient(
        base_url=os.getenv("GRAPHDB_URL", "http://localhost:7201"),
        repository=os.getenv("GRAPHDB_REPOSITORY", "hydro-kg"), timeout=15,
    )
    client.update(update)
    return {"state": "PUBLISHED", "subjects": len(subjects), "pixel_nodes": 0}
