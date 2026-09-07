from src.web_relations.canonical_bridge import (
    CanonicalRelationAssertionStore,
    WebCanonicalRelationBridge,
)
from src.web_relations.models import (
    RelationCandidate,
    RelationEvidence,
)


def make_candidate(
    status="VALIDATED",
):
    return RelationCandidate(
        relation_candidate_id="rc-test",
        subject_entity_id="e1",
        subject_name="Dataset",
        subject_type="dataset",
        predicate="DESCRIBES",
        object_entity_id="e2",
        object_name="Sector",
        object_type="global_hydropower_sector",
        evidence=RelationEvidence(
            source_name="gem-hydropower",
            source_url="https://example.org",
            evidence_text="Hydropower evidence.",
        ),
        confidence=0.9,
        status=status,
    )


def test_store_is_idempotent(tmp_path):
    store = CanonicalRelationAssertionStore(
        relations_path=tmp_path / "relations.jsonl",
        assertions_path=tmp_path / "assertions.jsonl",
    )

    bridge = WebCanonicalRelationBridge(
        store=store
    )

    first = bridge.apply(
        candidates=[
            make_candidate()
        ],
        apply=True,
    )

    second = bridge.apply(
        candidates=[
            make_candidate()
        ],
        apply=True,
    )

    assert (
        first[
            "summary"
        ][
            "relations_inserted"
        ]
        == 1
    )

    assert (
        first[
            "summary"
        ][
            "assertions_inserted"
        ]
        == 1
    )

    assert (
        second[
            "summary"
        ][
            "relations_inserted"
        ]
        == 0
    )

    assert (
        second[
            "summary"
        ][
            "relations_reused"
        ]
        == 1
    )

    assert (
        second[
            "summary"
        ][
            "assertions_inserted"
        ]
        == 0
    )

    assert (
        second[
            "summary"
        ][
            "assertions_reused"
        ]
        == 1
    )


def test_review_candidate_is_not_canonicalized(tmp_path):
    store = CanonicalRelationAssertionStore(
        relations_path=tmp_path / "relations.jsonl",
        assertions_path=tmp_path / "assertions.jsonl",
    )

    bridge = WebCanonicalRelationBridge(
        store=store
    )

    result = bridge.apply(
        candidates=[
            make_candidate(
                status="REVIEW"
            )
        ],
        apply=False,
    )

    assert (
        result[
            "summary"
        ][
            "eligible"
        ]
        == 0
    )

    assert (
        result[
            "summary"
        ][
            "review_skipped"
        ]
        == 1
    )
