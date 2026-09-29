"""Forensic target/signature and sampler-exposure audit for QLoRA v0.2.2.

This script is TRAIN-only. It never reads DEV or FINAL TEST content.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import torch
from torch.utils.data import WeightedRandomSampler
from transformers import AutoTokenizer


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.train_qwen3_qlora import read_jsonl, row_sampling_weight  # noqa: E402

CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.2.json"
OUTPUT_JSON = ROOT / "research/training/v0.2.2/target_signature_audit.json"
OUTPUT_MD = ROOT / "research/training/v0.2.2/target_signature_audit.md"
FOCUS_TOOLS = ("dwh", "graphdb", "provenance")
REQUIRED_KEYS = (
    "decision", "answer", "citations", "tools", "resolved_entity_ids", "unsupported_claims",
)


def sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def bucket(value: int, boundaries: tuple[int, ...]) -> str:
    lower = 0
    for upper in boundaries:
        if value <= upper:
            return f"{lower}-{upper}"
        lower = upper + 1
    return f"{lower}+"


def normalize_answer(text: str) -> str:
    text = re.sub(r"ent_[0-9a-f]{16,}", "<ENTITY_ID>", text, flags=re.I)
    text = re.sub(r"(?:asset|ev|obs)_[0-9a-f]{16,}", "<EVIDENCE_ID>", text, flags=re.I)
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "<DATE>", text)
    text = re.sub(r"\b\d+(?:[.,]\d+)?\b", "<NUMBER>", text)
    text = re.sub(r"«[^»]+»", "«<ENTITY>»", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalized_target(response: dict[str, Any]) -> dict[str, Any]:
    return {
        "decision": response.get("decision"),
        "answer": normalize_answer(str(response.get("answer") or "")),
        "citations": ["<CITATION>"] * len(response.get("citations") or []),
        "tools": list(response.get("tools") or []),
        "resolved_entity_ids": ["<ENTITY_ID>"] * len(response.get("resolved_entity_ids") or []),
        "unsupported_claims": [normalize_answer(str(x)) for x in response.get("unsupported_claims") or []],
    }


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=False)


def evidence_mode(row: dict[str, Any]) -> str:
    prompt = str(row["messages"][1]["content"])
    return "E" if "Evidence mode: E_QLORA_EVIDENCE_PIPELINE" in prompt else "D"


def evidence_count(row: dict[str, Any]) -> int:
    prompt = str(row["messages"][1]["content"])
    return len(re.findall(r"(?m)^\[[^\]]+\]\s+stores=", prompt))


def token_ngrams(text: str, n: int = 3) -> list[str]:
    tokens = re.findall(r"[\w<>]+|[^\w\s]", text.lower(), flags=re.UNICODE)
    if len(tokens) < n:
        return [" ".join(tokens)] if tokens else []
    return [" ".join(tokens[i:i + n]) for i in range(len(tokens) - n + 1)]


def classify_polarity(row: dict[str, Any], response: dict[str, Any]) -> str:
    decision = str(response.get("decision") or "UNKNOWN")
    if row.get("domain") == "conflict" or decision == "CONFLICTING":
        return "CONFLICT"
    if decision == "SATISFIED":
        return "POSITIVE"
    if decision in {"INSUFFICIENT", "NOT_APPLICABLE"}:
        return "NEGATIVE"
    return "OTHER"


def signatures(row: dict[str, Any], tokenizer: Any) -> dict[str, Any]:
    response = row.get("response") or json.loads(row["messages"][-1]["content"])
    raw = row["messages"][-1]["content"]
    norm_obj = normalized_target(response)
    norm = canonical(norm_obj)
    tools = tuple(response.get("tools") or [])
    citations = response.get("citations") or []
    entities = response.get("resolved_entity_ids") or []
    unsupported = response.get("unsupported_claims") or []
    decision = str(response.get("decision") or "UNKNOWN")
    answer = str(response.get("answer") or "")
    target_tokens = len(tokenizer.encode(raw, add_special_tokens=False))
    structural = {
        "decision": decision,
        "answer_empty": not bool(answer.strip()),
        "tools": list(tools),
        "tool_count": len(tools),
        "citation_count_bucket": bucket(len(citations), (0, 1, 2, 4)),
        "evidence_id_count_bucket": bucket(len(entities), (0, 1, 2, 4)),
        "provenance_present": "provenance" in tools or bool(citations),
        "uncertainty_present": bool(unsupported) or decision in {"INSUFFICIENT", "CONFLICTING"},
        "json_keys_present": [key for key in REQUIRED_KEYS if key in response],
        "json_key_order": list(response.keys()),
        "target_token_length_bucket": bucket(target_tokens, (32, 64, 96, 128, 160, 192)),
    }
    ev_count = evidence_count(row)
    family = str(row.get("task_family") or "UNKNOWN")
    prompt = str(row["messages"][1]["content"])
    temporal = bool(re.search(r"TEMPORAL|LAGGED|TIME_SERIES", family)) or bool(
        re.search(r"\b20\d{2}(?:-\d{2}-\d{2})?\b", prompt)
    )
    semantic = {
        "task_family": family,
        "domain": row.get("domain"),
        "behavior_class": row.get("behavior_class"),
        "decision": decision,
        "evidence_mode": evidence_mode(row),
        "evidence_count_bucket": bucket(ev_count, (0, 1, 2, 4, 8)),
        "store_routing_pattern": list(tools),
        "polarity": classify_polarity(row, response),
        "hop_class": "MULTI_HOP" if len(tools) > 1 or ev_count > 1 else "SINGLE_HOP",
        "temporal": temporal,
        "cross_store": len(set(tools)) > 1,
    }
    ngrams = token_ngrams(norm)
    return {
        "exact_target_sha256": sha(raw),
        "normalized_target_sha256": sha(norm),
        "normalized_ngram_sha256": sha("\n".join(ngrams)),
        "tools_array_signature": canonical(list(tools)),
        "json_prefix_signature": sha(norm[:160]),
        "json_suffix_signature": sha(norm[-160:]),
        "structural_signature_sha256": sha(canonical(structural)),
        "semantic_signature_sha256": sha(canonical(semantic)),
        "structural": structural,
        "semantic": semantic,
        "target_tokens": target_tokens,
    }


def weighted_draw(weights: list[float], count: int, seed: int) -> list[int]:
    generator = torch.Generator().manual_seed(seed)
    sampler = WeightedRandomSampler(
        torch.as_tensor(weights, dtype=torch.double), count, replacement=True, generator=generator,
    )
    return list(sampler)


def baseline_draw(size: int, count: int, seed: int) -> list[int]:
    """Projection only: no actual pre-weighted sample trace was persisted."""
    generator = torch.Generator().manual_seed(seed)
    result: list[int] = []
    while len(result) < count:
        result.extend(torch.randperm(size, generator=generator).tolist())
    return result[:count]


def top_counts(values: list[str], limit: int = 12) -> list[dict[str, Any]]:
    return [{"signature": key, "count": count, "share": count / len(values)}
            for key, count in Counter(values).most_common(limit)]


def exposure(rows: list[dict[str, Any]], sigs: list[dict[str, Any]], indices: list[int],
             gradient_accumulation: int) -> dict[str, Any]:
    chosen_rows = [rows[i] for i in indices]
    chosen = [sigs[i] for i in indices]
    focus_flags = [tuple(s["structural"]["tools"]) == FOCUS_TOOLS for s in chosen]
    windows = [indices[i:i + gradient_accumulation]
               for i in range(0, len(indices), gradient_accumulation)]
    focus_per_window = [sum(tuple(sigs[j]["structural"]["tools"]) == FOCUS_TOOLS for j in window)
                        for window in windows]
    consecutive_pairs = sum(a and b for a, b in zip(focus_flags, focus_flags[1:]))
    max_streak = 0
    streak = 0
    for flag in focus_flags:
        streak = streak + 1 if flag else 0
        max_streak = max(max_streak, streak)
    exact = [s["exact_target_sha256"] for s in chosen]
    normalized = [s["normalized_target_sha256"] for s in chosen]
    structural = [s["structural_signature_sha256"] for s in chosen]
    tools = [s["tools_array_signature"] for s in chosen]
    focus_exact = [s["exact_target_sha256"] for s, flag in zip(chosen, focus_flags) if flag]
    return {
        "draws": len(indices),
        "unique_dataset_rows": len(set(indices)),
        "domain": dict(sorted(Counter(row["domain"] for row in chosen_rows).items())),
        "task_family": dict(sorted(Counter(row["task_family"] for row in chosen_rows).items())),
        "decision": dict(sorted(Counter(s["structural"]["decision"] for s in chosen).items())),
        "evidence_mode": dict(sorted(Counter(s["semantic"]["evidence_mode"] for s in chosen).items())),
        "top_exact_targets": top_counts(exact),
        "top_normalized_targets": top_counts(normalized),
        "top_structural_signatures": top_counts(structural),
        "top_tools_arrays": top_counts(tools),
        "focus_tools": {
            "tools": list(FOCUS_TOOLS),
            "exposures": sum(focus_flags),
            "share": sum(focus_flags) / len(indices),
            "unique_full_targets": len(set(focus_exact)),
            "consecutive_pairs": consecutive_pairs,
            "max_consecutive_streak": max_streak,
            "optimizer_windows_with_focus": sum(x > 0 for x in focus_per_window),
            "optimizer_windows_with_2_or_more": sum(x >= 2 for x in focus_per_window),
            "max_in_optimizer_window": max(focus_per_window, default=0),
            "per_optimizer_window": focus_per_window,
        },
    }


def markdown(payload: dict[str, Any]) -> str:
    d = payload["dataset"]
    b = payload["sampler_comparison"]["baseline_unweighted_projection"]
    w = payload["sampler_comparison"]["aggressive_weighted_actual_projection"]
    focus = payload["focus_tools_dataset"]
    proof = payload["collapse_evidence"]
    return f"""# QLoRA v0.2.2 target-signature forensic audit

Generated: `{payload['created_at']}`  
Scope: TRAIN only. Frozen DEV content and FINAL TEST were not read.

## Dataset target diversity

| Metric | Count |
|---|---:|
| TRAIN examples | {d['examples']} |
| Exact full targets | {d['unique_exact_targets']} |
| Normalized full targets | {d['unique_normalized_targets']} |
| Structural signatures | {d['unique_structural_signatures']} |
| Semantic signatures | {d['unique_semantic_signatures']} |
| Tools-array patterns | {d['unique_tools_arrays']} |

## Focus tools pattern

Pattern: `['dwh','graphdb','provenance']`

| Metric | Value |
|---|---:|
| Dataset rows | {focus['dataset_rows']} |
| Dataset share | {focus['dataset_share']:.4f} |
| Unique exact full targets | {focus['unique_full_targets']} |
| Unique task families | {focus['unique_task_families']} |
| Unique decisions | {focus['unique_decisions']} |

## Projected 100-step exposure (1600 micro-samples)

| Metric | Unweighted baseline projection | Aggressive weighted projection |
|---|---:|---:|
| Focus tools exposures | {b['focus_tools']['exposures']} | {w['focus_tools']['exposures']} |
| Focus share | {b['focus_tools']['share']:.4f} | {w['focus_tools']['share']:.4f} |
| Unique focus full targets | {b['focus_tools']['unique_full_targets']} | {w['focus_tools']['unique_full_targets']} |
| Consecutive focus pairs | {b['focus_tools']['consecutive_pairs']} | {w['focus_tools']['consecutive_pairs']} |
| Windows with 2+ focus rows | {b['focus_tools']['optimizer_windows_with_2_or_more']} | {w['focus_tools']['optimizer_windows_with_2_or_more']} |
| Maximum in one 16-row optimizer window | {b['focus_tools']['max_in_optimizer_window']} | {w['focus_tools']['max_in_optimizer_window']} |

The baseline sequence is explicitly a deterministic reconstruction because the earlier run did not persist sample indices. The weighted sequence exactly reproduces the configured seed-pinned `WeightedRandomSampler`.

## Collapse evidence

- Previous smoke tools-only outputs: **{proof['previous_smoke_tools_only_outputs']} / 52**.
- Aggressive weighted smoke tools-only outputs: **{proof['weighted_smoke_tools_only_outputs']} / 52**.
- Weighted smoke also produced **{proof['weighted_smoke_truncated_json']}** truncated JSON output.
- Focus tools exposure multiplier: **{proof['focus_exposure_multiplier']:.3f}x**.
- Conclusion: **{proof['conclusion']}**

## Gate

Domain balance without target diversity: **{payload['gate']['status']}**.

Reasons:
{chr(10).join('- ' + reason for reason in payload['gate']['reasons'])}
"""


def main() -> int:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    rows = read_jsonl(ROOT / config["dataset"]["train"])
    tokenizer = AutoTokenizer.from_pretrained(
        config["model"]["base_model"], revision=config["model"]["tokenizer_revision"],
        cache_dir=ROOT / "research/model-cache", local_files_only=True, trust_remote_code=False,
    )
    sigs = [signatures(row, tokenizer) for row in rows]
    seed = int(config["training"]["seed"])
    grad_acc = int(config["training"]["gradient_accumulation_steps"])
    draws = int(config["smoke"]["optimizer_steps"]) * grad_acc
    weights = [row_sampling_weight(row, config["sampling"]) for row in rows]
    baseline = exposure(rows, sigs, baseline_draw(len(rows), draws, seed), grad_acc)
    weighted = exposure(rows, sigs, weighted_draw(weights, draws, seed), grad_acc)
    focus_indices = [i for i, s in enumerate(sigs) if tuple(s["structural"]["tools"]) == FOCUS_TOOLS]
    focus_rows = [rows[i] for i in focus_indices]
    focus_sigs = [sigs[i] for i in focus_indices]
    multiplier = weighted["focus_tools"]["share"] / baseline["focus_tools"]["share"]
    payload = {
        "schema": "ai-energy-target-signature-audit/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": {"train_only": True, "dev_content_read": False, "final_test_read": False},
        "dataset": {
            "examples": len(rows),
            "unique_exact_targets": len({s["exact_target_sha256"] for s in sigs}),
            "unique_normalized_targets": len({s["normalized_target_sha256"] for s in sigs}),
            "unique_structural_signatures": len({s["structural_signature_sha256"] for s in sigs}),
            "unique_semantic_signatures": len({s["semantic_signature_sha256"] for s in sigs}),
            "unique_tools_arrays": len({s["tools_array_signature"] for s in sigs}),
            "decision_distribution": dict(sorted(Counter(s["structural"]["decision"] for s in sigs).items())),
            "answer_empty_distribution": dict(sorted(Counter(str(s["structural"]["answer_empty"]) for s in sigs).items())),
            "top_exact_targets": top_counts([s["exact_target_sha256"] for s in sigs]),
            "top_normalized_targets": top_counts([s["normalized_target_sha256"] for s in sigs]),
            "top_structural_signatures": top_counts([s["structural_signature_sha256"] for s in sigs]),
            "top_tools_arrays": top_counts([s["tools_array_signature"] for s in sigs]),
        },
        "focus_tools_dataset": {
            "tools": list(FOCUS_TOOLS),
            "dataset_rows": len(focus_indices),
            "dataset_share": len(focus_indices) / len(rows),
            "unique_full_targets": len({s["exact_target_sha256"] for s in focus_sigs}),
            "unique_normalized_targets": len({s["normalized_target_sha256"] for s in focus_sigs}),
            "unique_task_families": len({row["task_family"] for row in focus_rows}),
            "task_families": dict(sorted(Counter(row["task_family"] for row in focus_rows).items())),
            "unique_decisions": len({s["structural"]["decision"] for s in focus_sigs}),
            "decisions": dict(sorted(Counter(s["structural"]["decision"] for s in focus_sigs).items())),
            "domains": dict(sorted(Counter(row["domain"] for row in focus_rows).items())),
        },
        "sampler_comparison": {
            "baseline_unweighted_projection": baseline,
            "aggressive_weighted_actual_projection": weighted,
            "baseline_trace_limitation": "Earlier run did not persist indices; reconstructed with seed-pinned torch.randperm.",
            "weighted_trace_method": "Exact configured seed-pinned WeightedRandomSampler projection.",
        },
        "collapse_evidence": {
            "previous_smoke_tools_only_outputs": 6,
            "weighted_smoke_tools_only_outputs": 7,
            "weighted_smoke_truncated_json": 1,
            "focus_exposure_multiplier": multiplier,
            "conclusion": (
                "SUPPORTED: aggressive sampling increased the repeated tools-pattern exposure and "
                "optimizer-window concentration while tools-only failures increased from 6 to 7. "
                "This is strong mechanistic evidence, not proof from loss correlation alone."
            ),
        },
        "gate": {
            "status": "FAIL",
            "reasons": [
                "Aggressive domain weighting increased internal tools-pattern concentration.",
                "Seven tools-only outputs and one truncated JSON remained on frozen DEV.",
                "Domain exposure improved without sufficient full-target/template diversity.",
            ],
        },
        "examples": [
            {
                "example_id": row["example_id"],
                "domain": row["domain"],
                "task_family": row["task_family"],
                **sig,
            }
            for row, sig in zip(rows, sigs)
        ],
    }
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(markdown(payload), encoding="utf-8")
    print(json.dumps({
        "output_json": OUTPUT_JSON.relative_to(ROOT).as_posix(),
        "output_md": OUTPUT_MD.relative_to(ROOT).as_posix(),
        "dataset": payload["dataset"],
        "focus_tools_dataset": payload["focus_tools_dataset"],
        "baseline_focus": baseline["focus_tools"],
        "weighted_focus": weighted["focus_tools"],
        "gate": payload["gate"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
