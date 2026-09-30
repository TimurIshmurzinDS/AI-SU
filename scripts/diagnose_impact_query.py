"""Run and persist a read-only end-to-end trace for one impact query."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent_hub.decision_pipeline import AnthropicRuntime, DecisionPipeline  # noqa: E402


QUERY = "Каков импакт ГЭС на расход воды?"
DEFAULT_OUTPUT = ROOT / "research/diagnostics/hpp_discharge_impact_before.json"


class RecordingRuntime:
    provider = "anthropic"

    def __init__(self, delegate: AnthropicRuntime) -> None:
        self.delegate = delegate
        self.model = delegate.model
        self.calls: list[dict[str, Any]] = []

    @staticmethod
    def _kind(system: str, user: str) -> str:
        if "DecisionPlanner" in system:
            return "decision_planner"
        if "RetrievalPlanner" in system:
            return "retrieval_planner"
        if "scientific evidence synthesis layer" in system or "EVIDENCE_STATE" in user:
            return "decision_synthesis"
        return "other"

    def invoke(self, *, system: str, user: str, max_tokens: int):
        record = {
            "sequence": len(self.calls) + 1,
            "kind": self._kind(system, user),
            "system": system,
            "user": user,
            "max_tokens": max_tokens,
        }
        self.calls.append(record)
        try:
            response, metadata = self.delegate.invoke(
                system=system, user=user, max_tokens=max_tokens
            )
        except Exception as exc:
            record["error_type"] = type(exc).__name__
            record["error"] = str(exc)
            raise
        record["raw_response"] = response
        record["response_metadata"] = metadata
        return response, metadata

    def continue_text(self, **kwargs):
        record = {
            "sequence": len(self.calls) + 1,
            "kind": "decision_synthesis_continuation",
            "system": kwargs.get("system"),
            "user": kwargs.get("original_user"),
            "partial_answer": kwargs.get("partial_answer"),
            "max_tokens": kwargs.get("max_tokens"),
        }
        self.calls.append(record)
        try:
            response, metadata = self.delegate.continue_text(**kwargs)
        except Exception as exc:
            record["error_type"] = type(exc).__name__
            record["error"] = str(exc)
            raise
        record["raw_response"] = response
        record["response_metadata"] = metadata
        return response, metadata


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", default=QUERY)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--phase", default="BEFORE_SEMANTIC_SUFFICIENCY_FIX")
    args = parser.parse_args()
    runtime = RecordingRuntime(AnthropicRuntime(model=os.environ.get("CLAUDE_MODEL", "").strip()))
    pipeline = DecisionPipeline(runtime=runtime)
    result = pipeline.run(args.query)
    evidence = result.get("evidence") or {}
    dwh = evidence.get("dwh") or {}
    graph = evidence.get("graph") or {}
    adaptive = evidence.get("adaptive_evidence") or {}
    sql_results = dwh.get("sql_results") or []
    row_counts = {
        str(item.get("name") or f"query_{index + 1}"): int(
            (item.get("result") or {}).get("row_count") or 0
        )
        for index, item in enumerate(sql_results)
    }
    artifact = {
        "schema": "ai-energy-impact-query-diagnostic/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "phase": args.phase,
        "query": args.query,
        "frontend_request": {
            "method": "POST",
            "path": "/api/agent-hub/decision",
            "body": {"question": args.query},
        },
        "intent": result.get("demand"),
        "requirements": adaptive.get("requirements") or [],
        "retrieval_plan": adaptive.get("retrieval_plan") or {},
        "graph": {
            "search_results": graph.get("search_results") or [],
            "neighborhoods": graph.get("neighborhoods") or [],
            "sparql_results": graph.get("sparql_results") or [],
        },
        "dwh": {
            "selected_datasets": dwh.get("selected_dataset_descriptions") or [],
            "sql_results": sql_results,
            "sql_failures": dwh.get("sql_failures") or [],
            "row_counts": row_counts,
            "total_rows": sum(row_counts.values()),
        },
        "evidence_items": adaptive.get("evidence_items") or [],
        "coverage": adaptive.get("coverage") or {},
        "backend_decision": result.get("decision_state"),
        "provider_calls": runtime.calls,
        "synthesis_metadata": (result.get("metadata") or {}).get("synthesis"),
        "final_rendered_output": result.get("report"),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    artifact_path = args.output if args.output.is_absolute() else ROOT / args.output
    print(json.dumps({
        "artifact": artifact_path.relative_to(ROOT).as_posix(),
        "row_counts": row_counts,
        "total_rows": artifact["dwh"]["total_rows"],
        "requirements": artifact["requirements"],
        "backend_decision": artifact["backend_decision"],
        "provider_calls": [
            {
                "sequence": item["sequence"],
                "kind": item["kind"],
                "error_type": item.get("error_type"),
            }
            for item in runtime.calls
        ],
        "final_rendered_output": artifact["final_rendered_output"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
