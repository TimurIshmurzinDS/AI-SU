from __future__ import annotations

import hashlib
import json
from datetime import date, datetime

from backend.graph.ontology import (
    RDF,
    RDFS,
    XSD,
    AE,
)

from backend.ingestion.semantic.schemas import (
    KnowledgeKind,
)

from backend.ingestion.semantic.graph_proposal import (
    GraphChangeProposal,
    RDFLiteral,
    RDFTripleProposal,
)

from backend.ingestion.semantic.resolved_knowledge import (
    ResolvedKnowledgeBatch,
)


RDF_TYPE = RDF + "type"
RDFS_LABEL = RDFS + "label"


class GraphChangeProposalBuilder:
    """
    Converts resolved semantic knowledge into RDF-ready
    triple proposals.

    Important:
    temporal states are modeled as separate resources,
    so historical values never overwrite one another.
    """

    @staticmethod

    @staticmethod
    def _json_safe(value):
        """
        Convert pandas/numpy/datetime values to deterministic
        JSON-serializable primitives.

        This method is intentionally generic because ingestion
        may receive values from pandas, Excel, CSV, DB rows, etc.
        """

        if value is None:
            return None

        # Native datetime/date
        if isinstance(value, (datetime, date)):
            return value.isoformat()

        # pandas.Timestamp and similar objects
        isoformat = getattr(
            value,
            "isoformat",
            None,
        )

        if callable(isoformat):
            try:
                return isoformat()
            except Exception:
                pass

        # numpy scalar types
        item = getattr(
            value,
            "item",
            None,
        )

        if callable(item):
            try:
                scalar = item()

                if scalar is not value:
                    return GraphChangeProposalBuilder._json_safe(
                        scalar
                    )
            except Exception:
                pass

        # Handle NaN / NaT-like values
        try:
            if value != value:
                return None
        except Exception:
            pass

        if isinstance(
            value,
            (str, int, float, bool),
        ):
            return value

        # Last deterministic fallback.
        return str(value)

    @staticmethod
    def _state_uri(
        *,
        subject_uri: str,
        predicate_uri: str,
        value,
        observed_at,
    ) -> str:

        payload = json.dumps(
            {
                "subject": GraphChangeProposalBuilder._json_safe(subject_uri),
                "predicate": GraphChangeProposalBuilder._json_safe(predicate_uri),
                "value": GraphChangeProposalBuilder._json_safe(value),
                "observed_at": GraphChangeProposalBuilder._json_safe(observed_at),
            },
            default=str,
            ensure_ascii=False,
            sort_keys=True,
        )

        digest = hashlib.sha256(
            payload.encode("utf-8")
        ).hexdigest()[:20]

        return (
            "http://ai-energy.kz/resource/"
            f"temporal-state/{digest}"
        )

    @staticmethod
    def _literal_datatype(
        datatype_uri: str | None,
        value,
    ) -> str | None:

        if datatype_uri:
            return datatype_uri

        if isinstance(value, int):
            return XSD + "integer"

        if isinstance(value, float):
            return XSD + "double"

        if isinstance(value, bool):
            return XSD + "boolean"

        return None

    def build(
        self,
        batch: ResolvedKnowledgeBatch,
    ) -> GraphChangeProposal:

        proposal = GraphChangeProposal(
            source_filename=batch.source_filename,
            sheet_name=batch.sheet_name,
            warnings=list(batch.warnings),
        )

        # ====================================================
        # Entities
        # ====================================================

        for entity in batch.entities:

            if entity.existing:
                proposal.existing_entities.append(
                    entity.uri
                )
                continue

            proposal.new_entities.append(
                entity.uri
            )

            if entity.class_uri:
                proposal.triples.append(
                    RDFTripleProposal(
                        subject=entity.uri,
                        predicate=RDF_TYPE,
                        object_uri=entity.class_uri,
                        provenance={
                            "kind": "entity_type",
                        },
                    )
                )

            if entity.label:
                proposal.triples.append(
                    RDFTripleProposal(
                        subject=entity.uri,
                        predicate=RDFS_LABEL,
                        object_literal=RDFLiteral(
                            value=entity.label,
                        ),
                        provenance={
                            "kind": "entity_label",
                        },
                    )
                )

        # ====================================================
        # Facts
        # ====================================================

        for fact in batch.facts:

            if not fact.predicate_uri:
                proposal.warnings.append(
                    f"Skipping fact with unknown predicate: "
                    f"{fact.predicate}"
                )
                continue

            # ------------------------------------------------
            # Static facts
            # ------------------------------------------------

            if (
                fact.knowledge_kind
                == KnowledgeKind.STATIC_FACT
            ):

                proposal.triples.append(
                    RDFTripleProposal(
                        subject=fact.subject_uri,
                        predicate=fact.predicate_uri,
                        object_literal=RDFLiteral(
                            value=fact.value,
                            datatype_uri=(
                                self._literal_datatype(
                                    fact.datatype_uri,
                                    fact.value,
                                )
                            ),
                        ),
                        source_row=fact.source_row,
                        source_column=fact.source_column,
                        provenance={
                            "knowledge_kind":
                                fact.knowledge_kind.value,
                            "unit":
                                fact.unit,
                        },
                    )
                )

                continue

            # ------------------------------------------------
            # Temporal states
            # ------------------------------------------------

            if (
                fact.knowledge_kind
                == KnowledgeKind.TEMPORAL_STATE
            ):

                state_uri = self._state_uri(
                    subject_uri=fact.subject_uri,
                    predicate_uri=fact.predicate_uri,
                    value=fact.value,
                    observed_at=fact.observed_at,
                )

                proposal.new_entities.append(
                    state_uri
                )

                # state a TemporalState
                proposal.triples.append(
                    RDFTripleProposal(
                        subject=state_uri,
                        predicate=RDF_TYPE,
                        object_uri=(
                            AE + "TemporalState"
                        ),
                        source_row=fact.source_row,
                        source_column=fact.source_column,
                        provenance={
                            "knowledge_kind":
                                fact.knowledge_kind.value,
                        },
                    )
                )

                # stateOf -> entity
                proposal.triples.append(
                    RDFTripleProposal(
                        subject=state_uri,
                        predicate=AE + "stateOf",
                        object_uri=fact.subject_uri,
                        source_row=fact.source_row,
                        source_column=fact.source_column,
                    )
                )

                # stateProperty -> predicate URI
                proposal.triples.append(
                    RDFTripleProposal(
                        subject=state_uri,
                        predicate=AE + "stateProperty",
                        object_uri=fact.predicate_uri,
                        source_row=fact.source_row,
                        source_column=fact.source_column,
                    )
                )

                # value
                proposal.triples.append(
                    RDFTripleProposal(
                        subject=state_uri,
                        predicate=AE + "stateValue",
                        object_literal=RDFLiteral(
                            value=fact.value,
                            datatype_uri=(
                                self._literal_datatype(
                                    fact.datatype_uri,
                                    fact.value,
                                )
                            ),
                        ),
                        source_row=fact.source_row,
                        source_column=fact.source_column,
                        provenance={
                            "unit": fact.unit,
                        },
                    )
                )

                # time
                if fact.observed_at is not None:
                    proposal.triples.append(
                        RDFTripleProposal(
                            subject=state_uri,
                            predicate=AE + "validAt",
                            object_literal=RDFLiteral(
                                value=str(
                                    fact.observed_at
                                ),
                                datatype_uri=(
                                    XSD + "date"
                                ),
                            ),
                            source_row=fact.source_row,
                            source_column=fact.source_column,
                        )
                    )

                # unit
                if fact.unit:
                    proposal.triples.append(
                        RDFTripleProposal(
                            subject=state_uri,
                            predicate=AE + "unit",
                            object_literal=RDFLiteral(
                                value=fact.unit,
                            ),
                            source_row=fact.source_row,
                            source_column=fact.source_column,
                        )
                    )

                continue

            # ------------------------------------------------
            # Other temporal knowledge
            #
            # We keep them for later specialized models.
            # ------------------------------------------------

            proposal.warnings.append(
                f"Knowledge kind "
                f"'{fact.knowledge_kind.value}' for "
                f"'{fact.predicate}' is not yet emitted "
                f"by GraphChangeProposalBuilder."
            )

        # ====================================================
        # Relations
        # ====================================================

        for relation in batch.relations:

            if not relation.predicate_uri:
                proposal.warnings.append(
                    f"Skipping relation with unknown "
                    f"predicate: {relation.predicate}"
                )
                continue

            proposal.triples.append(
                RDFTripleProposal(
                    subject=relation.subject_uri,
                    predicate=relation.predicate_uri,
                    object_uri=relation.object_uri,
                    source_row=relation.source_row,
                    source_column=relation.source_column,
                    provenance={
                        "knowledge_kind": "relation",
                    },
                )
            )

        # Remove duplicate URI lists
        proposal.new_entities = list(
            dict.fromkeys(
                proposal.new_entities
            )
        )

        proposal.existing_entities = list(
            dict.fromkeys(
                proposal.existing_entities
            )
        )

        return proposal
