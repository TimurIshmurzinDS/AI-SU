from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from src.canonical.entity_registry import (
    EntityRegistry,
)
from src.graph.iris import (
    assertion_iri,
    asset_iri,
    entity_iri,
    evidence_iri,
    relation_iri,
)
from src.graph.ntriples import triple
from src.graph import vocab
from src.semantics.store import (
    SemanticStore,
)
from src.semantics.human_hydro import (
    select_human_semantic_entity_ids,
)


@dataclass(frozen=True)
class GraphProjectionResult:
    entities: int
    relations: int
    assertions: int

    semantic_triples: int
    provenance_triples: int

    predicates: dict[str, int]

    semantic_path: str
    provenance_path: str
    manifest_path: str


class GraphProjector:
    def __init__(
        self,
        *,
        entity_registry: EntityRegistry | None = None,
        semantic_store: SemanticStore | None = None,
        output_root: str | Path = (
            "storage/graph/export"
        ),
    ):
        self.entities = (
            entity_registry
            or EntityRegistry()
        )

        self.semantic_store = (
            semantic_store
            or SemanticStore()
        )

        self.output_root = Path(
            output_root
        )

    def build(
        self,
    ) -> GraphProjectionResult:
        entities = {
            entity.entity_id:
            entity
            for entity
            in self.entities.all()
        }

        relations = (
            self.semantic_store
            .load_relations()
        )

        assertions = (
            self.semantic_store
            .load_assertions()
        )

        dangling_relations = [
            relation
            for relation in relations
            if relation.subject_entity_id not in entities
            or relation.object_entity_id not in entities
        ]
        dangling_relation_ids = {
            relation.relation_id for relation in dangling_relations
        }
        relations = [
            relation
            for relation in relations
            if relation.relation_id not in dangling_relation_ids
        ]

        semantic = set()
        provenance = set()

        from src.graph.ontology_schema import ontology_triples
        semantic.update(ontology_triples())

        predicate_counts = Counter()

        human_semantic_entity_ids = (
            select_human_semantic_entity_ids(
                entities.values()
            )
        )
        human_relations = [
            relation for relation in relations
            if relation.subject_entity_id in human_semantic_entity_ids
            and relation.object_entity_id in human_semantic_entity_ids
        ]
        relation_map = {
            relation.relation_id: relation for relation in human_relations
        }
        all_relation_ids = {relation.relation_id for relation in relations}

        for entity in (
            entities.values()
        ):
            if (
                entity.entity_id
                not in human_semantic_entity_ids
            ):
                continue

            self._project_entity(
                semantic,
                entity,
            )

        for relation in human_relations:
            predicate_iri = (
                vocab.PREDICATE_BY_NAME
                .get(
                    relation.predicate
                )
            )

            # V14.5C predicate compatibility
            if predicate_iri is None:
                from rdflib import URIRef

                compatibility_predicates = {
                    "DESCRIBES": URIRef(
                        "https://aiforenergy.kz/ontology/describes"
                    ),
                    "HAS_REGIONAL_METRIC": URIRef(
                        "https://aiforenergy.kz/ontology/hasRegionalMetric"
                    ),
                }

                predicate_iri = (
                    compatibility_predicates.get(
                        relation.predicate
                    )
                )

            if predicate_iri is None:
                raise RuntimeError(
                    "Graph predicate is not mapped: "
                    f"{relation.predicate}"
                )

            self._project_relation(
                semantic,
                provenance,
                relation,
                predicate_iri,
                include_semantic=True,
            )

            predicate_counts[
                relation.predicate
            ] += 1

        orphan_assertions = 0
        scope_excluded_assertions = 0
        projected_assertions = 0

        for assertion in assertions:
            relation = relation_map.get(
                assertion.relation_id
            )

            if relation is None:
                if assertion.relation_id in all_relation_ids:
                    scope_excluded_assertions += 1
                else:
                    orphan_assertions += 1
                continue

            self._project_assertion(
                provenance,
                assertion,
            )
            projected_assertions += 1

        self.output_root.mkdir(
            parents=True,
            exist_ok=True,
        )

        semantic_path = (
            self.output_root
            / "semantic.nt"
        )

        provenance_path = (
            self.output_root
            / "provenance.nt"
        )

        manifest_path = (
            self.output_root
            / "manifest.json"
        )

        self._write_nt(
            semantic_path,
            semantic,
        )

        self._write_nt(
            provenance_path,
            provenance,
        )

        manifest = {
            "entities":
            len(human_semantic_entity_ids),

            "source_entities":
            len(entities),

            "relations":
            len(human_relations),

            "assertions":
            projected_assertions,

            "integrity_cleanup": {
                "dangling_relations_skipped": len(dangling_relations),
                "orphan_assertions_skipped": orphan_assertions,
                "scope_excluded_relations": len(relations) - len(human_relations),
                "scope_excluded_assertions": scope_excluded_assertions,
            },

            "semantic_triples":
            len(semantic),

            "provenance_triples":
            len(provenance),

            "predicates":
            dict(
                predicate_counts
            ),

            "semantic_path":
            str(
                semantic_path
            ),

            "provenance_path":
            str(
                provenance_path
            ),

            "projection_policy": {
                "numeric_observations":
                "PostgreSQL only",

                "semantic_entities":
                "GraphDB",

                "semantic_relations":
                "GraphDB",

                "relation_provenance":
                "GraphDB",
            },
        }

        manifest_path.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return GraphProjectionResult(
            entities=len(human_semantic_entity_ids),
            relations=len(human_relations),
            assertions=projected_assertions,
            semantic_triples=len(
                semantic
            ),
            provenance_triples=len(
                provenance
            ),
            predicates=dict(
                predicate_counts
            ),
            semantic_path=str(
                semantic_path
            ),
            provenance_path=str(
                provenance_path
            ),
            manifest_path=str(
                manifest_path
            ),
        )

    def _project_entity(
        self,
        triples: set[str],
        entity,
    ):
        # V14.5J DATAINFOPARSE GEO ENTITY METADATA
        from src.graph.entity_metadata import project_entity_metadata
        project_entity_metadata(triples, entity)
        subject = entity_iri(
            entity.entity_id
        )

        type_iri = (
            vocab
            .ENTITY_CLASS_BY_TYPE
            .get(
                entity.entity_type
            )
        )

        triples.add(
            triple(
                subject,
                vocab.TYPE,
                (
                    type_iri
                    or vocab.CANONICAL_ENTITY
                ),
            )
        )

        triples.add(
            triple(
                subject,
                vocab.LABEL,
                entity.canonical_name,
                object_is_iri=False,
            )
        )

        for alias in sorted(
            set(
                entity.aliases
            )
        ):
            if (
                alias
                and alias
                != entity.canonical_name
            ):
                triples.add(
                    triple(
                        subject,
                        vocab.ALT_LABEL,
                        alias,
                        object_is_iri=False,
                    )
                )

        if (
            entity.entity_type
            == "parameter"
        ):
            code = str(
                (
                    entity.metadata
                    or {}
                ).get(
                    "parameter_code"
                )
                or ""
            ).strip()

            if code:
                triples.add(
                    triple(
                        subject,
                        vocab.PARAMETER_CODE,
                        code,
                        object_is_iri=False,
                    )
                )

        if (
            entity.entity_type
            == "observation_summary"
        ):
            metadata = (
                entity.metadata
                or {}
            )

            properties = [
                (
                    vocab.OBSERVATION_COUNT,
                    metadata.get(
                        "observation_count"
                    ),
                ),
                (
                    vocab.FIRST_OBSERVATION_DATE,
                    metadata.get(
                        "first_observation_date"
                    ),
                ),
                (
                    vocab.LAST_OBSERVATION_DATE,
                    metadata.get(
                        "last_observation_date"
                    ),
                ),
                (
                    vocab.UNIT_LABEL,
                    metadata.get(
                        "unit"
                    ),
                ),
                (
                    vocab.DOMAIN_NAME,
                    metadata.get(
                        "domain"
                    ),
                ),
                (
                    vocab.PARAMETER_CODE,
                    metadata.get(
                        "parameter_code"
                    ),
                ),
            ]

            for predicate, value in properties:
                if (
                    value is None
                    or str(value).strip()
                    == ""
                ):
                    continue

                triples.add(
                    triple(
                        subject,
                        predicate,
                        str(value),
                        object_is_iri=False,
                    )
                )

    def _project_relation(
        self,
        semantic_triples: set[str],
        provenance_triples: set[str],
        relation,
        predicate_iri: str,
        *,
        include_semantic: bool = True,
    ):
        subject = entity_iri(
            relation.subject_entity_id
        )

        obj = entity_iri(
            relation.object_entity_id
        )

        relation_subject = relation_iri(
            relation.relation_id
        )

        # Human-readable semantic graph: direct domain edge only.
        if include_semantic:
            semantic_triples.add(
                triple(
                    subject,
                    predicate_iri,
                    obj,
                )
            )

        # Technical relation resource belongs to provenance only.
        provenance_triples.add(
            triple(
                relation_subject,
                vocab.TYPE,
                vocab.CANONICAL_RELATION,
            )
        )

        provenance_triples.add(
            triple(
                relation_subject,
                vocab.RELATION_ID,
                relation.relation_id,
                object_is_iri=False,
            )
        )

        provenance_triples.add(
            triple(
                relation_subject,
                vocab.RELATION_STATUS,
                relation.status,
                object_is_iri=False,
            )
        )

        provenance_triples.add(
            triple(
                relation_subject,
                vocab.RELATION_SUBJECT,
                subject,
            )
        )

        provenance_triples.add(
            triple(
                relation_subject,
                vocab.RELATION_PREDICATE,
                predicate_iri,
            )
        )

        provenance_triples.add(
            triple(
                relation_subject,
                vocab.RELATION_OBJECT,
                obj,
            )
        )

        if relation.metadata:
            provenance_triples.add(
                triple(
                    relation_subject,
                    vocab.METADATA_JSON,
                    json.dumps(
                        relation.metadata,
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    object_is_iri=False,
                )
            )

    def _project_assertion(
        self,
        triples: set[str],
        assertion,
    ):
        subject = assertion_iri(
            assertion.assertion_id
        )

        relation_subject = relation_iri(
            assertion.relation_id
        )

        source_asset = asset_iri(
            assertion.asset_id
        )

        triples.add(
            triple(
                subject,
                vocab.TYPE,
                vocab.CANONICAL_ASSERTION,
            )
        )

        triples.add(
            triple(
                subject,
                vocab.ASSERTION_ID,
                assertion.assertion_id,
                object_is_iri=False,
            )
        )

        triples.add(
            triple(
                subject,
                vocab.SUPPORTS_RELATION,
                relation_subject,
            )
        )

        triples.add(
            triple(
                subject,
                vocab.WAS_DERIVED_FROM,
                source_asset,
            )
        )

        triples.add(
            triple(
                source_asset,
                vocab.TYPE,
                vocab.SOURCE_ASSET,
            )
        )

        triples.add(
            triple(
                source_asset,
                vocab.ASSET_ID,
                assertion.asset_id,
                object_is_iri=False,
            )
        )

        if assertion.source_name:
            triples.add(
                triple(
                    source_asset,
                    vocab.SOURCE_NAME,
                    assertion.source_name,
                    object_is_iri=False,
                )
            )

        triples.add(
            triple(
                subject,
                vocab.CONFIDENCE,
                assertion.confidence,
                object_is_iri=False,
                datatype=(
                    vocab.XSD
                    + "decimal"
                ),
            )
        )

        triples.add(
            triple(
                subject,
                vocab.EXTRACTION_METHOD,
                assertion.extraction_method,
                object_is_iri=False,
            )
        )

        if assertion.source_text:
            triples.add(
                triple(
                    subject,
                    vocab.SOURCE_TEXT,
                    assertion.source_text,
                    object_is_iri=False,
                )
            )

        for evidence_id_value in sorted(
            set(
                assertion.evidence_ids
            )
        ):
            evidence_subject = (
                evidence_iri(
                    evidence_id_value
                )
            )

            triples.add(
                triple(
                    subject,
                    vocab.HAS_EVIDENCE,
                    evidence_subject,
                )
            )

            triples.add(
                triple(
                    evidence_subject,
                    vocab.TYPE,
                    vocab.EVIDENCE_REF,
                )
            )

            triples.add(
                triple(
                    evidence_subject,
                    vocab.EVIDENCE_ID,
                    evidence_id_value,
                    object_is_iri=False,
                )
            )

            triples.add(
                triple(
                    evidence_subject,
                    vocab.WAS_DERIVED_FROM,
                    source_asset,
                )
            )

        if assertion.metadata:
            triples.add(
                triple(
                    subject,
                    vocab.METADATA_JSON,
                    json.dumps(
                        assertion.metadata,
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    object_is_iri=False,
                )
            )

    def _write_nt(
        self,
        path: Path,
        triples: set[str],
    ):
        body = "\n".join(
            sorted(
                triples
            )
        )

        if body:
            body += "\n"

        path.write_text(
            body,
            encoding="utf-8",
        )
