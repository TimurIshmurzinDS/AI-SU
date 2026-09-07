from datetime import date
from pathlib import Path

from src.canonical.builder import CanonicalBuilder
from src.canonical.entity_registry import EntityRegistry
from src.core.enums import AssetFormat, SourceOrigin
from src.facts.models import CandidateFact, FactEvidenceRef
from src.ingestion.models import SourceAsset
from src.validation.models import ValidatedFact


def asset():
    return SourceAsset(
        asset_id="a",
        ingestion_id="i",
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        original_filename="x.pdf",
        source_name="kazhydromet",
        publication_date=date(2026, 8, 21),
        region_hint="Zhambyl",
        detected_format=AssetFormat.PDF,
    )


def validated_fact(
    *,
    decision="VALIDATED",
    parameter="water_level",
):
    candidate = CandidateFact(
        asset_id="a",
        domain="hydrology",
        entity_type="hydrological_station",
        entity_raw="Талас өз. — Жасөркен а.",
        entity_key="талас өз. — жасөркен а.",
        parameter=parameter,
        value=117,
        unit="cm",
        observation_date=date(2026, 8, 21),
        region="Zhambyl",
        confidence=0.97,
        extraction_method="kazhydromet_table_evidence",
        evidence=[
            FactEvidenceRef(
                evidence_id="e1",
                kind="table_row",
            )
        ],
    )

    return ValidatedFact(
        candidate=candidate,
        decision=decision,
        validation_score=0.98,
        normalized_value=117,
        normalized_unit="cm",
    )


def test_only_validated_mapped_facts_enter_canonical(tmp_path: Path):
    builder = CanonicalBuilder(
        EntityRegistry(
            tmp_path / "entities.jsonl"
        )
    )

    facts, stats = builder.build(
        asset=asset(),
        validated_items=[
            validated_fact(),
            validated_fact(decision="REVIEW"),
            validated_fact(
                parameter="unknown_parameter"
            ),
        ],
    )

    assert len(facts) == 1
    assert facts[0].parameter == "water_level"
    assert stats["skipped"]["not_validated"] == 1
    assert stats["skipped"]["unmapped_parameter"] == 1
