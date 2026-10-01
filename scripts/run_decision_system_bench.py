"""Run the production Decision Agent planner benchmark (not research FINAL TEST)."""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from backend.agent_hub.semantic_planner import plan_with_local_llm  # noqa: E402
from backend.agent_hub.semantic_query_engine import _internal_tasks  # noqa: E402
from backend.agent_hub.system_bench import SYSTEM_BENCH  # noqa: E402


EQUIVALENT_OPERATIONS = {
    "LIST": {"LIST", "DESCRIBE", "OVERVIEW"},
    "RANK": {"RANK", "MAX"},
    "COMPARE": {"COMPARE", "TREND", "TIME_SERIES"},
    "OVERVIEW": {"OVERVIEW", "DESCRIBE", "LIST", "AGGREGATE", "TIME_SERIES", "COVERAGE"},
    "DATASET_PROFILE": {"DATASET_PROFILE", "OVERVIEW", "DESCRIBE"},
    "PROVENANCE": {"PROVENANCE", "LIST", "DESCRIBE"},
    "SPATIAL_LOOKUP": {"SPATIAL_LOOKUP", "COVERAGE"},
    "GAP_ANALYSIS": {"GAP_ANALYSIS", "COVERAGE"},
    "DESCRIBE": {"DESCRIBE", "LIST", "COUNT", "AGGREGATE", "SUM"},
}


def _operation_covered(expected: str, actual: set[str]) -> bool:
    return bool(EQUIVALENT_OPERATIONS.get(expected, {expected}) & actual)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", type=int, default=100)
    parser.add_argument("--seed", type=int, default=20261001)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--rerun-failures", type=Path)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    if args.rerun_failures:
        previous = json.loads(args.rerun_failures.read_text(encoding="utf-8"))
        failed_questions = {row["question"] for row in previous.get("rows", []) if not row.get("pass")}
        cases = [case for case in SYSTEM_BENCH if case.question in failed_questions]
    else:
        cases = rng.sample(SYSTEM_BENCH, min(max(args.sample, 1), len(SYSTEM_BENCH)))
    rows = []
    for index, case in enumerate(cases, 1):
        row = {"index": index, "category": case.category, "question": case.question}
        try:
            plan, meta = plan_with_local_llm(case.question)
            actual_operations = {task.operation for task in plan.subtasks}
            actual_subjects = {task.subject for task in plan.subtasks} | set(plan.domains)
            routes, unresolved = _internal_tasks(list(plan.subtasks))
            operation_pass = all(_operation_covered(value, actual_operations) for value in case.operations)
            subject_pass = case.subjects <= actual_subjects or (
                "hpp_hydrology" in case.subjects and "hpp_hydrology" in actual_subjects
            )
            route_pass = bool(routes) and not unresolved
            row.update({
                "operations": sorted(actual_operations), "subjects": sorted(actual_subjects),
                "routes": [task.semantic_type for task in routes], "unresolved": unresolved,
                "operation_pass": operation_pass, "subject_pass": subject_pass,
                "route_pass": route_pass, "pass": operation_pass and subject_pass and route_pass,
                "repair_used": plan.repair_used, "provider": plan.provider,
                "planner_contract": meta.get("contract"),
            })
        except Exception as exc:
            row.update({"pass": False, "error": type(exc).__name__, "detail": str(exc)[:300]})
        rows.append(row)
        print(f"[{index:03d}/{len(cases)}] {'PASS' if row['pass'] else 'FAIL'} {case.category}: {case.question}", flush=True)
    passed = sum(bool(row["pass"]) for row in rows)
    summary = {
        "seed": args.seed, "sample_size": len(rows), "passed": passed,
        "pass_rate": round(passed / len(rows), 4),
        "failures_by_category": dict(Counter(row["category"] for row in rows if not row["pass"])),
        "rows": rows,
    }
    print(json.dumps({key: value for key, value in summary.items() if key != "rows"}, ensure_ascii=False, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if summary["pass_rate"] >= 0.95 else 1


if __name__ == "__main__":
    raise SystemExit(main())
