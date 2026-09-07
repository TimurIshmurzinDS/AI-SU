from datetime import date

from src.web_pipeline.candidate_builder import WebCandidateBuilder
from src.web_semantics.models import WebSemanticFact, WebSemanticPreview


def test_comparator_and_date_precision_are_preserved():
    preview = WebSemanticPreview(
        source_name="gem-hydropower",
        source_url="https://example.org",
        facts=[
            WebSemanticFact(
                subject_type="dataset",
                subject_name="Global Hydropower Tracker",
                parameter="dataset_release_date",
                value_text="2026-03",
                observed_date=date(
                    2026,
                    3,
                    1,
                ),
                comparator="month_precision",
                confidence=0.99,
                source_text="Most recent release March 2026.",
                metadata={
                    "date_precision": "month",
                },
            )
        ],
    )

    candidate = (
        WebCandidateBuilder()
        .build(preview)[0]
    )

    assert (
        candidate.comparator
        == "month_precision"
    )

    assert (
        candidate.observed_date
        == date(
            2026,
            3,
            1,
        )
    )

    assert (
        candidate.metadata[
            "date_precision"
        ]
        == "month"
    )
