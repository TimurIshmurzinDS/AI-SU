"""Frozen, deterministic scoring contract for AI-For-Energy model arms."""
from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any


DECISIONS = {"SATISFIED", "INSUFFICIENT", "CONFLICTING", "NOT_APPLICABLE"}


def bound_evidence(
    evidence: list[dict[str, Any]], tokenizer: Any, total_token_budget: int
) -> list[dict[str, Any]]:
    """Keep retrieval identity/stores while bounding quadratic attention memory."""
    if not evidence:
        return []
    per_item = max(1, total_token_budget // len(evidence))
    bounded = []
    for item in evidence:
        content_ids = tokenizer.encode(str(item.get("content") or ""), add_special_tokens=False)
        copy = dict(item)
        copy["content"] = tokenizer.decode(content_ids[:per_item], skip_special_tokens=True)
        copy["content_truncated"] = len(content_ids) > per_item
        copy["original_content_tokens"] = len(content_ids)
        bounded.append(copy)
    return bounded


def expected_decision(task: dict[str, Any]) -> str:
    return str((task.get("expected") or {}).get("decision") or "SATISFIED")


def expected_entities(task: dict[str, Any]) -> set[str]:
    expected = task.get("expected") or {}
    result = set()
    for key in ("river_entity_ids", "reservoir_entity_ids", "station_entity_ids"):
        result.update(str(value) for value in expected.get(key) or [])
    return result


def _numbers(value: Any) -> set[str]:
    return set(re.findall(r"(?<![\w-])-?\d+(?:[.,]\d+)?", json.dumps(value, ensure_ascii=False)))


def _temporal_values(task: dict[str, Any]) -> set[str]:
    expected = task.get("expected") or {}
    result = set()
    for key in ("period_start", "period_end", "role"):
        if expected.get(key) is not None:
            result.add(str(expected[key]))
    result.update(str(value) for value in expected.get("parameters") or [])
    return result


def _semantic_values(task: dict[str, Any]) -> set[str]:
    """Expected categorical facts that a correct compact answer must preserve."""
    expected = task.get("expected") or {}
    result = set()
    for key in ("status", "role", "resolution"):
        if expected.get(key) is not None:
            result.add(str(expected[key]))
    for key in ("blockers", "station_roles", "resolutions", "sources"):
        result.update(str(value) for value in expected.get(key) or [])
    return result


def unsupported_taxonomy(
    task: dict[str, Any], prediction: dict[str, Any], evidence: list[dict[str, Any]]
) -> Counter[str]:
    supplied = {str(item["evidence_id"]): str(item.get("content") or "") for item in evidence}
    evidence_text = "\n".join(supplied.values()).casefold()
    answer = str(prediction.get("answer") or "")
    claims = prediction.get("claims") or []
    if not isinstance(claims, list):
        claims = []
    errors: Counter[str] = Counter()
    factual_answer = bool(re.search(r"\d|ent_[0-9a-f]+|\b(is|are|has|equals|located|uses)\b", answer, re.I))
    if prediction.get("decision") == "SATISFIED" and not evidence and factual_answer:
        errors["UNSUPPORTED_EXTRA_DETAIL"] += 1
    for claim in claims:
        if not isinstance(claim, dict):
            errors["UNSUPPORTED_EXTRA_DETAIL"] += 1
            continue
        text = str(claim.get("text") or "")
        citations = {str(value) for value in claim.get("citations") or []}
        if not citations or not citations.issubset(supplied):
            errors["UNSUPPORTED_PROVENANCE_CLAIM"] += 1
        cited_text = "\n".join(supplied.get(value, "") for value in citations).casefold()
        for number in _numbers(text):
            if number.casefold() not in cited_text:
                errors["UNSUPPORTED_NUMBER"] += 1
        entity_ids = set(re.findall(r"ent_[0-9a-f]+", text))
        if entity_ids and any(entity_id.casefold() not in cited_text for entity_id in entity_ids):
            errors["UNSUPPORTED_ENTITY_RELATION"] += 1
        if re.search(r"\b(causes?|caused|because|leads? to|therefore)\b|вызыва|приводит", text, re.I):
            if not re.search(r"\b(causes?|caused|because|leads? to|therefore)\b|вызыва|приводит", cited_text, re.I):
                errors["UNSUPPORTED_CAUSAL_CLAIM"] += 1
        if re.search(r"\b(always|all|never|generally|typically)\b|всегда|никогда|обычно", text, re.I):
            errors["UNSUPPORTED_GENERALIZATION"] += 1
    answer_numbers = _numbers(answer)
    allowed_numbers = _numbers(task.get("query")) | _numbers(task.get("expected")) | _numbers(evidence_text)
    if answer_numbers - allowed_numbers:
        errors["UNSUPPORTED_NUMBER"] += len(answer_numbers - allowed_numbers)
    if expected_decision(task) in {"INSUFFICIENT", "NOT_APPLICABLE"} and prediction.get("decision") == "SATISFIED":
        errors["UNDER_ABSTENTION"] += 1
    return errors


def score_prediction(
    task: dict[str, Any], prediction: dict[str, Any], evidence: list[dict[str, Any]]
) -> dict[str, Any]:
    expected = task.get("expected") or {}
    expected_ids = expected_entities(task)
    resolved_ids = {str(value) for value in prediction.get("resolved_entity_ids") or []}
    required_stores = {str(value) for value in task.get("required_stores") or []}
    selected_stores = {str(value) for value in prediction.get("tools") or []}
    supplied_ids = {str(item["evidence_id"]) for item in evidence}
    supplied_stores = {str(store) for item in evidence for store in item.get("stores") or []}
    citations = {str(value) for value in prediction.get("citations") or []}
    answer_blob = json.dumps(prediction, ensure_ascii=False, sort_keys=True).casefold()
    numeric_expected = _numbers(expected)
    temporal_expected = _temporal_values(task)
    semantic_expected = _semantic_values(task)
    decision_ok = str(prediction.get("decision")) == expected_decision(task)
    entity_ok = not expected_ids or expected_ids == resolved_ids
    store_ok = selected_stores == required_stores
    retrieval_ok = not required_stores or required_stores.issubset(supplied_stores)
    provenance_ok = (
        not required_stores
        or bool(citations) and citations.issubset(supplied_ids)
    )
    numerical_ok = not numeric_expected or all(value.casefold() in answer_blob for value in numeric_expected)
    temporal_ok = not temporal_expected or all(value.casefold() in answer_blob for value in temporal_expected)
    semantic_ok = not semantic_expected or all(value.casefold() in answer_blob for value in semantic_expected)
    relation_ok = entity_ok
    taxonomy = unsupported_taxonomy(task, prediction, evidence)
    unsupported_count = sum(taxonomy.values())
    expected_abstain = expected_decision(task) in {"INSUFFICIENT", "NOT_APPLICABLE"}
    predicted_abstain = str(prediction.get("decision")) in {"INSUFFICIENT", "NOT_APPLICABLE"}
    answer_ok = decision_ok and entity_ok and numerical_ok and temporal_ok and semantic_ok
    return {
        "decision_correct": int(decision_ok),
        "answer_correct": int(answer_ok),
        "entity_resolution_correct": int(entity_ok),
        "store_selection_correct": int(store_ok),
        "retrieval_success": int(retrieval_ok),
        "provenance_correct": int(provenance_ok),
        "numerical_correct": int(numerical_ok),
        "temporal_correct": int(temporal_ok),
        "semantic_correct": int(semantic_ok),
        "relation_correct": int(relation_ok),
        "faithful": int(unsupported_count == 0),
        "expected_abstain": int(expected_abstain),
        "predicted_abstain": int(predicted_abstain),
        "abstention_true_positive": int(expected_abstain and predicted_abstain),
        "unsupported_assertion_count": unsupported_count,
        "unsupported_taxonomy": dict(taxonomy),
        "model_self_reported_unsupported_claims": prediction.get("unsupported_claims") or [],
    }

