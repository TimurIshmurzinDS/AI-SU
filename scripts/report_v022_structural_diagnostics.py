#!/usr/bin/env python3
"""Aggregate corrected v0.2.2 base/A/B structural diagnostics."""
from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = ROOT / "research/training/v0.2.2/comparison/structural_diagnostics"
FILES = {
    "BASE": "base_v2.json",
    "A_ORDINARY": "a_ordinary_v2.json",
    "B_BALANCED": "b_balanced_v2.json",
}


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def mean(values: list[float]) -> float:
    return statistics.fmean(values)


def error_class(error: str | None) -> str:
    if not error:
        return "VALID"
    if "DUPLICATE_RESOLVED_ENTITY_IDS" in error:
        return "DUPLICATE_RESOLVED_ENTITY_IDS"
    if "DUPLICATE_TOOLS" in error:
        return "DUPLICATE_TOOLS"
    if "JSONDecodeError" in error:
        return "JSON_DECODE_ERROR"
    if "INVALID_DECISION" in error:
        return "INVALID_DECISION"
    return "OTHER_SCHEMA_ERROR"


def summarize(artifact: dict[str, Any]) -> dict[str, Any]:
    rows = artifact["results"]
    first = [row["first_token_preference"] for row in rows]
    correct = [row["teacher_forcing"]["correct_six_key_target"] for row in rows]
    fragment = [row["teacher_forcing"]["tools_only_fragment"] for row in rows]
    unforced = [row["unforced_generation"] for row in rows]
    forced = [row["forced_object_start_generation"] for row in rows]
    position_names = tuple(correct[0]["position_nll"])
    return {
        "examples": len(rows),
        "selection_sha256": artifact["selection"]["selected_ids_sha256"],
        "first_token": {
            "object_token_id": first[0]["object_start_token_id"],
            "object_token": first[0]["object_start_token"],
            "array_token_id": first[0]["array_start_token_id"],
            "array_token": first[0]["array_start_token"],
            "object_minus_array_logit_mean": mean(
                [row["object_minus_array_logit"] for row in first]
            ),
            "object_minus_array_logit_min": min(
                row["object_minus_array_logit"] for row in first
            ),
            "object_preferred_count": sum(
                row["object_minus_array_logit"] > 0 for row in first
            ),
            "object_probability_mean": mean(
                [row["object_start_probability"] for row in first]
            ),
            "array_probability_mean": mean(
                [row["array_start_probability"] for row in first]
            ),
        },
        "teacher_forcing": {
            "correct_six_key_mean_token_nll": mean(
                [row["mean_token_nll"] for row in correct]
            ),
            "tools_only_fragment_mean_token_nll": mean(
                [row["mean_token_nll"] for row in fragment]
            ),
            "correct_target_lower_nll_count": sum(
                left["mean_token_nll"] < right["mean_token_nll"]
                for left, right in zip(correct, fragment, strict=True)
            ),
            "position_mean_nll": {
                position: mean(
                    [row["position_nll"][position]["mean_nll"] for row in correct]
                )
                for position in position_names
            },
        },
        "unforced_generation": {
            "strict_schema_valid_count": sum(row["strict_schema_valid"] for row in unforced),
            "object_started_count": sum(row["raw_response"].startswith("{") for row in unforced),
            "array_started_count": sum(row["raw_response"].startswith("[") for row in unforced),
            "max_token_invalid_count": sum(
                row["reached_max_new_tokens"] and not row["strict_schema_valid"]
                for row in unforced
            ),
            "error_classes": dict(sorted(Counter(
                error_class(row["strict_schema_error"])
                for row in unforced if not row["strict_schema_valid"]
            ).items())),
        },
        "forced_object_start_generation": {
            "strict_schema_valid_count": sum(row["strict_schema_valid"] for row in forced),
            "object_started_count": sum(row["raw_response"].startswith("{") for row in forced),
            "array_started_count": sum(row["raw_response"].startswith("[") for row in forced),
            "max_token_invalid_count": sum(
                row["reached_max_new_tokens"] and not row["strict_schema_valid"]
                for row in forced
            ),
            "error_classes": dict(sorted(Counter(
                error_class(row["strict_schema_error"])
                for row in forced if not row["strict_schema_valid"]
            ).items())),
        },
    }


def markdown(report: dict[str, Any]) -> str:
    summaries = report["summaries"]
    lines = [
        "# QLoRA v0.2.2 structural generation diagnostic",
        "",
        f"Generated: `{report['created_at']}`",
        "",
        "Scope: 11 internal-calibration prompts selected before model inspection: all eight A-or-B truncations plus all three shared strict-schema failures. DEV and FINAL TEST were not used.",
        "",
        "## Base/A/B results",
        "",
        "| Metric | Base | A ordinary | B balanced |",
        "|---|---:|---:|---:|",
    ]
    def values(path: tuple[str, ...]) -> list[Any]:
        result = []
        for label in FILES:
            value: Any = summaries[label]
            for key in path:
                value = value[key]
            result.append(value)
        return result

    table = [
        ("Object-vs-array logit margin, mean", ("first_token", "object_minus_array_logit_mean"), ".6f"),
        ("Object-vs-array logit margin, min", ("first_token", "object_minus_array_logit_min"), ".6f"),
        ("Object token preferred", ("first_token", "object_preferred_count"), "d"),
        ("Object token probability, mean", ("first_token", "object_probability_mean"), ".6f"),
        ("Array token probability, mean", ("first_token", "array_probability_mean"), ".6f"),
        ("Correct target mean token NLL", ("teacher_forcing", "correct_six_key_mean_token_nll"), ".6f"),
        ("Tools-only fragment mean token NLL", ("teacher_forcing", "tools_only_fragment_mean_token_nll"), ".6f"),
        ("Correct target lower NLL", ("teacher_forcing", "correct_target_lower_nll_count"), "d"),
        ("Unforced strict-valid", ("unforced_generation", "strict_schema_valid_count"), "d"),
        ("Unforced object-started", ("unforced_generation", "object_started_count"), "d"),
        ("Unforced array-started", ("unforced_generation", "array_started_count"), "d"),
        ("Unforced max-token invalid", ("unforced_generation", "max_token_invalid_count"), "d"),
        ("Forced `{` strict-valid", ("forced_object_start_generation", "strict_schema_valid_count"), "d"),
        ("Forced `{` max-token invalid", ("forced_object_start_generation", "max_token_invalid_count"), "d"),
    ]
    for title, path, spec in table:
        formatted = [format(value, spec) for value in values(path)]
        lines.append(f"| {title} | {formatted[0]} | {formatted[1]} | {formatted[2]} |")

    positions = summaries["BASE"]["teacher_forcing"]["position_mean_nll"]
    lines.extend([
        "",
        "## Teacher-forced schema-position NLL",
        "",
        "| Position | Base | A ordinary | B balanced |",
        "|---|---:|---:|---:|",
    ])
    for position in positions:
        current = [
            summaries[label]["teacher_forcing"]["position_mean_nll"][position]
            for label in FILES
        ]
        lines.append(
            f"| `{position}` | {current[0]:.6f} | {current[1]:.6f} | {current[2]:.6f} |"
        )
    lines.extend([
        "",
        "## Conclusion",
        "",
        report["conclusion"],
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
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    root = args.root.resolve()
    artifacts = {label: load(root / filename) for label, filename in FILES.items()}
    selection_hashes = {artifact["selection"]["selected_ids_sha256"] for artifact in artifacts.values()}
    generation_settings = {
        json.dumps(artifact["generation"], sort_keys=True) for artifact in artifacts.values()
    }
    if len(selection_hashes) != 1:
        raise SystemExit("SELECTION_HASH_MISMATCH")
    if len(generation_settings) != 1:
        raise SystemExit("GENERATION_SETTINGS_MISMATCH")
    summaries = {label: summarize(artifact) for label, artifact in artifacts.items()}
    report = {
        "schema": "ai-energy-v022-structural-generation-report/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "diagnostic_only": True,
        "dev_used": False,
        "final_test_read_or_used": False,
        "selection_sha256": selection_hashes.pop(),
        "same_generation_settings": True,
        "corrected_first_token_comparison": {
            "object_token_id": 4913,
            "object_token": '{"',
            "array_token_id": 1183,
            "array_token": '["',
            "reason": "Qwen merges the quote with the opening bracket; comparing isolated brace/bracket tokens is not the actual first-token choice.",
        },
        "summaries": summaries,
        "conclusion": (
            "The current failure is not an object-versus-array opening-token problem. "
            "A and B prefer and actually emit an object start on every selected prompt, and "
            "teacher forcing favors the complete six-key target over the tools-only fragment on "
            "11/11 prompts for all variants. Forcing a literal opening brace is not a sufficient "
            "repair. The observed failures occur later in autoregressive decoding, dominated by "
            "duplicate/runaway resolved_entity_ids and incomplete object termination."
        ),
        "epistemic_status": {
            "verified_fact": [
                "The corrected first-token comparison uses Qwen tokens 4913 (`{\"`) and 1183 (`[\"`).",
                "Base, A, and B prefer the object-start token over the array-start token on 11/11 selected prompts.",
                "A and B actually start unforced generation with a JSON object on 11/11 prompts; neither starts with an array.",
                "The correct complete target has lower mean teacher-forced token NLL than the tools-only fragment on 11/11 prompts for base, A, and B.",
                "Forcing `{` changes A strict-valid completions from 6/11 to 7/11 and B from 2/11 to 1/11; it does not remove the failure.",
                "A unforced failures comprise three duplicate-entity-ID objects and two truncated objects; B has three duplicate-entity-ID objects and six truncated objects in this selected set.",
                "DEV and FINAL TEST were not read or used.",
            ],
            "supported_hypothesis": [
                "The 100-step adapters overfit or destabilize entity-ID value generation despite learning the outer schema/key tokens.",
                "The capped semantic-balanced plan aggravates late-sequence entity-ID degeneration relative to ordinary shuffle.",
                "A next intervention should target value-copy/boundary stability as one controlled variable, not merely force an opening brace or diversify correct tools tuples.",
            ],
            "not_tested": [
                "A structural training intervention such as field-boundary weighting or schema/value-copy reinforcement.",
                "Whether a lower learning rate alone removes entity-ID degeneration.",
                "Frozen DEV performance of A or B, because neither passed calibration.",
                "FINAL TEST or a new unseen holdout.",
            ],
        },
        "next_gate": {
            "dev": "FAIL",
            "full_training": "FAIL",
            "reason": "NO_CANDIDATE_PASSED_INTERNAL_CALIBRATION",
            "next_permitted_work": "DESIGN_ONE_CONTROLLED_VALUE_COPY_OR_BOUNDARY_INTERVENTION; DO_NOT_RUN_DEV_OR_FULL_TRAINING",
        },
    }
    json_path = root / "structural_report.json"
    md_path = root / "structural_report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(markdown(report), encoding="utf-8")
    print(json.dumps({
        "json": str(json_path),
        "markdown": str(md_path),
        "selection_sha256": report["selection_sha256"],
        "dev_gate": report["next_gate"]["dev"],
        "full_training_gate": report["next_gate"]["full_training"],
    }, indent=2))


if __name__ == "__main__":
    main()
