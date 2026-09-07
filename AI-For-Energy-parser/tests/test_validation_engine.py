from datetime import date

from src.core.enums import (
    AssetFormat,
    SourceOrigin,
)
from src.extraction.models import (
    SourceLocator,
)
from src.facts.models import (
    CandidateFact,
    FactEvidenceRef,
)
from src.ingestion.models import (
    SourceAsset,
)
from src.validation.engine import (
    ValidationEngine,
)


def asset():
    return SourceAsset(
        asset_id="a",
        ingestion_id="i",
        source_origin=(
            SourceOrigin.AUTO_DOWNLOAD
        ),
        original_filename="x.pdf",
        source_name="test",
        publication_date=date(
            2026,
            8,
            21,
        ),
        region_hint="Zhambyl",
        detected_format=(
            AssetFormat.PDF
        ),
    )


def candidate(
    *,
    entity="Талас өз. — Жасөркен а.",
    parameter="water_level",
    value=117,
    unit="cm",
    flags=None,
    confidence=0.97,
    domain="hydrology",
    observation_date=date(
        2026,
        8,
        21,
    ),
):
    return CandidateFact(
        asset_id="a",
        domain=domain,
        entity_type=(
            "hydrological_station"
            if domain
            == "hydrology"
            else None
        ),
        entity_raw=entity,
        entity_key=(
            entity.casefold()
            if entity
            else None
        ),
        parameter=parameter,
        value=value,
        unit=unit,
        observation_date=(
            observation_date
        ),
        region="Zhambyl",
        confidence=confidence,
        extraction_method=(
            "kazhydromet_table_evidence"
        ),
        evidence=[
            FactEvidenceRef(
                evidence_id="e1",
                kind="table_row",
                locator=(
                    SourceLocator(
                        asset_id="a",
                        page=1,
                        row=2,
                    )
                ),
            )
        ],
        quality_flags=(
            flags or []
        ),
    )


def test_clean_hydrology_fact_is_validated():
    result = (
        ValidationEngine()
        .validate(
            candidate(),
            asset=asset(),
        )
    )

    assert (
        result.decision
        == "VALIDATED"
    )

    assert (
        result.normalized_unit
        == "cm"
    )


def test_wrong_unit_is_rejected():
    result = (
        ValidationEngine()
        .validate(
            candidate(
                parameter="discharge",
                value=22.5,
                unit="cm",
            ),
            asset=asset(),
        )
    )

    assert (
        result.decision
        == "REJECTED"
    )

    assert any(
        issue.code
        == "UNIT_MISMATCH"
        for issue
        in result.issues
    )


def test_negative_discharge_is_rejected():
    result = (
        ValidationEngine()
        .validate(
            candidate(
                parameter="discharge",
                value=-2.5,
                unit="m3/s",
            ),
            asset=asset(),
        )
    )

    assert (
        result.decision
        == "REJECTED"
    )


def test_corrupt_numeric_glyph_requires_review():
    result = (
        ValidationEngine()
        .validate(
            candidate(
                flags=[
                    "CORRUPT_NUMERIC_GLYPH"
                ]
            ),
            asset=asset(),
        )
    )

    assert (
        result.decision
        == "REVIEW"
    )

    assert any(
        issue.code
        == "NUMERIC_EVIDENCE_UNCERTAIN"
        for issue
        in result.issues
    )


def test_repaired_entity_does_not_inherit_stale_entity_corruption():
    item = candidate(
        flags=[
            "ENTITY_REPAIRED_FROM_OCR",
            "CORRUPT_ENTITY_NAME",
        ]
    )

    item.evidence.append(
        FactEvidenceRef(
            evidence_id="ocr1",
            kind="ocr_text_block",
        )
    )

    result = (
        ValidationEngine()
        .validate(
            item,
            asset=asset(),
        )
    )

    assert (
        result.decision
        == "VALIDATED"
    )

    assert (
        result.checks[
            "multi_evidence_support"
        ]
        is True
    )


def test_ambiguous_entity_requires_review():
    result = (
        ValidationEngine()
        .validate(
            candidate(
                flags=[
                    "AMBIGUOUS_ENTITY_REPAIR"
                ]
            ),
            asset=asset(),
        )
    )

    assert (
        result.decision
        == "REVIEW"
    )


def test_future_observation_requires_review():
    result = (
        ValidationEngine()
        .validate(
            candidate(
                observation_date=date(
                    2026,
                    8,
                    25,
                )
            ),
            asset=asset(),
        )
    )

    assert (
        result.decision
        == "REVIEW"
    )


def test_source_metadata_is_not_canonical_fact():
    result = (
        ValidationEngine()
        .validate(
            CandidateFact(
                asset_id="a",
                domain=(
                    "source_metadata"
                ),
                parameter=(
                    "source_name"
                ),
                value="example",
                value_text=(
                    "example"
                ),
                confidence=0.98,
                extraction_method=(
                    "metadata_field"
                ),
                evidence=[
                    FactEvidenceRef(
                        evidence_id="m1",
                        kind="metadata",
                    )
                ],
            ),
            asset=asset(),
        )
    )

    assert (
        result.decision
        == "REVIEW"
    )

    assert any(
        issue.code
        == "SOURCE_METADATA_NOT_CANONICAL_FACT"
        for issue
        in result.issues
    )
