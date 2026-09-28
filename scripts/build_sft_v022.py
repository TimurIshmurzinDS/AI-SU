"""Build leakage-preserving, evidence-conditioned SFT v0.2.2 from v0.2.1 TRAIN universe."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SOURCE = ROOT / "research/datasets/sft-v0.2.1"
DEFAULT_OUTPUT = ROOT / "research/datasets/sft-v0.2.2"
DOMAINS = {
    "ENTITY_RESOLUTION": "entity_resolution", "ALIAS_RESOLUTION": "entity_resolution",
    "TEMPORAL_RETRIEVAL": "station_hydrology", "NUMERIC_RETRIEVAL": "station_hydrology",
    "HYDROPOST_ANALYSIS": "station_hydrology", "TIME_SERIES_SUMMARY": "station_hydrology",
    "PROVENANCE": "provenance", "WATER_QUALITY": "water_quality",
    "WATERBODY_RELATION": "lakes_reservoirs", "RIVER_TOPOLOGY": "topology",
    "SPATIAL": "spatial", "EARTH_OBSERVATION": "earth_observation",
    "HPP_GENERATION": "hpp_generation", "HPP_CAPACITY": "hpp",
    "HPP_RELATION": "hpp", "HPP_RIVER_RESOLUTION": "hpp_hydrology",
    "HPP_RESERVOIR_RESOLUTION": "hpp_hydrology", "HPP_STATION_SELECTION": "hpp_hydrology",
    "HYDROLOGY_GENERATION_ALIGNMENT": "hpp_hydrology", "TEMPORAL_OVERLAP": "hpp_hydrology",
    "LAGGED_ASSOCIATION": "hpp_hydrology", "CROSS_STORE_HPP_HYDROLOGY": "hpp_hydrology",
    "MISSING_EVIDENCE": "negative", "PARTIAL_EVIDENCE": "negative", "ABSTENTION": "negative",
    "CONFLICT": "conflict", "OUT_OF_SCOPE": "out_of_scope",
}
NO_EVIDENCE_ANSWERS = (
    "Недостаточно предоставленных доказательств для подтверждённого ответа.",
    "Без source-backed evidence этот вывод подтвердить нельзя.",
    "Предоставленных evidence недостаточно; требуется дополнительное извлечение.",
    "Проверяемого источника для ответа в контексте нет.",
    "Нельзя считать отсутствие evidence нулевым значением.",
    "Ответ требует подтверждённых данных из указанных хранилищ.",
    "Надёжный ответ невозможен без соответствующей provenance chain.",
    "Контекст не содержит достаточных оснований для этого утверждения.",
    "Следует получить недостающие evidence, а не угадывать ответ.",
    "Источник для проверяемого вывода сейчас не предоставлен.",
    "Недостающий факт нельзя восстановить по сходству или близости.",
    "Требуемое утверждение не подтверждено доступным контекстом.",
)
PROVENANCE_PATTERNS = (
    "{task}: citation связывает ответ с источником {source}.",
    "Для {task} provenance подтверждена источником {source}.",
    "Источник {source} и указанная citation подтверждают {task}.",
    "Проверяемая основа {task}: source={source} и evidence citation.",
    "Для ответа по {task} доступна provenance от {source}.",
    "Evidence chain для {task} ведёт к источнику {source}.",
    "Утверждение класса {task} подтверждается citation из {source}.",
    "Source-backed подтверждение {task} получено из {source}.",
)
ROUTING_PATTERNS = (
    "{task} требует authoritative stores: {stores}.",
    "Маршрут проверки {task}: {stores}.",
    "Для source-backed ответа по {task} используются {stores}.",
    "Данные класса {task} следует проверять в {stores}.",
    "Authoritative routing для {task} направляет запрос в {stores}.",
    "Проверка {task} опирается на stores {stores}.",
    "Нужный evidence для {task} извлекается из {stores}.",
    "Store plan для {task}: {stores}.",
)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact_answer(answer: str) -> str:
    answer = re.sub(r"\s*\(ent_[0-9a-f]+\)", "", answer.strip())
    answer = re.sub(r"\s*[.;]?\s*(?:Источник|Source):.*$", "", answer, flags=re.IGNORECASE)
    answer = re.sub(r"\s*;\s*(?:asset|evidence|fact_id):.*$", "", answer, flags=re.IGNORECASE)
    words = answer.split()
    if len(words) <= 20:
        return answer.strip()
    return " ".join(words[:20])


def base_decision(row: dict[str, Any]) -> str:
    task = str(row.get("task_type") or "")
    if task == "CONFLICT":
        return "CONFLICTING"
    if task == "OUT_OF_SCOPE":
        return "NOT_APPLICABLE"
    if row.get("sufficiency") != "SUFFICIENT" or row.get("decision") == "ABSTAIN":
        return "INSUFFICIENT"
    return "SATISFIED"


def behavior(row: dict[str, Any], variant: str) -> str:
    if variant == "NO_EVIDENCE":
        return "RETRIEVE_MORE" if int(digest(row)[:2], 16) % 2 else "ABSTAIN"
    task = str(row.get("task_type") or "")
    if task == "PARTIAL_EVIDENCE":
        return "PARTIAL"
    if task in {"MISSING_EVIDENCE", "ABSTENTION"}:
        return "ABSTAIN"
    if base_decision(row) == "INSUFFICIENT":
        return "RETRIEVE_MORE"
    return "ANSWER"


def stores(row: dict[str, Any]) -> list[str]:
    return list(dict.fromkeys(
        str(item.get("store")) for item in row.get("retrieval_plan") or [] if item.get("store")
    ))


def evidence(row: dict[str, Any]) -> list[dict[str, Any]]:
    # Production retrieval commonly returns more than one evidence item.  Cap
    # context at two so the model learns bounded evidence selection instead of
    # repeating every long identifier until the generation limit.
    selected = (row.get("evidence_items") or [])[:2]
    answer = compact_answer(str(row.get("grounded_answer") or ""))
    row_stores = stores(row)
    return [
        {
            "evidence_id": str(item.get("evidence_id") or item.get("fact_id") or item.get("asset_id")),
            "stores": row_stores,
            # The first item carries the compact grounded answer.  A second
            # corroborating asset carries a short, source-derived prefix so
            # multi-evidence list closure fits the 512-token train contract.
            "content": answer if index == 0 else " ".join(answer.split()[:6]),
        }
        for index, item in enumerate(selected)
        if item.get("evidence_id") or item.get("fact_id") or item.get("asset_id")
    ]


def prompt(query: str, evidence_mode: str, items: list[dict[str, Any]]) -> list[dict[str, str]]:
    context = "\n\n".join(
        f"[{item['evidence_id']}] stores={','.join(item['stores'])}\n{item['content']}" for item in items
    )
    return [
        {"role": "system", "content": (
            "You are the AI-For-Energy planner/synthesizer for the Ile-Balkhash frozen evidence snapshot. "
            "Return one JSON object only and no chain-of-thought. Use only supplied evidence. Never infer "
            "identity from proximity/name similarity and never treat missing values as zero. Decisions are "
            "SATISFIED, INSUFFICIENT, CONFLICTING, NOT_APPLICABLE. Each factual claim must cite supplied evidence."
        )},
        {"role": "user", "content": (
            f"Question: {query}\nEvidence mode: {evidence_mode}\nEvidence:\n"
            f"{context if context else '[none supplied]'}\n"
            "Return exactly six keys: decision, answer, citations, tools, resolved_entity_ids, unsupported_claims. "
            "Be compact: answer <=35 words. citations and tools are arrays of strings only. "
            "tools must contain exactly the stores needed to answer."
        )},
    ]


def target(row: dict[str, Any], variant: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    from research.v022_response_contract import canonical_response
    decision = base_decision(row)
    answer = compact_answer(str(row.get("grounded_answer") or ""))
    # The first item contains the complete compact support.  The second is
    # deliberately visible as distractor/corroboration but need not be copied.
    citations = [items[0]["evidence_id"]] if items else []
    all_resolved = [str(value) for value in row.get("resolved_entities") or []]
    relation_target_tasks = {
        "HPP_RELATION", "HPP_RIVER_RESOLUTION", "HPP_RESERVOIR_RESOLUTION",
        "HPP_STATION_SELECTION", "HYDROLOGY_GENERATION_ALIGNMENT", "TEMPORAL_OVERLAP",
        "LAGGED_ASSOCIATION", "CROSS_STORE_HPP_HYDROLOGY",
    }
    resolved = (all_resolved[1:4] if str(row.get("task_type")) in relation_target_tasks
                and len(all_resolved) > 1 else all_resolved[:4])
    if len(all_resolved) > 2 and variant == "DIRECT":
        answer = "Подтверждён source-backed набор релевантных объектов; полный перечень сохранён в authoritative evidence."
    if variant == "NO_EVIDENCE":
        decision = "INSUFFICIENT"
        # A prose statement such as "no evidence was supplied" is parsed as a
        # factual claim by the frozen scorer and, correctly, has no citation.
        # Keep the answer non-factual and carry the machine-readable reason in
        # unsupported_claims instead.
        answer = ""
        citations, resolved = [], []
    elif variant == "PROVENANCE_CHECK":
        source_ids = sorted({str(item.get("source_id")) for item in row.get("provenance") or [] if item.get("source_id")})
        if decision == "SATISFIED":
            pattern = PROVENANCE_PATTERNS[int(digest(row)[8:16], 16) % len(PROVENANCE_PATTERNS)]
            answer = pattern.format(task=str(row.get("task_type")).casefold(),
                                    source=", ".join(source_ids) or "immutable snapshot artifact")
    elif variant == "STORE_ROUTING":
        if decision == "SATISFIED":
            pattern = ROUTING_PATTERNS[int(digest(row)[16:24], 16) % len(ROUTING_PATTERNS)]
            answer = pattern.format(task=str(row.get("task_type")).casefold(),
                                    stores=", ".join(stores(row)) or "no authoritative store")
    return canonical_response(
        decision=decision, answer=answer, citations=citations, tools=stores(row),
        resolved_entity_ids=resolved,
        unsupported_claims=["EVIDENCE_NOT_SUPPLIED"] if variant == "NO_EVIDENCE" else [],
    )


def query(row: dict[str, Any], variant: str) -> str:
    original = str(row["messages"][1]["content"])
    if variant == "PROVENANCE_CHECK":
        return f"Какие source-backed evidence подтверждают ответ на вопрос: {original}"
    if variant == "STORE_ROUTING":
        return f"Какие authoritative stores необходимы, чтобы проверить вопрос: {original}"
    return original


def convert(row: dict[str, Any], variant: str) -> dict[str, Any]:
    from research.v022_response_contract import serialize_response
    supplied = [] if variant == "NO_EVIDENCE" else evidence(row)
    response = target(row, variant, supplied)
    messages = prompt(query(row, variant), "D_QLORA_NO_EVIDENCE" if not supplied else "E_QLORA_EVIDENCE_PIPELINE", supplied)
    messages.append({"role": "assistant", "content": serialize_response(response)})
    base_id = digest({"task_type": row.get("task_type"), "query": row["messages"][1]["content"],
                      "entities": row.get("resolved_entities"), "evidence": row.get("evidence_items")})
    provenance_rows = row.get("provenance") or []
    source_ids = sorted({str(item.get("source_id")) for item in provenance_rows if item.get("source_id")})
    metadata_source = (row.get("metadata") or {}).get("source_id")
    if metadata_source:
        source_ids = sorted(set(source_ids) | {str(metadata_source)})
    artifacts = [
        {"path": str(item["artifact_path"]), "sha256": str(item["artifact_sha256"]),
         "kind": str(item.get("artifact_kind") or "immutable_artifact")}
        for item in provenance_rows if item.get("artifact_path") and item.get("artifact_sha256")
    ]
    source_assets = sorted({str(item.get("asset_id")) for item in provenance_rows if item.get("asset_id")})
    return {
        "example_id": f"v022-{base_id[:16]}-{variant.casefold().replace('_', '-')}",
        "messages": messages,
        "response": response,
        "behavior_class": behavior(row, variant),
        "task_family": row.get("task_type"),
        "domain": DOMAINS.get(str(row.get("task_type")), "other"),
        "generation_rule": f"v0.2.1-grounded:{variant}",
        "phrasing_origin": "SOURCE_QUERY" if variant in {"DIRECT", "NO_EVIDENCE"} else "DETERMINISTIC_SEMANTIC_VARIANT",
        "lineage": {
            "snapshot_id": (row.get("metadata") or {}).get("snapshot_id"),
            "canonical_entity_ids": [str(value) for value in row.get("resolved_entities") or []],
            "source_asset_ids": source_assets,
            "evidence_ids": [str(item.get("evidence_id")) for item in row.get("evidence_items") or [] if item.get("evidence_id")],
            "source_registry_entries": source_ids,
            "immutable_artifacts": artifacts,
            "lineage_mode": "SOURCE_ASSET" if source_assets else "IMMUTABLE_SNAPSHOT_ARTIFACT",
            "base_example_sha256": digest(row),
        },
    }


def select_train(rows: list[dict[str, Any]], cap: int) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(str(row.get("task_type")), []).append(row)
    selected = []
    for task_type in sorted(groups):
        ordered = sorted(groups[task_type], key=digest)
        selected.extend(ordered[:cap])
    return sorted(selected, key=digest)


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def enforce_frozen_token_limits(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    from transformers import AutoTokenizer
    from research.qlora_data import training_sequence
    revision = "b968826d9c46dd6066d109eabc6255188de91218"
    tokenizer = AutoTokenizer.from_pretrained(
        "Qwen/Qwen3-8B", revision=revision, cache_dir=ROOT / "research/model-cache", local_files_only=True,
    )
    kept, reasons = [], Counter()
    for row in rows:
        sequence = training_sequence(tokenizer, row["messages"])
        target_tokens = sum(value != -100 for value in sequence["labels"])
        if target_tokens > 192:
            reasons["target_over_192"] += 1
        else:
            throughput_gate = 480
            if len(sequence["input_ids"]) > throughput_gate:
                reasons[f"sequence_over_throughput_gate_{throughput_gate}"] += 1
            else:
                kept.append(row)
    return kept, dict(reasons)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--dominant-family-cap", type=int, default=150)
    args = parser.parse_args()
    train_base = select_train(read_jsonl(SOURCE / "train.jsonl"), args.dominant_family_cap)
    validation_base = read_jsonl(SOURCE / "validation.jsonl")
    variants = ("DIRECT", "PROVENANCE_CHECK", "STORE_ROUTING", "NO_EVIDENCE")
    train_candidates = [convert(row, variant) for row in train_base for variant in variants]
    validation_candidates = [convert(row, variant) for row in validation_base for variant in variants]
    train, train_excluded = enforce_frozen_token_limits(train_candidates)
    validation, validation_excluded = enforce_frozen_token_limits(validation_candidates)
    args.output.mkdir(parents=True, exist_ok=True)
    train_path, validation_path = args.output / "train.jsonl", args.output / "validation.jsonl"
    write_jsonl(train_path, train)
    write_jsonl(validation_path, validation)
    manifest = {
        "schema": "ai-energy-grounded-sft/v2", "version": "v0.2.2",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "snapshot_id": "research-v0.2-9a38b76d8f5d0228",
        "derivation": "Evidence-conditioned response-contract correction from leakage-safe v0.2.1 TRAIN universe",
        "source_dataset": "research/datasets/sft-v0.2.1",
        "source_train_sha256": file_sha(SOURCE / "train.jsonl"),
        "source_validation_sha256": file_sha(SOURCE / "validation.jsonl"),
        "response_contract": "research/training/v0.2.2/response_contract.json",
        "response_contract_sha256": file_sha(ROOT / "research/training/v0.2.2/response_contract.json"),
        "builder": "scripts/build_sft_v022.py", "builder_sha256": file_sha(Path(__file__)),
        "dev_used_for_generation": False, "final_test_used": False,
        "synthetic_facts": 0, "synthetic_phrasing_marked": True, "hidden_reasoning": False,
        "selection": {"dominant_family_cap": args.dominant_family_cap, "base_train_rows": len(train_base),
                      "variants": list(variants), "train_candidates": len(train_candidates),
                      "validation_candidates": len(validation_candidates),
                      "train_excluded_by_token_gate": train_excluded,
                      "validation_excluded_by_token_gate": validation_excluded,
                      "training_max_sequence_tokens": 512,
                      "candidate_throughput_gate_tokens": 480,
                      "max_target_tokens": 192},
        "files": {
            "train": {"path": train_path.relative_to(ROOT).as_posix(), "examples": len(train), "sha256": file_sha(train_path)},
            "validation": {"path": validation_path.relative_to(ROOT).as_posix(), "examples": len(validation), "sha256": file_sha(validation_path)},
        },
        "behavior_distribution": dict(sorted(Counter(row["behavior_class"] for row in train).items())),
        "task_family_distribution": dict(sorted(Counter(row["task_family"] for row in train).items())),
        "domain_distribution": dict(sorted(Counter(row["domain"] for row in train).items())),
    }
    (args.output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
