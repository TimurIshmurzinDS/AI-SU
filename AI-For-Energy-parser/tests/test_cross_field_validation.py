from datetime import date

from src.facts.models import (
    CandidateFact,
    FactEvidenceRef,
)
from src.validation.cross_field import (
    CrossFieldValidator,
)
from src.validation.models import (
    ValidatedFact,
)


def item(
    parameter,
    value,
):
    fact = CandidateFact(
        asset_id="a",
        domain="reservoir",
        entity_raw="Reservoir A",
        entity_key="reservoir a",
        parameter=parameter,
        value=value,
        unit=(
            "million_m3"
            if "volume"
            in parameter
            else "m"
        ),
        observation_date=date(
            2026,
            8,
            21,
        ),
        region="Zhambyl",
        confidence=0.97,
        extraction_method=(
            "kazhydromet_table_evidence"
        ),
        evidence=[
            FactEvidenceRef(
                evidence_id=(
                    parameter
                ),
                kind="table_row",
            )
        ],
    )

    return ValidatedFact(
        candidate=fact,
        decision="VALIDATED",
        validation_score=0.95,
        normalized_value=value,
        normalized_unit=(
            fact.unit
        ),
    )


def test_reservoir_cross_field_anomaly_goes_to_review():
    normal = item(
        "normal_volume",
        100,
    )

    actual = item(
        "actual_volume",
        170,
    )

    results = (
        CrossFieldValidator()
        .apply(
            [
                normal,
                actual,
            ]
        )
    )

    assert (
        results[1].decision
        == "REVIEW"
    )

    assert any(
        issue.code
        == "ACTUAL_VOLUME_FAR_ABOVE_NORMAL"
        for issue
        in results[1]
        .issues
    )
