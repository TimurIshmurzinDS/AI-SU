from research.dataset_builder import build_examples, validate_examples
from research.reasoning_eval import build_cases, score_case
from research.system_bench import CATEGORIES, build_tasks
from research.sft_dataset import _split
from research.baseline_eval import _ordinary_retrieval, _structured_retrieval
from research.evaluation import bound_evidence, score_prediction


def _snapshot():
    return {
        "snapshot_id": "research-v0.1-test",
        "source_registry": [
            {"source_id": "a", "status": "READY", "asset_count": 2},
            {"source_id": "nisvr", "status": "EXCLUDED", "asset_count": 0},
        ],
        "stores": {"dwh": {"status": "ok"}, "eo_catalog": {"scenes": 0}},
    }


def test_system_bench_is_deterministic_and_snapshot_bound():
    first = build_tasks(_snapshot())
    second = build_tasks(_snapshot())
    assert first == second
    assert all(item["snapshot_id"] == "research-v0.1-test" for item in first)
    assert {item["category"] for item in first} == set(CATEGORIES)


def test_dataset_has_structured_trace_without_hidden_reasoning():
    examples = build_examples(build_tasks(_snapshot()))
    assert validate_examples(examples) == []
    assert all("chain_of_thought" not in item for item in examples)
    assert all(item["split_group"] for item in examples)


def test_reasoning_eval_rewards_abstention_contract():
    case = next(
        item for item in build_cases(build_tasks(_snapshot()))
        if item["expected_decision"] == "INSUFFICIENT"
    )
    score = score_case(case, {"decision": "INSUFFICIENT", "tools": [], "unsupported_claims": []})
    assert score["checks"]["sufficiency"] is True
    assert score["checks"]["abstention"] is True


def test_sft_split_is_deterministic_and_entity_grouped():
    assert _split("entity-1") == _split("entity-1")
    assert _split("entity-2") in {"train", "validation", "test"}


def test_v02_benchmark_expands_hpp_closure_and_freezes_eval_split():
    snapshot = {**_snapshot(), "version": "v0.2"}
    tasks = build_tasks(snapshot)
    assert len(tasks) >= 120
    assert {task["evaluation_split"] for task in tasks} == {"dev", "test"}
    assert any((task.get("group") or {}).get("task_family") == "hpp_hydrology_closure"
               for task in tasks)


def test_evidence_pipeline_exact_facility_retrieval_beats_token_only_lookup():
    corpus = [
        {"evidence_id": "hpp-closure:ent_a", "stores": ["dwh"],
         "content": "Facility Alpha confirmed river"},
        {"evidence_id": "hpp-closure:ent_b", "stores": ["dwh"],
         "content": "Facility Beta confirmed river"},
    ]
    task = {"query": "hydrology for a facility", "group": {"facility": "ent_b"}}
    assert _structured_retrieval(task, corpus)[0]["evidence_id"] == "hpp-closure:ent_b"
    assert _ordinary_retrieval("unmatched terms", corpus) == []


def test_unsupported_scorer_does_not_penalize_model_self_diagnostic():
    task = {"expected": {"decision": "INSUFFICIENT", "blockers": ["NO_EVIDENCE"]}}
    evidence = [{"evidence_id": "ev-1", "stores": ["provenance"], "content": "NO_EVIDENCE"}]
    prediction = {
        "decision": "INSUFFICIENT", "answer": "NO_EVIDENCE", "citations": ["ev-1"],
        "tools": ["provenance"], "claims": [{"text": "NO_EVIDENCE", "citations": ["ev-1"]}],
        "unsupported_claims": ["NO_EVIDENCE"],
    }
    assert score_prediction(task, prediction, evidence)["unsupported_assertion_count"] == 0


def test_unsupported_scorer_flags_uncited_factual_claim():
    task = {"expected": {"decision": "SATISFIED"}}
    prediction = {
        "decision": "SATISFIED", "answer": "The value equals 42.", "citations": [],
        "tools": [], "claims": [{"text": "The value equals 42.", "citations": []}],
    }
    score = score_prediction(task, prediction, [])
    assert score["unsupported_assertion_count"] > 0
    assert score["faithful"] == 0


def test_evidence_budget_preserves_identity_and_bounds_each_document():
    class Tokenizer:
        @staticmethod
        def encode(value, add_special_tokens=False):
            return value.split()

        @staticmethod
        def decode(value, skip_special_tokens=True):
            return " ".join(value)

    evidence = [
        {"evidence_id": "a", "stores": ["dwh"], "content": "one two three four"},
        {"evidence_id": "b", "stores": ["graphdb"], "content": "five six seven eight"},
    ]
    bounded = bound_evidence(evidence, Tokenizer(), 4)
    assert [item["evidence_id"] for item in bounded] == ["a", "b"]
    assert [item["content"] for item in bounded] == ["one two", "five six"]
    assert all(item["content_truncated"] for item in bounded)
