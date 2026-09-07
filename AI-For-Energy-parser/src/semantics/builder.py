from __future__ import annotations

from collections import Counter
from typing import Iterable

from src.canonical.entity_registry import (
    EntityRegistry,
)
from src.canonical.relations import (
    CanonicalAssertion,
    CanonicalRelation,
)
from src.semantics.adapters.registry import (
    SemanticAdapterRegistry,
)
from src.semantics.ids import (
    assertion_id,
    relation_id,
)
from src.semantics.predicates import (
    LOCATED_AT,
    OBSERVES,
)
from src.semantics.store import (
    SemanticStore,
)
from src.semantics.human_hydro import (
    build_hpp_reservoir_relations,
    build_location_relations,
)
from src.semantics.observation_summary import (
    build_observation_summaries,
)


class SemanticBuilder:
    def __init__(
        self,
        *,
        entities: EntityRegistry | None = None,
        adapters: SemanticAdapterRegistry | None = None,
        store: SemanticStore | None = None,
    ):
        self.entities = (
            entities
            or EntityRegistry()
        )

        self.adapters = (
            adapters
            or SemanticAdapterRegistry()
        )

        self.store = (
            store
            or SemanticStore()
        )

    def build_source(
        self,
        source_name: str,
    ) -> dict:
        adapter = (
            self.adapters
            .for_source(
                source_name
            )
        )

        if adapter is None:
            raise RuntimeError(
                "No semantic adapter registered for "
                f"source: {source_name}"
            )

        existing_relations = {
            relation.relation_id:
            relation
            for relation
            in self.store
            .load_relations()
        }

        existing_assertions = {
            assertion.assertion_id:
            assertion
            for assertion
            in self.store
            .load_assertions()
        }

        stats = Counter()

        source_key = (
            str(source_name)
            .strip()
            .casefold()
        )

        # Snapshot because get_or_create() may add semantic child entities.
        candidates = list(
            self.entities.all()
        )

        for station in candidates:
            if (
                station.entity_type
                != "hydrological_station"
            ):
                continue

            source_refs = [
                ref
                for ref
                in station.source_refs
                if (
                    str(
                        ref.source_name
                        or ""
                    )
                    .strip()
                    .casefold()
                    == source_key
                )
            ]

            if not source_refs:
                continue

            stats[
                "station_entities_seen"
            ] += 1

            decomposition = (
                adapter.decompose_entity(
                    canonical_name=(
                        station
                        .canonical_name
                    ),
                    entity_type=(
                        station
                        .entity_type
                    ),
                    region=(
                        station.region
                    ),
                )
            )

            if not decomposition.matched:
                stats[
                    "station_entities_unmatched"
                ] += 1
                continue

            stats[
                "station_entities_decomposed"
            ] += 1

            if (
                decomposition
                .unresolved_location_descriptor
            ):
                stats[
                    "unresolved_location_descriptors"
                ] += 1

            water_body = (
                decomposition
                .water_body
            )

            if water_body is None:
                stats[
                    "missing_water_body"
                ] += 1
                continue

            for ref in source_refs:
                water_entity, created = (
                    self.entities
                    .get_or_create(
                        raw_name=(
                            water_body.raw_text
                        ),
                        identity_name=(
                            water_body
                            .canonical_name
                        ),
                        metadata_updates={
                            "semantic_origin":
                            "decomposed_from_station_name",

                            "semantic_role":
                            water_body.role,

                            **water_body.metadata,
                        },
                        entity_type=(
                            water_body
                            .entity_type
                        ),
                        region=(
                            station.region
                        ),
                        asset_id=(
                            ref.asset_id
                        ),
                        source_name=(
                            ref.source_name
                        ),
                        evidence_ids=(
                            ref.evidence_ids
                        ),
                    )
                )

                stats[
                    (
                        "semantic_entities_created"
                        if created
                        else
                        "semantic_entities_reused"
                    )
                ] += 1

                self._upsert_relation_and_assertion(
                    relations=(
                        existing_relations
                    ),
                    assertions=(
                        existing_assertions
                    ),
                    subject_entity_id=(
                        station.entity_id
                    ),
                    predicate=OBSERVES,
                    object_entity_id=(
                        water_entity
                        .entity_id
                    ),
                    asset_id=(
                        ref.asset_id
                    ),
                    source_name=(
                        ref.source_name
                    ),
                    evidence_ids=(
                        ref.evidence_ids
                    ),
                    confidence=(
                        water_body
                        .confidence
                    ),
                    extraction_method=(
                        decomposition
                        .extraction_method
                    ),
                    source_text=(
                        decomposition
                        .source_text
                    ),
                    metadata={
                        "subject_entity_type":
                        station.entity_type,

                        "object_entity_type":
                        water_entity
                        .entity_type,

                        "unresolved_location_descriptor":
                        decomposition
                        .unresolved_location_descriptor,
                    },
                )

                stats[
                    "observes_assertions_processed"
                ] += 1

                place = (
                    decomposition.place
                )

                if place is not None:
                    place_entity, place_created = (
                        self.entities
                        .get_or_create(
                            raw_name=(
                                place.raw_text
                            ),
                            identity_name=(
                                place
                                .canonical_name
                            ),
                            metadata_updates={
                                "semantic_origin":
                                "decomposed_from_station_name",

                                "semantic_role":
                                place.role,

                                **place.metadata,
                            },
                            entity_type=(
                                place
                                .entity_type
                            ),
                            region=(
                                station.region
                            ),
                            asset_id=(
                                ref.asset_id
                            ),
                            source_name=(
                                ref.source_name
                            ),
                            evidence_ids=(
                                ref.evidence_ids
                            ),
                        )
                    )

                    stats[
                        (
                            "semantic_entities_created"
                            if place_created
                            else
                            "semantic_entities_reused"
                        )
                    ] += 1

                    self._upsert_relation_and_assertion(
                        relations=(
                            existing_relations
                        ),
                        assertions=(
                            existing_assertions
                        ),
                        subject_entity_id=(
                            station.entity_id
                        ),
                        predicate=(
                            LOCATED_AT
                        ),
                        object_entity_id=(
                            place_entity
                            .entity_id
                        ),
                        asset_id=(
                            ref.asset_id
                        ),
                        source_name=(
                            ref.source_name
                        ),
                        evidence_ids=(
                            ref.evidence_ids
                        ),
                        confidence=(
                            place.confidence
                        ),
                        extraction_method=(
                            decomposition
                            .extraction_method
                        ),
                        source_text=(
                            decomposition
                            .source_text
                        ),
                        metadata={
                            "subject_entity_type":
                            station.entity_type,

                            "object_entity_type":
                            place_entity
                            .entity_type,
                        },
                    )

                    stats[
                        "located_at_assertions_processed"
                    ] += 1

        human_relations_created = (
            build_hpp_reservoir_relations(
                entities=self.entities.all(),
                relations=existing_relations,
            )
        )
        stats[
            "human_hydro_relations_created"
        ] += human_relations_created

        location_relations_created = (
            build_location_relations(
                registry=self.entities,
                relations=existing_relations,
            )
        )
        stats[
            "location_relations_created"
        ] += location_relations_created

        summary_stats = (
            build_observation_summaries(
                registry=self.entities,
                relations=existing_relations,
            )
        )

        for key, value in (
            summary_stats.items()
        ):
            stats[key] += value

        self.entities.save()

        relations = list(
            existing_relations
            .values()
        )

        assertions = list(
            existing_assertions
            .values()
        )

        manifest = self.store.save(
            relations=relations,
            assertions=assertions,
            stats=dict(
                stats
            ),
        )

        return {
            **dict(
                stats
            ),
            "relations_total":
            len(
                relations
            ),
            "assertions_total":
            len(
                assertions
            ),
            "manifest":
            manifest,
        }

    def _upsert_relation_and_assertion(
        self,
        *,
        relations: dict[
            str,
            CanonicalRelation,
        ],
        assertions: dict[
            str,
            CanonicalAssertion,
        ],
        subject_entity_id: str,
        predicate: str,
        object_entity_id: str,
        asset_id: str,
        source_name: str | None,
        evidence_ids: Iterable[str],
        confidence: float,
        extraction_method: str,
        source_text: str,
        metadata: dict,
    ):
        relation_id_value = relation_id(
            subject_entity_id=(
                subject_entity_id
            ),
            predicate=predicate,
            object_entity_id=(
                object_entity_id
            ),
        )

        if (
            relation_id_value
            not in relations
        ):
            relations[
                relation_id_value
            ] = CanonicalRelation(
                relation_id=(
                    relation_id_value
                ),
                subject_entity_id=(
                    subject_entity_id
                ),
                predicate=predicate,
                object_entity_id=(
                    object_entity_id
                ),
                status="ACTIVE",
                metadata={
                    "semantic_family":
                    "hydrology_topology",
                },
            )

        assertion_id_value = assertion_id(
            relation_id_value=(
                relation_id_value
            ),
            asset_id=asset_id,
            source_name=source_name,
        )

        evidence_ids = sorted(
            set(
                evidence_ids
            )
        )

        existing = assertions.get(
            assertion_id_value
        )

        if existing is None:
            assertions[
                assertion_id_value
            ] = CanonicalAssertion(
                assertion_id=(
                    assertion_id_value
                ),
                relation_id=(
                    relation_id_value
                ),
                asset_id=asset_id,
                source_name=source_name,
                evidence_ids=(
                    evidence_ids
                ),
                confidence=(
                    confidence
                ),
                extraction_method=(
                    extraction_method
                ),
                source_text=(
                    source_text
                ),
                metadata=metadata,
            )

            return

        existing.evidence_ids = sorted(
            set(
                existing.evidence_ids
                + evidence_ids
            )
        )

        existing.confidence = max(
            existing.confidence,
            confidence,
        )

        existing.metadata.update(
            metadata
        )
