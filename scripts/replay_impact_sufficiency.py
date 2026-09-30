"""Replay a captured retrieval bundle through current deterministic sufficiency code."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent_hub.adaptive_evidence import (  # noqa: E402
    EvidenceRequirementAnalyzer,
    EvidenceSufficiencyController,
    as_json,
    evidence_items_from_bundle,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = json.loads(args.input.read_text(encoding="utf-8"))
    analysis = EvidenceRequirementAnalyzer().analyze(source["query"], source.get("intent") or {})
    requirements = analysis["requirements"]
    bundle = {
        "dwh": {
            "sql_results": (source.get("dwh") or {}).get("sql_results") or [],
            "sql_failures": (source.get("dwh") or {}).get("sql_failures") or [],
        },
        "graph": source.get("graph") or {},
    }
    items = evidence_items_from_bundle(requirements, bundle)
    coverage = EvidenceSufficiencyController().evaluate(
        requirements,
        items,
        out_of_domain=bool(analysis.get("out_of_domain")),
    )
    artifact = {
        "schema": "ai-energy-impact-sufficiency-replay/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "query": source["query"],
        "source_artifact": args.input.as_posix(),
        "same_retrieval_bundle": True,
        "row_counts": (source.get("dwh") or {}).get("row_counts") or {},
        "before": {
            "requirements": source.get("requirements") or [],
            "evidence_items": source.get("evidence_items") or [],
            "coverage": source.get("coverage") or {},
            "backend_decision": source.get("backend_decision"),
        },
        "after": {
            "requirements": as_json(requirements),
            "evidence_items": as_json(items),
            "coverage": as_json(coverage),
            "backend_decision": coverage.decision.value,
        },
        "root_cause": {
            "primary": "SUFFICIENCY_ERROR",
            "secondary": ["EVIDENCE_FILTER_ERROR", "EVIDENCE_COMPRESSION_ERROR"],
            "first_divergence": (
                "Generic daily discharge and invalid association rows were bound to ENTITY/NUMERIC; "
                "the requirement set had no impact-specific analytical requirement."
            ),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "artifact": args.output.as_posix(),
        "before_decision": artifact["before"]["backend_decision"],
        "after_decision": artifact["after"]["backend_decision"],
        "row_counts": artifact["row_counts"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
