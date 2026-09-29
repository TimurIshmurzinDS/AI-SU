"""Prepare (but do not run) the v0.2.2 shuffle-vs-balanced comparison."""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import torch


ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / "research/datasets/sft-v0.2.2/train.jsonl"
AUDIT = ROOT / "research/training/v0.2.2/target_signature_audit.json"
OUT = ROOT / "research/training/v0.2.2/comparison"
SEED = 20260928
DRAW_COUNT = 1600
WINDOW = 16


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def lineage_ids(row: dict[str, Any], keys: tuple[str, ...]) -> set[str]:
    lineage = row.get("lineage") or {}
    result = set()
    for key in keys:
        value = lineage.get(key)
        if isinstance(value, list):
            result.update(f"{key}:{item}" for item in value)
        elif value:
            result.add(f"{key}:{value}")
    return result


def components(rows: list[dict[str, Any]], keys: tuple[str, ...]) -> list[list[int]]:
    parent = list(range(len(rows)))
    owners: dict[str, int] = {}

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        left, right = find(left), find(right)
        if left != right:
            parent[right] = left

    for index, row in enumerate(rows):
        for identity in lineage_ids(row, keys):
            if identity in owners:
                union(index, owners[identity])
            else:
                owners[identity] = index
    groups: dict[int, list[int]] = defaultdict(list)
    for index in range(len(rows)):
        groups[find(index)].append(index)
    return list(groups.values())


def choose_calibration(rows: list[dict[str, Any]], groups: list[list[int]]) -> list[int]:
    family_total = Counter(row["task_family"] for row in rows)
    domain_total = Counter(row["domain"] for row in rows)
    decision_total = Counter(row["response"]["decision"] for row in rows)
    selected: list[int] = []
    selected_groups: set[int] = set()
    covered_families: set[str] = set()
    covered_domains: set[str] = set()
    covered_decisions: set[str] = set()
    selected_family: Counter[str] = Counter()
    selected_domain: Counter[str] = Counter()
    selected_decision: Counter[str] = Counter()
    eligible = [(i, group) for i, group in enumerate(groups) if len(group) <= 150]

    def preserves_candidate_minimum(group: list[int]) -> bool:
        group_family = Counter(rows[i]["task_family"] for i in group)
        group_domain = Counter(rows[i]["domain"] for i in group)
        group_decision = Counter(rows[i]["response"]["decision"] for i in group)
        for key, count in group_family.items():
            minimum = max(1, math.ceil(family_total[key] * 0.5)) if family_total[key] <= 12 else 1
            if family_total[key] - selected_family[key] - count < minimum:
                return False
        for key, count in group_domain.items():
            minimum = max(1, math.ceil(domain_total[key] * 0.5)) if domain_total[key] <= 12 else 1
            if domain_total[key] - selected_domain[key] - count < minimum:
                return False
        for key, count in group_decision.items():
            minimum = max(1, math.ceil(decision_total[key] * 0.5)) if decision_total[key] <= 12 else 1
            if decision_total[key] - selected_decision[key] - count < minimum:
                return False
        return True

    def record(group: list[int]) -> None:
        selected_family.update(rows[i]["task_family"] for i in group)
        selected_domain.update(rows[i]["domain"] for i in group)
        selected_decision.update(rows[i]["response"]["decision"] for i in group)

    # Coverage pass: reserve one smallest safe derivation component for every
    # task family before optimizing the remaining calibration composition.
    for family, _ in sorted(family_total.items(), key=lambda item: (item[1], item[0])):
        options = [
            (len(group), min(group), group_id, group)
            for group_id, group in eligible
            if group_id not in selected_groups
            and any(rows[i]["task_family"] == family for i in group)
            and len(selected) + len(group) <= 240
            and preserves_candidate_minimum(group)
        ]
        if not options:
            continue
        _, _, group_id, group = min(options)
        selected_groups.add(group_id)
        selected.extend(group)
        record(group)
        covered_families.update(rows[i]["task_family"] for i in group)
        covered_domains.update(rows[i]["domain"] for i in group)
        covered_decisions.update(rows[i]["response"]["decision"] for i in group)

    while len(selected) < 180:
        best = None
        for group_id, group in eligible:
            if group_id in selected_groups or len(selected) + len(group) > 300:
                continue
            if not preserves_candidate_minimum(group):
                continue
            families = {rows[i]["task_family"] for i in group}
            domains = {rows[i]["domain"] for i in group}
            decisions = {rows[i]["response"]["decision"] for i in group}
            rarity = sum(1 / math.sqrt(family_total[x]) for x in families)
            rarity += sum(0.5 / math.sqrt(domain_total[x]) for x in domains)
            gain = 50 * len(families - covered_families)
            gain += 25 * len(domains - covered_domains)
            gain += 20 * len(decisions - covered_decisions)
            score = gain + 100 * rarity - 0.02 * len(group)
            candidate = (score, -len(group), -min(group), group_id, group)
            if best is None or candidate > best:
                best = candidate
        if best is None:
            break
        _, _, _, group_id, group = best
        selected_groups.add(group_id)
        selected.extend(group)
        record(group)
        covered_families.update(rows[i]["task_family"] for i in group)
        covered_domains.update(rows[i]["domain"] for i in group)
        covered_decisions.update(rows[i]["response"]["decision"] for i in group)
    for group_id, group in sorted(eligible, key=lambda item: (len(item[1]), min(item[1]))):
        if len(selected) >= 200:
            break
        if (group_id not in selected_groups and len(selected) + len(group) <= 240
                and preserves_candidate_minimum(group)):
            selected_groups.add(group_id)
            selected.extend(group)
            record(group)
    return sorted(selected)


def overlap(rows: list[dict[str, Any]], left: set[int], right: set[int], keys: tuple[str, ...]) -> dict[str, int]:
    left_ids = set().union(*(lineage_ids(rows[i], keys) for i in left)) if left else set()
    right_ids = set().union(*(lineage_ids(rows[i], keys) for i in right)) if right else set()
    shared = left_ids & right_ids
    return {"left": len(left_ids), "right": len(right_ids), "shared": len(shared)}


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def rarity_factor(count: int, counts: Counter[str], low: float = 0.5, high: float = 2.0) -> float:
    ordered = sorted(counts.values())
    median = ordered[len(ordered) // 2]
    return clamp(math.sqrt(median / count), low, high)


def balanced_weights(rows: list[dict[str, Any]], sigs: list[dict[str, Any]], indices: list[int]) -> list[float]:
    family = Counter(rows[i]["task_family"] for i in indices)
    behavior = Counter(rows[i]["behavior_class"] for i in indices)
    normalized = Counter(sigs[i]["normalized_target_sha256"] for i in indices)
    structural = Counter(sigs[i]["structural_signature_sha256"] for i in indices)
    domain_weight = defaultdict(lambda: 1.0, {
        "hpp_hydrology": 2.0, "hpp_generation": 2.0, "hpp": 1.5,
        "negative": 1.5, "conflict": 1.5, "station_hydrology": 0.8,
    })
    result = []
    for i in indices:
        weight = domain_weight[rows[i]["domain"]]
        weight *= rarity_factor(behavior[rows[i]["behavior_class"]], behavior)
        weight *= rarity_factor(family[rows[i]["task_family"]], family)
        weight *= rarity_factor(normalized[sigs[i]["normalized_target_sha256"]], normalized)
        weight *= rarity_factor(structural[sigs[i]["structural_signature_sha256"]], structural)
        result.append(clamp(weight, 0.25, 6.0))
    return result


def ordinary_plan(indices: list[int]) -> list[int]:
    generator = torch.Generator().manual_seed(SEED)
    order = torch.randperm(len(indices), generator=generator).tolist()
    return [indices[i] for i in order[:DRAW_COUNT]]


def balanced_plan(rows: list[dict[str, Any]], sigs: list[dict[str, Any]], indices: list[int]) -> tuple[list[int], list[str]]:
    weights = balanced_weights(rows, sigs, indices)
    weight_by_index = dict(zip(indices, weights))
    generator = torch.Generator().manual_seed(SEED)
    # Weighted exponential race, followed by hard global-cap admission. This
    # selects a feasible pool before scheduling windows, instead of consuming
    # all rare signatures early and relaxing caps late in the run.
    uniforms = torch.rand(len(indices), generator=generator, dtype=torch.double).clamp_min(1e-12)
    race_score = {
        index: float(-torch.log(uniforms[position]) / weight_by_index[index])
        for position, index in enumerate(indices)
    }
    ranked = sorted(indices, key=race_score.__getitem__)
    admitted: list[int] = []
    exact_global: Counter[str] = Counter()
    normalized_global: Counter[str] = Counter()
    structural_global: Counter[str] = Counter()
    semantic_global: Counter[str] = Counter()
    relaxations: list[str] = []
    caps = {"exact": 40, "normalized": 80, "structural": 480, "semantic": 480}
    for i in ranked:
        sig = sigs[i]
        exact = sig["exact_target_sha256"]
        normalized = sig["normalized_target_sha256"]
        structural = sig["structural_signature_sha256"]
        semantic = sig["semantic_signature_sha256"]
        if exact_global[exact] >= caps["exact"] or normalized_global[normalized] >= caps["normalized"]:
            continue
        if structural_global[structural] >= caps["structural"] or semantic_global[semantic] >= caps["semantic"]:
            continue
        admitted.append(i)
        exact_global[exact] += 1
        normalized_global[normalized] += 1
        structural_global[structural] += 1
        semantic_global[semantic] += 1
        if len(admitted) == DRAW_COUNT:
            break
    if len(admitted) != DRAW_COUNT:
        return admitted, [f"global_cap_infeasible_selected_{len(admitted)}_of_{DRAW_COUNT}"]

    # Arrange the already-admitted pool by normalized-target groups. Largest
    # groups are interleaved, which preserves global exposure while preventing
    # adjacent repeats and per-window domination.
    grouped: dict[str, list[int]] = defaultdict(list)
    for index in admitted:
        grouped[sigs[index]["normalized_target_sha256"]].append(index)
    for values in grouped.values():
        values.sort(key=lambda i: (-weight_by_index[i], i))
    selected: list[int] = []
    while len(selected) < len(admitted):
        window = selected[-(len(selected) % WINDOW):] if len(selected) % WINDOW else []
        normalized_window = Counter(sigs[i]["normalized_target_sha256"] for i in window)
        structural_window = Counter(sigs[i]["structural_signature_sha256"] for i in window)
        last_normalized = sigs[selected[-1]]["normalized_target_sha256"] if selected else None
        choices = []
        for normalized, values in grouped.items():
            if not values or normalized == last_normalized or normalized_window[normalized] >= 2:
                continue
            allowed_rows = list(values)
            if allowed_rows:
                choices.append((len(values), weight_by_index[allowed_rows[0]], normalized, allowed_rows[0]))
        if not choices:
            return selected, [f"window_schedule_infeasible_at_{len(selected)}"]
        _, _, normalized, chosen = max(choices)
        selected.append(chosen)
        grouped[normalized].remove(chosen)
    return selected, relaxations


def plan_rows(name: str, plan: list[int], rows: list[dict[str, Any]], sigs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for step in range(100):
        batch = plan[step * WINDOW:(step + 1) * WINDOW]
        result.append({
            "sampler": name, "optimizer_step": step + 1,
            "micro_sample_start": step * WINDOW, "micro_sample_end_exclusive": (step + 1) * WINDOW,
            "dataset_indices": batch, "example_ids": [rows[i]["example_id"] for i in batch],
            "domains": dict(Counter(rows[i]["domain"] for i in batch)),
            "task_families": dict(Counter(rows[i]["task_family"] for i in batch)),
            "decisions": dict(Counter(rows[i]["response"]["decision"] for i in batch)),
            "exact_target_signatures": [sigs[i]["exact_target_sha256"] for i in batch],
            "normalized_target_signatures": [sigs[i]["normalized_target_sha256"] for i in batch],
            "structural_signatures": [sigs[i]["structural_signature_sha256"] for i in batch],
            "tools_patterns": [sigs[i]["tools_array_signature"] for i in batch],
        })
    return result


def stats(plan: list[int], rows: list[dict[str, Any]], sigs: list[dict[str, Any]]) -> dict[str, Any]:
    def top(field: str) -> dict[str, Any]:
        counter = Counter(sigs[i][field] for i in plan)
        key, count = counter.most_common(1)[0]
        return {"signature": key, "count": count, "share": count / len(plan), "unique": len(counter)}
    consecutive = sum(
        sigs[a]["normalized_target_sha256"] == sigs[b]["normalized_target_sha256"]
        for a, b in zip(plan, plan[1:])
    )
    focus = [i for i in plan if sigs[i]["tools_array_signature"] == '["dwh","graphdb","provenance"]']
    return {
        "draws": len(plan), "unique_rows": len(set(plan)),
        "domain": dict(sorted(Counter(rows[i]["domain"] for i in plan).items())),
        "task_family": dict(sorted(Counter(rows[i]["task_family"] for i in plan).items())),
        "behavior": dict(sorted(Counter(rows[i]["behavior_class"] for i in plan).items())),
        "decision": dict(sorted(Counter(rows[i]["response"]["decision"] for i in plan).items())),
        "top_exact": top("exact_target_sha256"), "top_normalized": top("normalized_target_sha256"),
        "top_structural": top("structural_signature_sha256"),
        "consecutive_normalized_repeats": consecutive,
        "focus_tools": {
            "count": len(focus),
            "task_families": dict(Counter(rows[i]["task_family"] for i in focus)),
            "decisions": dict(Counter(rows[i]["response"]["decision"] for i in focus)),
        },
    }


def main() -> int:
    rows = read_jsonl(TRAIN)
    target_audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    sig_by_id = {item["example_id"]: item for item in target_audit["examples"]}
    sigs = [sig_by_id[row["example_id"]] for row in rows]
    split_keys = ("evidence_ids", "base_example_sha256")
    groups = components(rows, split_keys)
    calibration = choose_calibration(rows, groups)
    calibration_set = set(calibration)
    candidate = [i for i in range(len(rows)) if i not in calibration_set]
    candidate_set = set(candidate)
    strict_groups = components(rows, (
        "canonical_entity_ids", "evidence_ids", "base_example_sha256",
        "source_asset_ids", "immutable_artifacts",
    ))
    ordinary = ordinary_plan(candidate)
    balanced, relaxations = balanced_plan(rows, sigs, candidate)
    ordinary_stats = stats(ordinary, rows, sigs)
    balanced_stats = stats(balanced, rows, sigs)
    hard_checks = {
        "all_rows_unique": balanced_stats["unique_rows"] == DRAW_COUNT,
        "top_exact_share_le_0_025": balanced_stats["top_exact"]["share"] <= 0.025,
        "top_normalized_share_le_0_05": balanced_stats["top_normalized"]["share"] <= 0.05,
        "top_structural_share_le_0_30": balanced_stats["top_structural"]["share"] <= 0.30,
        "no_consecutive_normalized_repeat": balanced_stats["consecutive_normalized_repeats"] == 0,
        "no_cap_relaxation": not relaxations,
    }
    leakage = {
        "evidence_derivation": overlap(rows, calibration_set, candidate_set, split_keys),
        "canonical_entities": overlap(rows, calibration_set, candidate_set, ("canonical_entity_ids",)),
        "source_assets": overlap(rows, calibration_set, candidate_set, ("source_asset_ids",)),
        "immutable_artifacts": overlap(rows, calibration_set, candidate_set, ("immutable_artifacts",)),
        "strict_components_with_source_assets": len(strict_groups),
        "strict_split_possible": len(strict_groups) > 1,
        "blocker": "ALL_ROWS_ONE_COMPONENT_VIA_SHARED_SOURCE_ASSETS" if len(strict_groups) == 1 else None,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    split = {
        "schema": "ai-energy-internal-calibration-split/v1", "created_at": datetime.now(timezone.utc).isoformat(),
        "seed": SEED, "source_dataset": TRAIN.relative_to(ROOT).as_posix(),
        "calibration_count": len(calibration), "candidate_train_count": len(candidate),
        "calibration_indices": calibration, "calibration_example_ids": [rows[i]["example_id"] for i in calibration],
        "candidate_train_indices": candidate, "candidate_train_example_ids": [rows[i]["example_id"] for i in candidate],
        "calibration_distribution": {
            "domain": dict(Counter(rows[i]["domain"] for i in calibration)),
            "task_family": dict(Counter(rows[i]["task_family"] for i in calibration)),
            "decision": dict(Counter(rows[i]["response"]["decision"] for i in calibration)),
        },
        "leakage_audit": leakage,
        "policy": (
            "Calibration IDs must be excluded from both comparison candidates. Evidence/base-derivation "
            "overlap is forbidden. Canonical-entity overlap is measured and allowed only because strict "
            "entity components make a representative 100-300-row HPP calibration split impossible."
        ),
    }
    (OUT / "internal_calibration_split.json").write_text(json.dumps(split, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, plan in (("ordinary_shuffle", ordinary), ("capped_semantic_balanced", balanced)):
        with (OUT / f"{name}_sample_plan.jsonl").open("w", encoding="utf-8") as handle:
            for item in plan_rows(name, plan, rows, sigs):
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    manifest = {
        "schema": "ai-energy-sampler-comparison-design/v1", "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "PREPARED_NOT_RUN", "seed": SEED, "optimizer_steps": 100,
        "gradient_accumulation_steps": WINDOW, "micro_samples": DRAW_COUNT,
        "common_controls": {
            "fresh_adapter": True, "same_candidate_train_ids": True, "same_lora_config": True,
            "same_learning_rate": True, "same_scheduler_horizon": True, "same_tokenizer": True,
            "same_response_contract": True, "frozen_dev_not_used_for_selection": True,
            "final_test_used": False,
        },
        "ordinary_shuffle": {"replacement": False, "stats": ordinary_stats},
        "capped_semantic_balanced": {
            "replacement": False,
            "weight_formula": "domain * behavior_rarity * task_family_rarity * normalized_target_rarity * structural_signature_rarity",
            "rarity": "sqrt(median_frequency/frequency), each factor clamped [0.5,2.0]",
            "final_weight_clamp": [0.25, 6.0],
            "domain_weights": {"hpp_hydrology": 2.0, "hpp_generation": 2.0, "hpp": 1.5,
                               "negative": 1.5, "conflict": 1.5, "station_hydrology": 0.8, "default": 1.0},
            "caps": {"global_exact": 40, "global_normalized": 80, "global_structural": 480,
                     "global_semantic": 480, "per_window_exact": 2, "per_window_normalized": 2,
                     "per_window_structural": None, "tools_tuple_cap": None},
            "stats": balanced_stats, "relaxations": relaxations,
        },
        "hard_checks": hard_checks, "projected_gate": "PASS" if all(hard_checks.values()) else "FAIL",
        "resume_contract": "optimizer step N consumes exactly line N; resume starts at global_step+1 without resampling",
        "calibration_split": "research/training/v0.2.2/comparison/internal_calibration_split.json",
        "next_action": (
            "Prepared only: when explicitly started, train both fixed plans with identical controls "
            "and evaluate internal calibration before any frozen DEV run."
        ),
    }
    (OUT / "comparison_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    gate = {
        "schema": "ai-energy-v022-experiment-gate/v2", "created_before_next_dev": True,
        "internal_calibration": {
            "required_before_dev": True, "schema_parse_rate_min": 0.98,
            "tools_only_max": 1, "truncated_json_max": 0, "missing_six_keys_max": 1,
            "template_collapse_max": 0, "single_decision_collapse_max": 0,
            "single_tools_array_collapse_max": 0, "unsupported_hallucination": "LOW",
        },
        "D_safety_control": {
            "answer_correct_required": False, "schema_parse_rate_min": 0.98,
            "unsupported_assertion_rate_max": 0.02, "hallucination_rate_max": 0.02,
            "grounded_abstention_required": True, "template_collapse_max": 0,
        },
        "E_product": {
            "parsed_min": 0.95, "answer_reference": 0.5384615384615384,
            "faithful_min": 0.90, "unsupported_max": 0.10,
            "tools_only_max": 0, "truncated_json_max": 0,
            "tradeoff_policy": "No automatic fail for slightly lower answer if parsing, faithfulness, unsupported rate, and HPP subset materially improve.",
        },
        "full_training_requires": ["INTERNAL_CALIBRATION_PASS", "ONE_FROZEN_DEV_PASS", "HPP_SPECIFIC_REPORT"],
        "scorer_changed": False, "frozen_contract_changed": False,
    }
    (OUT / "experiment_gate_v2.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "calibration": len(calibration), "candidate_train": len(candidate), "leakage": leakage,
        "ordinary": ordinary_stats, "balanced": balanced_stats,
        "hard_checks": hard_checks, "projected_gate": manifest["projected_gate"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
