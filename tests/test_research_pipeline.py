from research.dataset_builder import build_examples, validate_examples
from research.reasoning_eval import build_cases, score_case
from research.system_bench import CATEGORIES, build_tasks
from research.sft_dataset import _split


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
