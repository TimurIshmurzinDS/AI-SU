from datetime import date

from src.facts.corroboration import (
    FactCorroborator,
)
from src.facts.models import (
    CandidateFact,
    FactEvidenceRef,
)


def fact(
    *,
    method,
    entity=None,
    evidence_id,
    value=204,
):
    return CandidateFact(
        asset_id="a",
        domain=(
            "hydrology"
            if entity
            else "text"
        ),
        entity_raw=entity,
        entity_key=(
            entity.casefold()
            if entity
            else None
        ),
        parameter="water_level",
        value=value,
        unit="cm",
        observation_date=date(
            2026,
            8,
            21,
        ),
        region="Zhambyl",
        confidence=(
            0.97
            if entity
            else 0.70
        ),
        extraction_method=method,
        evidence=[
            FactEvidenceRef(
                evidence_id=(
                    evidence_id
                ),
                kind=(
                    "table_row"
                    if entity
                    else (
                        "reconstructed_text_block"
                    )
                ),
            )
        ],
    )


def test_unique_exact_match_corroborates_structured_fact():
    structured = fact(
        method=(
            "kazhydromet_table_evidence"
        ),
        entity="Station A",
        evidence_id="table1",
    )

    text = fact(
        method=(
            "reconstructed_text_regex"
        ),
        evidence_id="ocr1",
    )

    result, stats = (
        FactCorroborator()
        .corroborate(
            [
                structured,
                text,
            ]
        )
    )

    assert len(
        result
    ) == 1

    assert (
        stats[
            "corroborated_text_facts"
        ]
        == 1
    )

    assert len(
        result[0].evidence
    ) == 2

    assert (
        "CORROBORATED_BY_OCR_TEXT"
        in result[0]
        .quality_flags
    )


def test_ambiguous_same_value_is_not_attributed():
    first = fact(
        method=(
            "kazhydromet_table_evidence"
        ),
        entity="Station A",
        evidence_id="table1",
    )

    second = fact(
        method=(
            "kazhydromet_table_evidence"
        ),
        entity="Station B",
        evidence_id="table2",
    )

    text = fact(
        method=(
            "reconstructed_text_regex"
        ),
        evidence_id="ocr1",
    )

    result, stats = (
        FactCorroborator()
        .corroborate(
            [
                first,
                second,
                text,
            ]
        )
    )

    assert len(
        result
    ) == 3

    assert (
        stats[
            "corroborated_text_facts"
        ]
        == 0
    )

    assert (
        stats[
            "ambiguous_text_facts"
        ]
        == 1
    )
