from __future__ import annotations

from backend.graph.ontology_registry import ontology_registry

from backend.graph.rdf_mapper import RDFMapper
from backend.graph.resolver import GraphEntityResolver

from backend.ingestion.semantic.knowledge_builder import (
    KnowledgeBatch,
)

from backend.ingestion.semantic.resolved_knowledge import (
    ResolvedEntity,
    ResolvedFact,
    ResolvedKnowledgeBatch,
    ResolvedRelation,
)


class GraphResolutionBridge:
    """
    Connects canonical semantic candidates to the
    real GraphDB entity resolver.

    Responsibilities:

    - resolve existing entities in GraphDB;
    - create deterministic URI proposals for new ones;
    - translate semantic concepts to RDF predicates;
    - preserve temporal facts;
    - never write to GraphDB.

    Writing is a separate GraphWriter responsibility.
    """

    def __init__(
        self,
        *,
        resolver: GraphEntityResolver,
        rdf_mapper: RDFMapper | None = None,
    ):
        self.resolver = resolver
        self.rdf_mapper = (
            rdf_mapper
            or RDFMapper()
        )

    def resolve(
        self,
        batch: KnowledgeBatch,
    ) -> ResolvedKnowledgeBatch:

        result = ResolvedKnowledgeBatch(
            source_filename=(
                batch.source_filename
            ),
            sheet_name=batch.sheet_name,
            warnings=list(
                batch.warnings
            ),
        )

        # temp_id -> real/proposed URI
        uri_map: dict[str, str] = {}

        # ====================================================
        # ENTITIES
        # ====================================================

        for entity in batch.entities:

            if not entity.label:
                result.warnings.append(
                    f"Entity {entity.temp_id} has no label."
                )
                continue

            match = self.resolver.resolve(
                entity.label
            )

            class_uri = (
                self.rdf_mapper
                .entity_class_uri(
                    entity.entity_type
                )
            )

            if match.matched and match.uri:

                resolved_uri = match.uri

                existing = True

                resolver_method = (
                    match.method
                )

                resolver_score = (
                    match.score
                )

            else:

                resolved_uri = (
                    self.rdf_mapper
                    .resource_uri(
                        entity_type=(
                            entity.entity_type
                        ),
                        temp_id=(
                            entity.temp_id
                        ),
                        external_id=(
                            entity.external_id
                            or entity.label
                        ),
                    )
                )

                existing = False
                resolver_method = "new_resource"
                resolver_score = 1.0

            uri_map[
                entity.temp_id
            ] = resolved_uri

            if class_uri is None:
                result.warnings.append(
                    f"Unknown RDF class mapping for "
                    f"entity type "
                    f"'{entity.entity_type}'."
                )

            result.entities.append(
                ResolvedEntity(
                    temp_id=(
                        entity.temp_id
                    ),
                    entity_type=(
                        entity.entity_type
                    ),
                    label=entity.label,
                    uri=resolved_uri,
                    class_uri=class_uri,
                    existing=existing,
                    resolver_method=(
                        resolver_method
                    ),
                    resolver_score=(
                        resolver_score
                    ),
                    external_id=(
                        entity.external_id
                    ),
                    metadata={
                        **entity.metadata,
                        "source_columns":
                            entity.source_columns,
                        "source_row":
                            entity.source_row,
                    },
                )
            )

        # ====================================================
        # FACTS
        # ====================================================

        for fact in batch.facts:

            subject_uri = uri_map.get(
                fact.subject_temp_id
            )

            if not subject_uri:
                result.warnings.append(
                    f"Fact '{fact.concept}' references "
                    f"unresolved subject "
                    f"'{fact.subject_temp_id}'."
                )
                continue

            predicate_uri = (
                self.rdf_mapper
                .predicate_uri(
                    fact.concept
                )
            )

            if predicate_uri is None:
                result.warnings.append(
                    f"Unknown RDF predicate mapping "
                    f"for concept "
                    f"'{fact.concept}'."
                )

            datatype_uri = (
                self.rdf_mapper
                .datatype_for_value(
                    fact.value,
                    fact.datatype,
                )
            )

            result.facts.append(
                ResolvedFact(
                    subject_uri=subject_uri,
                    predicate=fact.concept,
                    predicate_uri=(
                        predicate_uri
                    ),
                    value=fact.value,
                    datatype=(
                        fact.datatype
                    ),
                    datatype_uri=(
                        datatype_uri
                    ),
                    unit=fact.unit,
                    knowledge_kind=(
                        fact.knowledge_kind
                    ),
                    observed_at=(
                        fact.observed_at
                    ),
                    source_column=(
                        fact.source_column
                    ),
                    source_row=(
                        fact.source_row
                    ),
                    confidence=(
                        fact.confidence
                    ),
                    metadata=(
                        fact.metadata
                    ),
                )
            )

        # ====================================================
        # RELATIONS
        # ====================================================

        for relation in batch.relations:

            subject_uri = uri_map.get(
                relation.subject_temp_id
            )

            object_uri = uri_map.get(
                relation.object_temp_id
            )

            if not subject_uri:
                result.warnings.append(
                    f"Relation "
                    f"'{relation.predicate}' "
                    f"has unresolved subject."
                )
                continue

            if not object_uri:
                result.warnings.append(
                    f"Relation "
                    f"'{relation.predicate}' "
                    f"has unresolved object."
                )
                continue

            predicate_uri = (
                self.rdf_mapper
                .predicate_uri(
                    relation.predicate
                )
            )

            if predicate_uri is None:
                result.warnings.append(
                    f"Unknown RDF predicate mapping "
                    f"for relation "
                    f"'{relation.predicate}'."
                )

            result.relations.append(
                ResolvedRelation(
                    subject_uri=subject_uri,
                    predicate=(
                        relation.predicate
                    ),
                    predicate_uri=(
                        predicate_uri
                    ),
                    object_uri=(
                        object_uri
                    ),
                    source_column=(
                        relation.source_column
                    ),
                    source_row=(
                        relation.source_row
                    ),
                    confidence=(
                        relation.confidence
                    ),
                    metadata=(
                        relation.metadata
                    ),
                )
            )

        return result
