from src.web_pipeline.candidate_builder import WebCandidateBuilder
from src.web_pipeline.canonical_builder import WebCanonicalBuilder
from src.web_pipeline.validator import WebCandidateValidator
from src.web_semantics.models import WebSemanticFact, WebSemanticPreview


def make_preview():
    return WebSemanticPreview(
        source_name="test",
        source_url="https://example.org",
        facts=[
            WebSemanticFact(
                subject_type="region",
                subject_name="Europe",
                parameter="hydropower_generation",
                value=680.0,
                unit="TWh",
                period_year=2024,
                confidence=0.99,
                source_text="Europe hydropower generation 680 TWh.",
            )
        ],
    )


def test_web_pipeline_ids_are_idempotent():
    builder = WebCandidateBuilder()

    first = builder.build(
        make_preview()
    )

    second = builder.build(
        make_preview()
    )

    assert (
        first[0].candidate_id
        == second[0].candidate_id
    )

    validator = WebCandidateValidator()

    first_validation = (
        validator.validate_many(first)
    )

    second_validation = (
        validator.validate_many(second)
    )

    canonical_builder = WebCanonicalBuilder()

    first_canonical = canonical_builder.build(
        first,
        first_validation,
    )

    second_canonical = canonical_builder.build(
        second,
        second_validation,
    )

    assert (
        first_canonical[0].canonical_fact_id
        == second_canonical[0].canonical_fact_id
    )
