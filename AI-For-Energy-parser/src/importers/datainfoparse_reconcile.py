from __future__ import annotations

from src.canonical.relations import CanonicalAssertion
from src.importers.datainfoparse_ids import stable_assertion_id
from src.semantics.store import SemanticStore

TARGET_METHOD = "deterministic_tabular_datainfoparse_v14_5j"


def _dump(model) -> dict:
    if hasattr(model, "model_dump"):
        return model.model_dump(mode="json")
    return model.dict()


def reconcile_assertions() -> dict:
    """
    Collapse repeated V14.5J assertions to one stable relation+source assertion.
    Non-DataInfoParse assertions are left untouched.
    """
    store = SemanticStore()
    relations = store.load_relations()
    assertions = store.load_assertions()

    before = len(assertions)
    normalized: dict[str, CanonicalAssertion] = {}
    datainfoparse_seen = 0

    for assertion in assertions:
        if assertion.extraction_method != TARGET_METHOD:
            normalized[assertion.assertion_id] = assertion
            continue

        datainfoparse_seen += 1
        aid = stable_assertion_id(
            assertion.relation_id,
            assertion.source_name or "datainfoparse",
        )

        payload = _dump(assertion)
        payload["assertion_id"] = aid
        candidate = CanonicalAssertion(**payload)

        current = normalized.get(aid)
        if current is None:
            normalized[aid] = candidate
            continue

        current_score = (
            len(current.source_text or "")
            + len(current.evidence_ids or []) * 100
            + len(current.metadata or {}) * 10
        )
        candidate_score = (
            len(candidate.source_text or "")
            + len(candidate.evidence_ids or []) * 100
            + len(candidate.metadata or {}) * 10
        )
        if candidate_score > current_score:
            normalized[aid] = candidate

    after = len(normalized)

    store.save(
        relations=relations,
        assertions=list(normalized.values()),
        stats={
            "operation": "datainfoparse_assertion_reconcile_v14_5k",
            "assertions_before": before,
            "assertions_after": after,
            "datainfoparse_assertions_seen": datainfoparse_seen,
            "removed_duplicates": before - after,
        },
    )

    return {
        "assertions_before": before,
        "assertions_after": after,
        "datainfoparse_assertions_seen": datainfoparse_seen,
        "removed_duplicates": before - after,
    }


def main() -> None:
    result = reconcile_assertions()
    print("DataInfoParse assertion reconciliation")
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
