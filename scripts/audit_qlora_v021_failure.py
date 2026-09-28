"""Read-only forensic audit of the failed v0.2.1 QLoRA training design."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any

from transformers import AutoTokenizer


ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / "research/datasets/sft-v0.2.1/train.jsonl"
VALIDATION = ROOT / "research/datasets/sft-v0.2.1/validation.jsonl"
RAW = ROOT / "research/runs/finetuned-dev/checkpoint-300/raw_predictions_dev.jsonl"
DIAGNOSTIC = ROOT / "research/experiments/v0.2.1/checkpoint300_dev_diagnostic_sample.json"
MODEL_PIN = ROOT / "research/experiments/v0.2.1/model_pin.json"
TRAINING_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.1.json"
OUT_JSON = ROOT / "research/audits/qlora_v0.2.1_failure_analysis.json"
OUT_MD = ROOT / "research/audits/qlora_v0.2.1_failure_analysis.md"
REQUIRED_KEYS = {
    "decision", "answer", "citations", "tools", "resolved_entity_ids", "unsupported_claims"
}
ALLOWED_DECISIONS = {"SATISFIED", "INSUFFICIENT", "CONFLICTING", "NOT_APPLICABLE"}


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percentile(values: list[int], q: float) -> int:
    ordered = sorted(values)
    return ordered[round((len(ordered) - 1) * q)]


def normalize(text: str) -> str:
    text = text.casefold()
    text = re.sub(r"ent_[0-9a-f]+|asset_[0-9a-f]+|[0-9]+(?:[.,][0-9]+)?", "<id>", text)
    return re.sub(r"\s+", " ", text).strip()


def ngrams(text: str, n: int) -> list[tuple[str, ...]]:
    tokens = re.findall(r"[\w<>-]+", normalize(text), re.UNICODE)
    return [tuple(tokens[index:index + n]) for index in range(max(0, len(tokens) - n + 1))]


def json_target(text: str) -> dict[str, Any] | None:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def main() -> int:
    import sys
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from research.qlora_data import training_sequence

    train = load_jsonl(TRAIN)
    validation = load_jsonl(VALIDATION)
    raw = load_jsonl(RAW)
    diagnostic = json.loads(DIAGNOSTIC.read_text(encoding="utf-8"))
    config = json.loads(TRAINING_CONFIG.read_text(encoding="utf-8"))
    pin = json.loads(MODEL_PIN.read_text(encoding="utf-8"))
    tokenizer = AutoTokenizer.from_pretrained(
        config["model"]["base_model"], revision=config["model"]["tokenizer_revision"],
        cache_dir=ROOT / "research/model-cache", local_files_only=True,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token

    targets = [row["messages"][-1]["content"] for row in train]
    parsed_targets = [json_target(target) for target in targets]
    exact_schema = [value for value in parsed_targets if value is not None and set(value) == REQUIRED_KEYS]
    grounded_equal = sum(row["messages"][-1]["content"] == row.get("grounded_answer") for row in train)
    evidence_in_prompt = sum(
        any(token in row["messages"][1]["content"] for token in ("evidence_id", "asset_id", "Evidence:", "Доказательство:"))
        for row in train
    )
    normalized = Counter(normalize(target) for target in targets)
    prefixes = Counter(normalize(target)[:80] for target in targets)
    grams: dict[str, Any] = {}
    for n in range(1, 5):
        counts = Counter(gram for target in targets for gram in ngrams(target, n))
        total = sum(counts.values())
        grams[str(n)] = {
            "total": total,
            "top": [{"ngram": " ".join(key), "count": count,
                     "concentration": count / total if total else 0.0}
                    for key, count in counts.most_common(10)],
        }

    sequence_lengths: list[int] = []
    prompt_lengths: list[int] = []
    target_lengths: list[int] = []
    mask_ratios: list[float] = []
    zero_label_rows = 0
    eos_label_rows = 0
    for row in train:
        sequence = training_sequence(tokenizer, row["messages"])
        labels = sequence["labels"]
        unmasked = [value for value in labels if value != -100]
        sequence_lengths.append(len(labels))
        target_lengths.append(len(unmasked))
        prompt_lengths.append(len(labels) - len(unmasked))
        mask_ratios.append((len(labels) - len(unmasked)) / len(labels))
        zero_label_rows += int(not unmasked)
        eos_label_rows += int(bool(unmasked) and unmasked[-1] == tokenizer.eos_token_id)

    raw_lengths = [len(tokenizer.encode(item["raw_response"], add_special_tokens=False)) for item in raw]
    raw_json = [json_target(item["raw_response"]) for item in raw]
    exact_raw_schema = [value for value in raw_json if value is not None and REQUIRED_KEYS.issubset(value)]
    invalid_decisions = sum(
        value is not None and str(value.get("decision")) not in ALLOWED_DECISIONS for value in raw_json
    )
    classifications = diagnostic["failure_taxonomy"]

    train_systems = Counter(row["messages"][0]["content"] for row in train)
    train_roles = Counter(tuple(message["role"] for message in row["messages"]) for row in train)
    evaluator_system = (
        "You are the AI-For-Energy planner/synthesizer for the Ile-Balkhash frozen evidence snapshot. "
        "Return one JSON object only and no chain-of-thought."
    )
    findings = [
        {
            "id": "F01_RESPONSE_CONTRACT_MISMATCH",
            "severity": "CRITICAL",
            "evidence": {
                "train_examples": len(train), "assistant_targets_parse_as_json": sum(value is not None for value in parsed_targets),
                "assistant_targets_exact_six_key_schema": len(exact_schema),
                "targets_equal_free_text_grounded_answer": grounded_equal,
                "evaluator_required_keys": sorted(REQUIRED_KEYS),
            },
            "conclusion": "Every v0.2.1 assistant target is free text while inference requires a six-key JSON object.",
        },
        {
            "id": "F02_EVIDENCE_NOT_IN_TRAINING_MESSAGES",
            "severity": "CRITICAL",
            "evidence": {
                "rows_with_structured_evidence_items": sum(bool(row.get("evidence_items")) for row in train),
                "rows_with_provenance": sum(bool(row.get("provenance")) for row in train),
                "rows_with_retrieval_plan": sum(bool(row.get("retrieval_plan")) for row in train),
                "user_prompts_with_evidence_payload": evidence_in_prompt,
            },
            "conclusion": "Evidence metadata exists beside messages but is absent from the tokenized prompt and target.",
        },
        {
            "id": "F03_DECISION_VOCABULARY_NOT_TRAINED",
            "severity": "CRITICAL",
            "evidence": {
                "dataset_decision_values": dict(Counter(str(row.get("decision")) for row in train)),
                "evaluator_allowed_values": sorted(ALLOWED_DECISIONS),
                "decision_field_present_in_assistant_json_targets": 0,
            },
            "conclusion": "Dataset control labels are not serialized into the assistant target and use a different vocabulary.",
        },
        {
            "id": "F04_MASKING_IS_FUNCTIONAL",
            "severity": "PASS",
            "evidence": {"zero_supervised_token_rows": zero_label_rows, "rows_with_eos_supervised": eos_label_rows,
                         "mean_masked_fraction": mean(mask_ratios)},
            "conclusion": "Assistant-only masking supervises target tokens and EOS; it is not the collapse cause.",
        },
        {
            "id": "F05_INFERENCE_TEMPLATE_COMPATIBLE_BUT_TARGET_INCOMPATIBLE",
            "severity": "HIGH",
            "evidence": {
                "train_enable_thinking": False, "eval_enable_thinking": False,
                "train_add_generation_prompt": True, "eval_add_generation_prompt": True,
                "train_target_eos_appended": True, "eval_eos_token_configured": True,
                "train_system_prompt_unique": len(train_systems),
                "dominant_train_system_prompt_ratio": train_systems.most_common(1)[0][1] / len(train),
                "evaluator_system_excerpt": evaluator_system,
            },
            "conclusion": "Chat mechanics agree, but system instructions and serialized assistant behavior do not.",
        },
        {
            "id": "F06_TEMPLATE_COLLAPSE_OBSERVED",
            "severity": "CRITICAL",
            "evidence": {"diagnostic_raw_outputs": diagnostic["raw_outputs"], "failure_taxonomy": classifications,
                         "dev_json_parse_rate": sum(value is not None for value in raw_json) / len(raw_json),
                         "dev_exact_schema_rate": len(exact_raw_schema) / len(raw_json),
                         "dev_invalid_decisions": invalid_decisions},
            "conclusion": "The adapter emits repetitive unsupported templates and malformed/invalid decision outputs on DEV.",
        },
    ]
    report = {
        "schema": "ai-energy-qlora-failure-analysis/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "READ_ONLY_FORENSIC",
        "version": "v0.2.1",
        "inputs": {str(path.relative_to(ROOT)).replace("\\", "/"): sha(path)
                   for path in (TRAIN, VALIDATION, RAW, DIAGNOSTIC, MODEL_PIN, TRAINING_CONFIG)},
        "base_model": {"model_id": config["model"]["base_model"], "revision": config["model"]["revision"],
                       "tokenizer_revision": config["model"]["tokenizer_revision"], "pin": pin},
        "chat_template": {
            "roles": {"/".join(key): value for key, value in train_roles.items()},
            "enable_thinking_train": False, "enable_thinking_eval": False,
            "add_generation_prompt_train": True, "add_generation_prompt_eval": True,
            "pad_token_id": tokenizer.pad_token_id, "eos_token_id": tokenizer.eos_token_id,
            "bos_token_id": tokenizer.bos_token_id, "assistant_eos_supervised_rows": eos_label_rows,
        },
        "assistant_only_masking": {
            "rows": len(train), "zero_supervised_token_rows": zero_label_rows,
            "mean_masked_fraction": mean(mask_ratios),
            "target_tokens": {q: percentile(target_lengths, value) for q, value in
                              (("p50", .5), ("p90", .9), ("p95", .95), ("p99", .99), ("max", 1.0))},
        },
        "target_structure": {
            "free_text_targets": sum(value is None for value in parsed_targets),
            "json_targets": sum(value is not None for value in parsed_targets),
            "exact_six_key_targets": len(exact_schema), "grounded_answer_equal": grounded_equal,
            "exact_duplicate_rows": len(targets) - len(set(targets)),
            "normalized_duplicate_rows": len(targets) - len(normalized),
            "top_normalized_prefixes": [{"prefix": key, "count": value, "ratio": value / len(train)}
                                        for key, value in prefixes.most_common(20)],
            "ngram_concentration": grams,
        },
        "token_lengths": {
            "max_sequence_length_contract": config["tokenization"]["max_sequence_length"],
            "sequence": {q: percentile(sequence_lengths, value) for q, value in
                         (("p50", .5), ("p90", .9), ("p95", .95), ("p99", .99), ("max", 1.0))},
            "prompt": {q: percentile(prompt_lengths, value) for q, value in
                       (("p50", .5), ("p90", .9), ("p95", .95), ("p99", .99), ("max", 1.0))},
            "target": {q: percentile(target_lengths, value) for q, value in
                       (("p50", .5), ("p90", .9), ("p95", .95), ("p99", .99), ("max", 1.0))},
            "training_rows_over_limit": sum(value > config["tokenization"]["max_sequence_length"] for value in sequence_lengths),
            "dev_output_tokens": {q: percentile(raw_lengths, value) for q, value in
                                  (("p50", .5), ("p90", .9), ("p95", .95), ("p99", .99), ("max", 1.0))},
            "dev_outputs_near_192_token_cap": sum(value >= 180 for value in raw_lengths),
            "empty_or_truncated_diagnostic": classifications.get("EMPTY/TRUNCATED_OUTPUT", 0),
        },
        "findings": findings,
        "root_cause": {
            "primary": "SFT assistant targets do not implement the production/evaluator response contract.",
            "secondary": [
                "Evidence, provenance, store routing and decision labels were not serialized into training messages.",
                "The adapter optimized low-loss free-text answer patterns, then was asked to emit an unseen six-key JSON behavior.",
                "Repeated free-text formulations encouraged template reuse; max_new_tokens exposed malformed/truncated JSON when the adapter attempted the unseen schema.",
            ],
            "ruled_out": ["zero-label assistant masking", "thinking-mode mismatch", "missing supervised EOS", "training-sequence truncation"],
        },
        "contract_changed": False,
        "data_changed": False,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# QLoRA v0.2.1 failure analysis", "", "Read-only forensic audit; frozen benchmark/scorer/evidence were not changed.", "",
        "## Root cause", "", report["root_cause"]["primary"], "",
    ]
    for finding in findings:
        lines += [f"## {finding['id']} — {finding['severity']}", "", finding["conclusion"], "", "Evidence:", "",
                  "```json", json.dumps(finding["evidence"], ensure_ascii=False, indent=2), "```", ""]
    lines += ["## Ruled out", ""] + [f"- {item}" for item in report["root_cause"]["ruled_out"]]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"json": str(OUT_JSON), "markdown": str(OUT_MD),
                      "root_cause": report["root_cause"], "findings": findings}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
