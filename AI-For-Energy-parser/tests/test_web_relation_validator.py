from src.web_relations.models import (
    RelationCandidate,
    RelationEvidence,
)
from src.web_relations.validator import (
    WebRelationValidator,
)


def make_candidate(
    evidence_text: str,
):
    return RelationCandidate(
        relation_candidate_id="r1",
        subject_entity_id="e1",
        subject_name="Global Hydropower Tracker",
        subject_type="dataset",
        predicate="DESCRIBES",
        object_entity_id="e2",
        object_name="Global hydropower sector",
        object_type="global_hydropower_sector",
        evidence=RelationEvidence(
            source_name="gem-hydropower",
            source_url="https://example.org",
            evidence_text=evidence_text,
        ),
        confidence=0.9,
        metadata={
            "required_evidence_terms":
            [
                "hydropower",
            ],
        },
    )


def test_relation_validates_when_evidence_present():
    candidate = make_candidate(
        "The Global Hydropower Tracker covers hydropower projects."
    )

    validated = (
        WebRelationValidator()
        .validate(
            candidate
        )
    )

    assert (
        validated.status
        == "VALIDATED"
    )


def test_relation_goes_to_review_without_required_evidence():
    candidate = make_candidate(
        "Dataset information."
    )

    validated = (
        WebRelationValidator()
        .validate(
            candidate
        )
    )

    assert (
        validated.status
        == "REVIEW"
    )
