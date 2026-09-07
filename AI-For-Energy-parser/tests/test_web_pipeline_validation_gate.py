from src.web_pipeline.canonical_builder import WebCanonicalBuilder
from src.web_pipeline.models import (
    WebPipelineCandidate,
    WebValidationResult,
)


def make_candidate():
    return WebPipelineCandidate(
        candidate_id="c1",
        source_name="test",
        source_url="https://example.org",
        subject_type="region",
        subject_name="Europe",
        parameter="hydropower_generation",
        value=680.0,
        unit="TWh",
        period_year=2024,
        confidence=0.99,
        evidence_text="Europe generated 680 TWh.",
    )


def test_review_does_not_enter_canonical():
    result = (
        WebCanonicalBuilder()
        .build(
            [make_candidate()],
            [
                WebValidationResult(
                    candidate_id="c1",
                    decision="REVIEW",
                )
            ],
        )
    )

    assert result == []


def test_rejected_does_not_enter_canonical():
    result = (
        WebCanonicalBuilder()
        .build(
            [make_candidate()],
            [
                WebValidationResult(
                    candidate_id="c1",
                    decision="REJECTED",
                )
            ],
        )
    )

    assert result == []
