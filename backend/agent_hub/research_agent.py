"""Bounded Claude research loop over safe, read-only platform tools."""
from __future__ import annotations

import json
from typing import Any

from .db import list_reports
from .profiler import platform_snapshot, source_coverage
from .prompts.claude_system import claude_synthesis_system
from .providers import AnthropicDecisionProvider
from .retrieval import (
    data_catalog,
    describe_dataset,
    graph_neighborhood,
    graph_schema,
    run_readonly_sparql,
    run_readonly_sql,
    search_graph,
)
from .water_tools import WaterToolContext, execute_water_tool, water_tool_schemas


WATER_TOOL_NAMES = frozenset(schema["name"] for schema in water_tool_schemas())


RESEARCH_TASK_PROMPT = """
You are the user-facing AI-Su research agent for the Ile-Balkhash basin.

Use the provided read-only tools to answer the user's actual question. You may
plan and perform up to five tool rounds. Inspect the data catalog before saying
that a metric is unavailable. Combine DWH and Knowledge Graph evidence when it
materially improves the answer. Never issue arbitrary mutations.

If a tool returns relevant rows, use them. Do not return a generic fallback,
"no evidence retrieved", or unrelated statistics when relevant rows exist.
Answer every part of a multi-part question. For ranking, comparison and time
series questions, calculate from returned rows rather than guessing.

For surface-water-area dynamics use analyze_surface_water_area. Treat prepared
SURFACE_AREA_ANALYSES_JSON as authoritative deterministic evidence. Always state
the exact AOI scope, observed/requested dates, missing months, processing and
scientific quality. A representative lake sample is NOT full lake area. For Ile
a bounded river corridor is NOT the full river/delta. Do not claim a three-year
trend from two snapshots, a causal effect, or a change in water volume. Discuss
same-month year-on-year comparisons separately from endpoint differences.

The response must contain these sections in this order:

# Ответ
A complete factual answer in the user's language, with concrete names, values,
periods and units present in tool results.

# Технические детали
Briefly identify the datasets/graph evidence used, coverage limitations and
what additional evidence would be required for unsupported claims. Keep
implementation details secondary to the factual answer.

For impact questions, topology plus discharge observations does not prove
impact. State statistical or causal conclusions only when valid paired metrics
or a source-backed analytical result is present. Missing values are not zero.

For weather forecasts, hazard probabilities, or 24-72h hydropower generation
forecasts, use get_ml_weather_forecast and get_ml_hydropower_forecast. ALWAYS
clearly mark their outputs as ML/DL model forecasts (AI-SU Hybrid Weather
Fusion v4.0 ULTIMATE: CatBoost + LightGBM + XGBoost + MoE + ResNet), explicitly
separate them from observed Kazhydromet / DWH ground-truth measurements, cite
uncertainty (±MAE, P10/P50/P90 quantiles, or hazard probability %), and warn
the user not to treat ML predictions as absolute truth or official dispatch orders.

For geospatial site screening (e.g. finding diversion mini-HPP sites by head,
power, LCOE, or protected-area exclusion), use spatial_site_query to produce a
GeoJSON FeatureCollection that can be opened directly on the map. For multi-hop
river/HPP/reservoir/gauge graph chains, use traverse_knowledge_graph with a
whitelisted ontology relation_path instead of writing raw SPARQL.
""".strip()


def _report_context(user_id: int | None, limit: int) -> dict[str, Any]:
    rows = list_reports(user_id=user_id, limit=max(1, min(int(limit), 10)))
    return {
        "reports": [
            {
                "id": row.get("id"),
                "report_type": row.get("report_type"),
                "title": row.get("title"),
                "summary": row.get("summary"),
                "generated_at": row.get("generated_at"),
                "status": row.get("status"),
            }
            for row in rows
        ]
    }


def _execute_tool(name: str, inputs: dict[str, Any], *, user_id: int | None) -> Any:
    if name in WATER_TOOL_NAMES:
        return execute_water_tool(
            name,
            inputs,
            context=WaterToolContext(user_id=user_id, tenant_id="ai-su"),
        )
    if name == "get_data_catalog":
        return data_catalog(
            search=str(inputs.get("search") or ""),
            include_counts=bool(inputs.get("include_counts", False)),
        )
    if name == "describe_dataset":
        return describe_dataset(str(inputs.get("dataset") or ""))
    if name == "run_readonly_sql":
        return run_readonly_sql(
            str(inputs.get("sql") or ""), limit=int(inputs.get("limit") or 200)
        )
    if name == "get_graph_schema":
        return graph_schema()
    if name == "search_graph":
        return search_graph(
            str(inputs.get("query") or ""), limit=int(inputs.get("limit") or 80)
        )
    if name == "get_graph_neighborhood":
        return graph_neighborhood(
            str(inputs.get("iri") or ""),
            limit=int(inputs.get("limit") or 120),
            include_provenance=bool(inputs.get("include_provenance", False)),
        )
    if name == "run_readonly_sparql":
        return run_readonly_sparql(
            str(inputs.get("query") or ""), limit=int(inputs.get("limit") or 200)
        )
    if name == "get_platform_snapshot":
        return platform_snapshot()
    if name == "get_source_coverage":
        return source_coverage()
    if name == "get_recent_reports":
        return _report_context(user_id, int(inputs.get("limit") or 5))
    raise ValueError(f"Unsupported research tool: {name}")


def _result_count(result: Any) -> int | None:
    if not isinstance(result, dict):
        return None
    for key in ("row_count", "dataset_count", "count"):
        value = result.get(key)
        if isinstance(value, int):
            return value
    for key in ("rows", "results", "reports", "bindings"):
        value = result.get(key)
        if isinstance(value, list):
            return len(value)
    return None


def run_claude_research(
    question: str,
    *,
    user_id: int | None,
    runtime: Any,
    provider_factory=AnthropicDecisionProvider,
    water_context: dict[str, Any] | None = None,
    surface_area_analyses: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    provider = provider_factory(
        model=getattr(runtime, "model", None),
        api_key=getattr(runtime, "api_key", None),
    )
    evidence: list[dict[str, Any]] = []

    def runner(name: str, inputs: dict[str, Any]) -> Any:
        try:
            result = _execute_tool(name, inputs, user_id=user_id)
        except Exception as exc:
            evidence.append(
                {
                    "evidence_id": f"T{len(evidence) + 1}",
                    "tool": name,
                    "input": inputs,
                    "status": "ERROR",
                    "error_type": type(exc).__name__,
                }
            )
            raise
        evidence.append(
            {
                "evidence_id": f"T{len(evidence) + 1}",
                "tool": name,
                "input": inputs,
                "status": "SUCCESS",
                "result_count": _result_count(result),
                "result": result,
            }
        )
        return result

    context_instruction = ""
    if water_context:
        context_instruction = (
            "\n\nMAP_SELECTION_CONTEXT_JSON (validated identifiers only; use bounded tools to retrieve facts):\n"
            + json.dumps(water_context, ensure_ascii=False, separators=(",", ":"))
        )
    if surface_area_analyses:
        compact = [{**{key: item.get(key) for key in ("entity_id", "label", "start", "end", "state", "warnings", "methodology")},
                    "series": [{key: series.get(key) for key in ("series_id", "scope", "summary", "monthly", "seasonal_comparisons")}
                               for series in item.get("series") or []]} for item in surface_area_analyses]
        context_instruction += "\n\nSURFACE_AREA_ANALYSES_JSON:\n" + json.dumps(compact, ensure_ascii=False)
    report, provider_meta = provider.generate(
        question=question,
        system_prompt=claude_synthesis_system(RESEARCH_TASK_PROMPT + context_instruction),
        tool_runner=runner,
    )
    if not report.strip():
        raise RuntimeError("CLAUDE_RESEARCH_EMPTY_OUTPUT")
    if "# Ответ" not in report:
        report = "# Ответ\n\n" + report.strip()
    if "# Технические детали" not in report:
        used = [item for item in evidence if item["status"] == "SUCCESS"]
        summary = ", ".join(
            f"{item['tool']} ({item.get('result_count', 'n/a')})" for item in used
        ) or "релевантные tool results отсутствуют"
        report += f"\n\n# Технические детали\n\nИспользованные инструменты: {summary}."

    successful = [item for item in evidence if item["status"] == "SUCCESS"]
    errors = [item for item in evidence if item["status"] == "ERROR"]
    useful = [item for item in successful if item.get("result_count") not in {0}]
    decision = "ANSWER" if useful and not errors else "PARTIAL"
    if surface_area_analyses and any(item.get("state") != "COMPLETE" for item in surface_area_analyses):
        decision = "PARTIAL"
    saved_evidence = {"agentic_tools": evidence}
    if surface_area_analyses:
        saved_evidence["surface_area_analyses"] = surface_area_analyses
    return {
        "report": report,
        "decision_state": decision,
        "demand": {"question": question, "intent": "LLM_RESEARCH_AGENT"},
        "evidence": saved_evidence,
        "metadata": {
            "architecture": "bounded_llm_tool_loop",
            "max_tool_rounds": 5,
            "synthesis": {
                **provider_meta,
                "provider_requested": "claude",
                "provider_effective": "anthropic",
            },
            "tool_call_count": len(evidence),
            "successful_tool_count": len(successful),
            "claim_validation": "read_only_tool_evidence_trace",
        },
    }
