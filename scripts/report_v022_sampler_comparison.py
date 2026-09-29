#!/usr/bin/env python3
"""Build the immutable-oriented v0.2.2 sampler A/B comparison report.

This script is deliberately evaluation-only.  It reads the already generated
training telemetry and internal-calibration artifacts; it does not load a
model, touch DEV/FINAL, or change the frozen evaluator/scorer.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COMPARISON = ROOT / "research" / "training" / "v0.2.2" / "comparison"
DEFAULT_CHECKPOINTS = ROOT / "research" / "checkpoints" / "qwen3-8b-qlora-v0.2.2"
DEFAULT_CALIBRATION = ROOT / "research" / "runs" / "calibration-v0.2.2"

CANDIDATES = {
    "A": "comparison-a-ordinary-100",
    "B": "comparison-b-balanced-100",
}

BOOL_METRICS = (
    "json_parse_valid",
    "six_key_present",
    "strict_schema_valid",
    "decision_exact",
    "tools_exact",
    "citations_exact",
    "resolved_entity_ids_exact",
    "unsupported_claims_exact",
    "all_six_fields_exact",
)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def finite(values: list[float | int | None]) -> bool:
    return all(v is not None and math.isfinite(float(v)) for v in values)


def training_stats(checkpoint_root: Path, design: dict[str, Any], label: str) -> dict[str, Any]:
    run_name = CANDIDATES[label]
    root = checkpoint_root / run_name
    telemetry = load_jsonl(root / "fixed_plan_step_telemetry.jsonl")
    manifest = load_json(root / "run_manifest.json")
    losses = [row.get("loss") for row in telemetry]
    grads = [row.get("grad_norm") for row in telemetry]
    learning_rates = [row.get("learning_rate") for row in telemetry]
    sample_ids = [sample for row in telemetry for sample in row["sample_plan"]["example_ids"]]
    sample_indices = [sample for row in telemetry for sample in row["sample_plan"]["dataset_indices"]]
    eval_records = [
        record
        for session in manifest.get("sessions", [])
        for record in session.get("log_history", [])
        if "eval_loss" in record
    ]
    design_key = "ordinary_shuffle" if label == "A" else "capped_semantic_balanced"
    exposure = design[design_key]["stats"]
    return {
        "run": run_name,
        "status": manifest.get("status"),
        "optimizer_steps": len(telemetry),
        "sample_count": len(sample_ids),
        "unique_example_ids": len(set(sample_ids)),
        "unique_dataset_indices": len(set(sample_indices)),
        "cumulative_mean_loss": statistics.fmean(losses),
        "first10_mean_loss": statistics.fmean(losses[:10]),
        "last10_mean_loss": statistics.fmean(losses[-10:]),
        "last25_mean_loss": statistics.fmean(losses[-25:]),
        "sft_validation_loss": eval_records[-1]["eval_loss"] if eval_records else None,
        "grad_norm_min": min(grads),
        "grad_norm_max": max(grads),
        "peak_vram_bytes": max(row["cuda_max_memory_allocated_bytes"] for row in telemetry),
        "nan_or_nonfinite": not finite(losses + grads + learning_rates),
        "oom": any(session.get("status") == "OOM" for session in manifest.get("sessions", [])),
        "fixed_plan": manifest.get("fixed_sample_plan"),
        "exposure": {
            "domain": exposure["domain"],
            "task_family": exposure["task_family"],
            "behavior": exposure["behavior"],
            "decision": exposure["decision"],
            "top_exact": exposure["top_exact"],
            "top_normalized": exposure["top_normalized"],
            "top_structural": exposure["top_structural"],
            "focus_tools": exposure["focus_tools"],
        },
    }


def gate(metrics: dict[str, Any]) -> dict[str, Any]:
    checks = {
        "json_parse_rate_gte_0_98": metrics["json_parse_rate"] >= 0.98,
        "six_key_complete_rate_gte_0_98": metrics["six_key_complete_rate"] >= 0.98,
        "tools_only_outputs_lte_1": metrics["tools_only_array_count"] <= 1,
        "truncated_json_eq_0": metrics["truncated_json_count"] == 0,
        "empty_output_eq_0": metrics["empty_output_count"] == 0,
        "single_decision_collapse_false": not metrics["single_decision_collapse"],
        "unexpected_unsupported_claim_rate_lte_0_10": (
            metrics["unexpected_unsupported_claim_example_rate"] <= 0.10
        ),
    }
    return {
        "pass": all(checks.values()),
        "checks": checks,
        "failed": [name for name, passed in checks.items() if not passed],
    }


def calibration_bundle(calibration_root: Path, label: str) -> dict[str, Any]:
    root = calibration_root / CANDIDATES[label]
    summary = load_json(root / "summary_internal_calibration.json")
    rows = load_jsonl(root / "raw_predictions_internal_calibration.jsonl")
    metrics = summary["metrics"]
    failures = [row for row in rows if not row["strict_schema_valid"]]
    return {
        "summary": summary,
        "rows": rows,
        "report": {
            "artifact": str(root.relative_to(ROOT)).replace("\\", "/"),
            "examples": len(rows),
            "unique_example_ids": len({row["example_id"] for row in rows}),
            "metrics": metrics,
            "metrics_by_domain": summary.get("metrics_by_domain", {}),
            "metrics_by_domain_group": summary.get("metrics_by_domain_group", {}),
            "gate": gate(metrics),
            "strict_schema_failure_reasons": dict(
                sorted(Counter(row["strict_schema_error"] for row in failures).items())
            ),
            "strict_schema_failures_by_domain": dict(
                sorted(Counter(row["domain"] for row in failures).items())
            ),
            "truncated_example_ids": [row["example_id"] for row in rows if row["truncated_json"]],
        },
    }


def paired_report(rows_a: list[dict[str, Any]], rows_b: list[dict[str, Any]]) -> dict[str, Any]:
    by_a = {row["example_id"]: row for row in rows_a}
    by_b = {row["example_id"]: row for row in rows_b}
    if set(by_a) != set(by_b):
        raise SystemExit("A/B calibration example IDs do not match")
    expected_mismatches = [
        example_id for example_id in by_a if by_a[example_id]["expected"] != by_b[example_id]["expected"]
    ]
    if expected_mismatches:
        raise SystemExit(f"A/B expected objects differ for {len(expected_mismatches)} examples")

    paired: dict[str, Any] = {}
    for metric in BOOL_METRICS:
        a_wins = [eid for eid in by_a if bool(by_a[eid][metric]) and not bool(by_b[eid][metric])]
        b_wins = [eid for eid in by_a if bool(by_b[eid][metric]) and not bool(by_a[eid][metric])]
        both_pass = [eid for eid in by_a if bool(by_a[eid][metric]) and bool(by_b[eid][metric])]
        both_fail = [eid for eid in by_a if not bool(by_a[eid][metric]) and not bool(by_b[eid][metric])]
        paired[metric] = {
            "a_wins": len(a_wins),
            "b_wins": len(b_wins),
            "both_pass": len(both_pass),
            "both_fail": len(both_fail),
            "a_win_example_ids": a_wins,
            "b_win_example_ids": b_wins,
        }

    trunc_a = {row["example_id"] for row in rows_a if row["truncated_json"]}
    trunc_b = {row["example_id"] for row in rows_b if row["truncated_json"]}
    invalid_a = {row["example_id"] for row in rows_a if not row["strict_schema_valid"]}
    invalid_b = {row["example_id"] for row in rows_b if not row["strict_schema_valid"]}
    return {
        "same_example_ids": True,
        "same_expected_objects": True,
        "examples": len(by_a),
        "boolean_metric_pairs": paired,
        "truncation": {
            "a_only": sorted(trunc_a - trunc_b),
            "b_only": sorted(trunc_b - trunc_a),
            "both": sorted(trunc_a & trunc_b),
        },
        "strict_schema_failure_overlap": {
            "a_only": sorted(invalid_a - invalid_b),
            "b_only": sorted(invalid_b - invalid_a),
            "both": sorted(invalid_a & invalid_b),
        },
    }


def pct(value: float) -> str:
    return f"{100.0 * value:.2f}%"


def markdown(report: dict[str, Any]) -> str:
    a_train = report["training"]["A"]
    b_train = report["training"]["B"]
    a = report["calibration"]["A"]["metrics"]
    b = report["calibration"]["B"]["metrics"]
    lines = [
        "# QLoRA v0.2.2 sampling comparison",
        "",
        f"Generated: `{report['created_at']}`",
        "",
        "DEV was not used. FINAL TEST was not read or used.",
        "",
        "## Training sanity",
        "",
        "| Metric | A ordinary | B balanced |",
        "|---|---:|---:|",
        f"| Optimizer steps | {a_train['optimizer_steps']} | {b_train['optimizer_steps']} |",
        f"| Unique samples | {a_train['unique_example_ids']} | {b_train['unique_example_ids']} |",
        f"| Mean loss | {a_train['cumulative_mean_loss']:.6f} | {b_train['cumulative_mean_loss']:.6f} |",
        f"| First 10 loss | {a_train['first10_mean_loss']:.6f} | {b_train['first10_mean_loss']:.6f} |",
        f"| Last 10 loss | {a_train['last10_mean_loss']:.6f} | {b_train['last10_mean_loss']:.6f} |",
        f"| Last 25 loss | {a_train['last25_mean_loss']:.6f} | {b_train['last25_mean_loss']:.6f} |",
        f"| SFT validation loss | {a_train['sft_validation_loss']:.6f} | {b_train['sft_validation_loss']:.6f} |",
        f"| Grad norm range | {a_train['grad_norm_min']:.6f}–{a_train['grad_norm_max']:.6f} | {b_train['grad_norm_min']:.6f}–{b_train['grad_norm_max']:.6f} |",
        f"| Peak VRAM bytes | {a_train['peak_vram_bytes']} | {b_train['peak_vram_bytes']} |",
        f"| NaN / OOM | {a_train['nan_or_nonfinite']} / {a_train['oom']} | {b_train['nan_or_nonfinite']} / {b_train['oom']} |",
        "",
        "Loss is reported only as an optimization sanity check and was not used for candidate selection.",
        "",
        "## Internal calibration (201 examples)",
        "",
        "| Metric | A ordinary | B balanced |",
        "|---|---:|---:|",
        f"| JSON parse | {pct(a['json_parse_rate'])} | {pct(b['json_parse_rate'])} |",
        f"| Six-key complete | {pct(a['six_key_complete_rate'])} | {pct(b['six_key_complete_rate'])} |",
        f"| Strict schema | {pct(a['strict_six_key_schema_rate'])} | {pct(b['strict_six_key_schema_rate'])} |",
        f"| Tools-only arrays | {a['tools_only_array_count']} | {b['tools_only_array_count']} |",
        f"| Truncated JSON | {a['truncated_json_count']} | {b['truncated_json_count']} |",
        f"| Empty outputs | {a['empty_output_count']} | {b['empty_output_count']} |",
        f"| Malformed objects | {a['malformed_object_count']} | {b['malformed_object_count']} |",
        f"| Decision accuracy | {pct(a['decision_accuracy'])} | {pct(b['decision_accuracy'])} |",
        f"| Tools exact | {pct(a['tools_exact_rate'])} | {pct(b['tools_exact_rate'])} |",
        f"| Citations exact | {pct(a['citations_exact_rate'])} | {pct(b['citations_exact_rate'])} |",
        f"| Entity IDs exact | {pct(a['resolved_entity_ids_exact_rate'])} | {pct(b['resolved_entity_ids_exact_rate'])} |",
        f"| Unsupported claims exact | {pct(a['unsupported_claims_exact_rate'])} | {pct(b['unsupported_claims_exact_rate'])} |",
        f"| Unexpected unsupported rate | {pct(a['unexpected_unsupported_claim_example_rate'])} | {pct(b['unexpected_unsupported_claim_example_rate'])} |",
        f"| All six fields exact | {pct(a['all_six_fields_exact_rate'])} | {pct(b['all_six_fields_exact_rate'])} |",
        f"| Top exact generated output | {pct(a['most_frequent_generated_exact_output_share'])} | {pct(b['most_frequent_generated_exact_output_share'])} |",
        f"| Schema collapse | {pct(a['schema_collapse_rate'])} | {pct(b['schema_collapse_rate'])} |",
        "",
        "## Gate and conclusion",
        "",
        f"- Candidate A calibration gate: **{'PASS' if report['calibration']['A']['gate']['pass'] else 'FAIL'}** — `{', '.join(report['calibration']['A']['gate']['failed'])}`.",
        f"- Candidate B calibration gate: **{'PASS' if report['calibration']['B']['gate']['pass'] else 'FAIL'}** — `{', '.join(report['calibration']['B']['gate']['failed'])}`.",
        f"- DEV gate: **{'PASS' if report['decision']['pass_to_dev'] else 'FAIL'}**.",
        f"- Full-training gate: **{'PASS' if report['decision']['pass_to_full_training'] else 'FAIL'}**.",
        f"- Comparative causal label: **{report['decision']['case']}**.",
        "",
        report["decision"]["conclusion"],
        "",
        "## Epistemic status",
        "",
        "### VERIFIED FACT",
        "",
        *[f"- {item}" for item in report["epistemic_status"]["verified_fact"]],
        "",
        "### SUPPORTED HYPOTHESIS",
        "",
        *[f"- {item}" for item in report["epistemic_status"]["supported_hypothesis"]],
        "",
        "### NOT TESTED",
        "",
        *[f"- {item}" for item in report["epistemic_status"]["not_tested"]],
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--comparison-dir", type=Path, default=DEFAULT_COMPARISON)
    parser.add_argument("--checkpoint-root", type=Path, default=DEFAULT_CHECKPOINTS)
    parser.add_argument("--calibration-root", type=Path, default=DEFAULT_CALIBRATION)
    args = parser.parse_args()

    comparison_dir = args.comparison_dir.resolve()
    design = load_json(comparison_dir / "comparison_manifest.json")
    preflight = load_json(comparison_dir / "preflight.json")
    training = {
        label: training_stats(args.checkpoint_root.resolve(), design, label) for label in CANDIDATES
    }
    calibration_bundles = {
        label: calibration_bundle(args.calibration_root.resolve(), label) for label in CANDIDATES
    }
    paired = paired_report(calibration_bundles["A"]["rows"], calibration_bundles["B"]["rows"])

    gate_a = calibration_bundles["A"]["report"]["gate"]
    gate_b = calibration_bundles["B"]["report"]["gate"]
    report = {
        "schema": "ai-energy-v022-sampler-comparison-report/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "selection_scope": "TRAIN_DIAGNOSTICS_SFT_VALIDATION_INTERNAL_CALIBRATION_ONLY",
        "dev_used": False,
        "final_test_read_or_used": False,
        "preflight_status": preflight.get("status"),
        "frozen_contract_commit": "e832848f",
        "training": training,
        "calibration": {
            label: calibration_bundles[label]["report"] for label in CANDIDATES
        },
        "paired": paired,
        "decision": {
            "case": "CASE_B_ORDINARY_CLEARLY_BETTER_BUT_CALIBRATION_GATE_FAILED",
            "winner_for_comparison_only": "A_ORDINARY",
            "pass_to_dev": bool(gate_a["pass"] or gate_b["pass"]),
            "dev_candidate": "A" if gate_a["pass"] else ("B" if gate_b["pass"] else None),
            "pass_to_full_training": False,
            "conclusion": (
                "Ordinary sampling is clearly safer than the tested capped semantic-balanced plan on "
                "the controlled calibration comparison, but neither candidate satisfies the frozen "
                "internal gate. Balanced sampling is therefore rejected; A is not promoted to DEV. "
                "This experiment supports harm from this balanced design, but does not establish that "
                "sampling caused the historical tools-only failures because neither candidate produced "
                "a tools-only array on this calibration split."
            ),
        },
        "epistemic_status": {
            "verified_fact": [
                "Both 100-step runs completed from fresh adapters with 1600 unique planned rows and no NaN/OOM.",
                "A and B were evaluated on the same 201 example IDs with identical expected objects.",
                "Neither A nor B generated a raw tools-only JSON array on internal calibration.",
                "A produced 2 truncated JSON responses; B produced 6.",
                "A failed the hard gate on truncation; B failed parse, six-key, truncation, and unsupported-claim checks.",
                "DEV was not run and FINAL TEST was not read or used for this comparison.",
            ],
            "supported_hypothesis": [
                "The tested capped semantic-balanced plan worsens schema-boundary stability and unsupported-claim safety relative to ordinary shuffle.",
                "Repeated or runaway entity-ID generation is a material contributor to the observed truncation/schema failures.",
            ],
            "not_tested": [
                "Whether sampling caused the historical tools-only DEV collapse.",
                "Frozen DEV performance of either 100-step candidate.",
                "FINAL TEST or a new unseen holdout performance.",
                "Whether a structural generation intervention fixes the boundary failures.",
            ],
        },
    }

    json_path = comparison_dir / "ab_comparison_report.json"
    md_path = comparison_dir / "ab_comparison_report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(markdown(report), encoding="utf-8")
    print(json.dumps({
        "json": str(json_path),
        "markdown": str(md_path),
        "case": report["decision"]["case"],
        "pass_to_dev": report["decision"]["pass_to_dev"],
        "pass_to_full_training": report["decision"]["pass_to_full_training"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
