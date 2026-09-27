from __future__ import annotations

import json
import uuid
from collections import Counter

from src.canonical.entity_registry import EntityRegistry
from src.canonical.models import CanonicalFact, CanonicalFactSource
from src.canonical.name_cleanup import EntityNameCleaner
from src.canonical.schema import (
    CANONICAL_PARAMETERS,
    DEFAULT_ENTITY_TYPES,
)
from src.ingestion.models import SourceAsset
from src.validation.models import ValidatedFact
from src.canonical.kazhydromet_entity_aliases import kazhydromet_entity_identity

FACT_NAMESPACE = uuid.UUID("b56638c4-e99f-4589-97b4-e8b5ddc369fa")


def _stable_json(value) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
        separators=(",", ":"),
    )


def _fact_identity(
    *,
    entity_id: str,
    domain: str,
    parameter: str,
    value,
    unit: str | None,
    observation_date,
    region: str | None,
) -> tuple[str, str]:
    fact_key = "|".join([
        entity_id,
        domain,
        parameter,
        _stable_json(value),
        unit or "",
        str(observation_date or ""),
        region or "",
    ])

    fact_id = "cf_" + uuid.uuid5(
        FACT_NAMESPACE,
        fact_key,
    ).hex

    return fact_key, fact_id


class CanonicalBuilder:
    def __init__(
        self,
        registry: EntityRegistry | None = None,
    ):
        self.registry = registry or EntityRegistry()
        self.name_cleaner = EntityNameCleaner()

    def build(
        self,
        *,
        asset: SourceAsset,
        validated_items: list[ValidatedFact],
        persist_registry: bool = True,
    ) -> tuple[list[CanonicalFact], dict]:
        facts = []
        skipped = Counter()
        created_entities = 0
        reused_entities = 0

        for item in validated_items:
            if item.decision != "VALIDATED":
                skipped["not_validated"] += 1
                continue

            candidate = item.candidate

            schema = CANONICAL_PARAMETERS.get(
                (
                    candidate.domain,
                    candidate.parameter,
                )
            )

            if schema is None:
                skipped["unmapped_parameter"] += 1
                continue

            if not candidate.entity_raw:
                skipped["missing_entity"] += 1
                continue

            entity_type = (
                candidate.entity_type
                or DEFAULT_ENTITY_TYPES.get(candidate.domain)
            )

            if not entity_type:
                skipped["missing_entity_type"] += 1
                continue

            evidence_ids = [
                evidence.evidence_id
                for evidence in candidate.evidence
            ]

            cleaned = self.name_cleaner.clean(
                source_name=asset.source_name,
                raw_name=candidate.entity_raw,
            )

            identity_name = kazhydromet_entity_identity(
                source_name=asset.source_name,
                entity_type=entity_type,
                name=cleaned.canonical_name,
            )

            entity, created = self.registry.get_or_create(
                raw_name=candidate.entity_raw,
                identity_name=identity_name,
                metadata_updates=(
                    {
                        "source_name_annotations":
                            cleaned.annotations
                    }
                    if cleaned.annotations
                    else None
                ),
                entity_type=entity_type,
                region=candidate.region,
                asset_id=asset.asset_id,
                source_name=asset.source_name,
                evidence_ids=evidence_ids,
            )

            if created:
                created_entities += 1
            else:
                reused_entities += 1

            canonical_unit = (
                item.normalized_unit
                or schema.unit
            )

            fact_key, fact_id = _fact_identity(
                entity_id=entity.entity_id,
                domain=schema.domain,
                parameter=schema.parameter,
                value=item.normalized_value,
                unit=canonical_unit,
                observation_date=candidate.observation_date,
                region=candidate.region,
            )

            facts.append(
                CanonicalFact(
                    canonical_fact_id=fact_id,
                    fact_key=fact_key,
                    entity_id=entity.entity_id,
                    entity_type=entity.entity_type,
                    domain=schema.domain,
                    parameter=schema.parameter,
                    value=item.normalized_value,
                    unit=canonical_unit,
                    observation_date=candidate.observation_date,
                    region=candidate.region,
                    sources=[
                        CanonicalFactSource(
                            asset_id=asset.asset_id,
                            source_name=asset.source_name,
                            evidence_ids=sorted(set(evidence_ids)),
                            validation_score=item.validation_score,
                        )
                    ],
                    metadata={
                        "candidate_fact_id": candidate.fact_id,
                        "candidate_extraction_method":
                            candidate.extraction_method,
                        "candidate_quality_flags":
                            list(candidate.quality_flags),
                        "source_entity_raw":
                            candidate.entity_raw,
                        "entity_name_annotations":
                            cleaned.annotations,
                    },
                )
            )

        unique = {}

        for fact in facts:
            if fact.fact_key not in unique:
                unique[fact.fact_key] = fact

        facts = list(unique.values())
        if persist_registry:
            self.registry.save()

        stats = {
            "validated_input": sum(
                item.decision == "VALIDATED"
                for item in validated_items
            ),
            "canonical_facts": len(facts),
            "created_entities": created_entities,
            "reused_entities": reused_entities,
            "skipped": dict(skipped),
        }

        return facts, stats
