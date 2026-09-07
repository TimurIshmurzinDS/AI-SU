from __future__ import annotations

from backend.graph.client import (
    GraphDBClient,
)

from backend.graph.reader import (
    GraphReader,
)

from backend.graph.resolver import (
    GraphEntityResolver,
)

from backend.graph.validator import (
    GraphValidator,
)

from backend.graph.rdf_mapper import (
    RDFMapper,
)

from backend.ingestion.schemas import (
    KnowledgeCandidate,
)

from .schemas import (
    GraphChangeProposal,
    ProposedEntity,
    ProposedFact,
    ProposedRelation,
    ResolvedEntity,
)


class IngestionAgent:
    """
    Agent #1.

    Current responsibilities:

    - receive KnowledgeCandidate;
    - resolve existing GraphDB entities;
    - map internal concepts to RDF ontology;
    - validate candidates;
    - generate RDF-ready GraphChangeProposal.

    It still DOES NOT write automatically.
    """

    def __init__(
        self,
        graph_client: GraphDBClient
        | None = None,
    ):
        self.graph_client = (
            graph_client
            or GraphDBClient()
        )

        self.graph_reader = (
            GraphReader(
                self.graph_client
            )
        )

        self.resolver = (
            GraphEntityResolver(
                self.graph_reader
            )
        )

        self.validator = (
            GraphValidator()
        )

        self.rdf_mapper = (
            RDFMapper()
        )

    def process(
        self,
        candidate: KnowledgeCandidate,
    ) -> GraphChangeProposal:

        proposal = GraphChangeProposal(
            source_type=(
                candidate
                .source
                .source_type
                .value
            ),

            event_type=(
                candidate
                .event_type
                .value
            ),

            warnings=list(
                candidate.warnings
            ),
        )

        # Maps internal temp IDs to final RDF URIs.
        resource_map: dict[
            str,
            str,
        ] = {}

        # ====================================================
        # Entities
        # ====================================================

        for entity in candidate.entities:

            matched_uri = None

            if entity.label:
                match = (
                    self.resolver.resolve(
                        entity.label
                    )
                )

                proposal.resolved_entities.append(
                    ResolvedEntity(
                        mention=(
                            entity.label
                        ),

                        matched=(
                            match.matched
                        ),

                        existing_uri=(
                            match.uri
                        ),

                        existing_label=(
                            match.label
                        ),

                        existing_type=(
                            match.rdf_type
                        ),

                        confidence=(
                            match.score
                        ),

                        method=(
                            match.method
                        ),
                    )
                )

                if match.matched:
                    matched_uri = (
                        match.uri
                    )

            class_uri = (
                self.rdf_mapper
                .entity_class_uri(
                    entity.entity_type
                )
            )

            if class_uri is None:
                proposal.warnings.append(
                    "Unknown ontology class: "
                    f"{entity.entity_type}"
                )

            if matched_uri:
                final_uri = matched_uri

            else:
                final_uri = (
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
                        ),
                    )
                )

            resource_map[
                entity.temp_id
            ] = final_uri

            proposal.entities.append(
                ProposedEntity(
                    temp_id=(
                        entity.temp_id
                    ),

                    entity_type=(
                        entity.entity_type
                    ),

                    class_uri=(
                        class_uri
                    ),

                    label=(
                        entity.label
                    ),

                    existing_uri=(
                        matched_uri
                    ),

                    proposed_uri=(
                        final_uri
                    ),

                    create_new=(
                        matched_uri is None
                    ),
                )
            )

        # ====================================================
        # Facts
        # ====================================================

        for fact in candidate.facts:

            if not (
                self.validator
                .validate_value(
                    fact.value
                )
            ):
                proposal.warnings.append(
                    "Rejected empty fact: "
                    f"{fact.subject} "
                    f"{fact.predicate}"
                )

                continue

            if not (
                self.validator
                .validate_confidence(
                    fact.confidence
                )
            ):
                proposal.warnings.append(
                    "Invalid confidence for: "
                    f"{fact.subject} "
                    f"{fact.predicate}"
                )

                continue

            predicate_uri = (
                self.rdf_mapper
                .predicate_uri(
                    fact.predicate
                )
            )

            if predicate_uri is None:
                proposal.warnings.append(
                    "Unknown ontology predicate: "
                    f"{fact.predicate}"
                )

            datatype_uri = (
                self.rdf_mapper
                .datatype_for_value(
                    fact.value,
                    fact.datatype,
                )
            )

            subject_uri = (
                resource_map.get(
                    fact.subject,
                    fact.subject,
                )
            )

            proposal.facts.append(
                ProposedFact(
                    subject=(
                        subject_uri
                    ),

                    predicate=(
                        fact.predicate
                    ),

                    predicate_uri=(
                        predicate_uri
                    ),

                    value=(
                        fact.value
                    ),

                    unit=(
                        fact.unit
                    ),

                    datatype_uri=(
                        datatype_uri
                    ),

                    confidence=(
                        fact.confidence
                    ),
                )
            )

        # ====================================================
        # Relations
        # ====================================================

        for relation in (
            candidate.relations
        ):

            predicate_uri = (
                self.rdf_mapper
                .predicate_uri(
                    relation.predicate
                )
            )

            if predicate_uri is None:
                proposal.warnings.append(
                    "Unknown ontology relation: "
                    f"{relation.predicate}"
                )

            subject_uri = (
                resource_map.get(
                    relation.subject,
                    relation.subject,
                )
            )

            object_uri = (
                resource_map.get(
                    relation.object,
                    relation.object,
                )
            )

            proposal.relations.append(
                ProposedRelation(
                    subject=(
                        subject_uri
                    ),

                    predicate=(
                        relation.predicate
                    ),

                    predicate_uri=(
                        predicate_uri
                    ),

                    object=(
                        object_uri
                    ),

                    confidence=(
                        relation.confidence
                    ),
                )
            )

        # ====================================================
        # Safety decision
        # ====================================================

        has_unknown_classes = any(
            item.class_uri is None
            for item
            in proposal.entities
        )

        has_unknown_fact_predicates = any(
            item.predicate_uri is None
            for item
            in proposal.facts
        )

        has_unknown_relation_predicates = any(
            item.predicate_uri is None
            for item
            in proposal.relations
        )

        has_warnings = bool(
            proposal.warnings
        )

        has_content = bool(
            proposal.entities
            or
            proposal.facts
            or
            proposal.relations
        )

        ontology_valid = (
            not has_unknown_classes
            and
            not has_unknown_fact_predicates
            and
            not has_unknown_relation_predicates
        )

        proposal.safe_to_commit = (
            ontology_valid
            and
            not has_warnings
            and
            has_content
        )

        # Automatic commit remains OFF for now.
        proposal.requires_review = True

        return proposal
