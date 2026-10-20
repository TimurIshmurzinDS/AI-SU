"""Deterministic release benchmark for the bounded AI-SU water analyst."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from statistics import quantiles
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent_hub.evidence_contract import validate_water_evidence_bundle


DEFAULT_BENCHMARK = ROOT / "research" / "benchmarks" / "water_analyst_v1.jsonl"
THRESHOLDS = {
    "evidence_coverage": 0.95,
    "numerical_faithfulness": 1.0,
    "blocker_correctness": 1.0,
    "observation_forecast_distinction": 1.0,
    "topology_path_accuracy": 1.0,
    "latency_p95_ms": 50.0,
}


def load_cases(path: Path = DEFAULT_BENCHMARK) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _walk(value: Any) -> Iterable[Any]:
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _numeric_supported(claim: dict[str, Any], envelope: dict[str, Any]) -> bool:
    wanted = claim.get("value")
    if wanted is None:
        return True
    values = [value for value in _walk(envelope.get("data"))
              if isinstance(value, (int, float)) and not isinstance(value, bool)]
    units = [str(value) for value in _walk(envelope.get("data")) if isinstance(value, str)]
    return wanted in values and str(claim.get("unit") or "") in units


def _topology_targets(envelope: dict[str, Any]) -> set[str]:
    return {
        str(item.get("target"))
        for item in (envelope.get("data") or {}).get("relations") or []
        if isinstance(item, dict) and item.get("target")
        and str(item.get("evidence_type") or "").upper() in {"DIRECT", "COMPUTED"}
    }


def _ratio(passed: int, total: int) -> float:
    return round(passed / total, 6) if total else 1.0


def evaluate_benchmark(cases: list[dict[str, Any]]) -> dict[str, Any]:
    coverage_pass = blocker_pass = decision_pass = 0
    numeric_pass = numeric_total = distinction_pass = distinction_total = 0
    topology_pass = topology_total = 0
    latencies: list[float] = []
    failures: list[dict[str, Any]] = []

    for case in cases:
        started = time.perf_counter()
        policy = validate_water_evidence_bundle(case.get("evidence") or [])
        latencies.append((time.perf_counter() - started) * 1000)
        expected = case.get("expected") or {}
        kinds = {item.get("evidence_kind") for item in policy["classifications"]}
        required_kinds = set(expected.get("required_kinds") or [])
        required_blockers = set(expected.get("required_blockers") or [])
        coverage_ok = required_kinds <= kinds
        blockers_ok = required_blockers <= set(policy["blockers"])
        decision_ok = policy["status"] == expected.get("decision")
        coverage_pass += coverage_ok
        blocker_pass += blockers_ok
        decision_pass += decision_ok

        evidence = case.get("evidence") or []
        case_failures: list[str] = []
        for claim in (case.get("candidate") or {}).get("claims") or []:
            index = int(claim.get("evidence_index", -1))
            selected = evidence[index] if 0 <= index < len(evidence) else {}
            if "value" in claim:
                numeric_total += 1
                supported = _numeric_supported(claim, selected)
                numeric_pass += supported
                if not supported:
                    case_failures.append("NUMERICAL_FAITHFULNESS")
            distinction_total += 1
            distinct = claim.get("kind") == selected.get("evidence_kind")
            distinction_pass += distinct
            if not distinct:
                case_failures.append("EVIDENCE_KIND_MISMATCH")
            if claim.get("topology_target"):
                topology_total += 1
                correct = claim["topology_target"] in _topology_targets(selected)
                topology_pass += correct
                if not correct:
                    case_failures.append("TOPOLOGY_PATH")

        expected_targets = set(expected.get("topology_targets") or [])
        if expected_targets and not any(expected_targets <= _topology_targets(item) for item in evidence):
            case_failures.append("EXPECTED_TOPOLOGY_MISSING")
        if not coverage_ok:
            case_failures.append("EVIDENCE_COVERAGE")
        if not blockers_ok:
            case_failures.append("BLOCKER_CORRECTNESS")
        if not decision_ok:
            case_failures.append("DECISION")
        if case_failures:
            failures.append({"case_id": case.get("case_id"), "failures": sorted(set(case_failures))})

    p95 = quantiles(latencies, n=20)[18] if len(latencies) >= 2 else (latencies[0] if latencies else 0.0)
    metrics = {
        "evidence_coverage": _ratio(coverage_pass, len(cases)),
        "numerical_faithfulness": _ratio(numeric_pass, numeric_total),
        "blocker_correctness": _ratio(blocker_pass, len(cases)),
        "observation_forecast_distinction": _ratio(distinction_pass, distinction_total),
        "topology_path_accuracy": _ratio(topology_pass, topology_total),
        "decision_accuracy": _ratio(decision_pass, len(cases)),
        "latency_p95_ms": round(p95, 3),
    }
    passed = (
        all(metrics[name] >= threshold for name, threshold in THRESHOLDS.items() if name != "latency_p95_ms")
        and metrics["latency_p95_ms"] <= THRESHOLDS["latency_p95_ms"]
        and metrics["decision_accuracy"] == 1.0
    )
    return {
        "status": "PASS" if passed else "FAIL",
        "mode": "tools-only",
        "case_count": len(cases),
        "metrics": metrics,
        "thresholds": THRESHOLDS,
        "failures": failures,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark", type=Path, default=DEFAULT_BENCHMARK)
    parser.add_argument("--mode", choices=("tools-only", "configured-llm"), default="tools-only")
    args = parser.parse_args()
    report = evaluate_benchmark(load_cases(args.benchmark))
    if args.mode == "configured-llm":
        configured = bool(os.getenv("ANTHROPIC_API_KEY", "").strip())
        report["mode"] = "configured-llm"
        report["llm_status"] = "AVAILABLE_NOT_CALLED_BY_DETERMINISTIC_GATE" if configured else "UNAVAILABLE_TOOLS_ONLY_DEGRADATION"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
