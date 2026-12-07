from __future__ import annotations

import os
import re
import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .db import insert_report
from .decision_pipeline import DecisionPipeline
from .research_agent import run_claude_research
from backend.eo.surface_area import prepare_surface_area_attachments, surface_area_markdown


logger = logging.getLogger(__name__)


ALMATY_TZ = ZoneInfo(
    "Asia/Almaty"
)


def _summary(
    markdown: str,
) -> str:
    for raw in markdown.splitlines():
        line = re.sub(
            r"^#+\s*",
            "",
            raw,
        ).strip()

        if (
            line
            and not line.startswith(
                ("-", "*", "|")
            )
        ):
            return line[:600]

    return markdown.strip()[:600]


def _source_refs(
    evidence: dict[str, Any],
) -> list[dict[str, Any]]:
    refs: list[
        dict[str, Any]
    ] = []

    dwh = (
        evidence.get("dwh")
        or {}
    )

    for item in dwh.get(
        "selected_dataset_descriptions",
        [],
    ):
        if not isinstance(
            item,
            dict,
        ):
            continue

        dataset = item.get(
            "dataset"
        )

        if dataset:
            refs.append(
                {
                    "type": "dwh_dataset",
                    "dataset": dataset,
                }
            )

    for item in dwh.get(
        "sql_results",
        [],
    ):
        if not isinstance(
            item,
            dict,
        ):
            continue

        refs.append(
            {
                "type": "dwh_sql",
                "name": item.get(
                    "name"
                ),
                "purpose": item.get(
                    "purpose"
                ),
                "sql": item.get(
                    "sql"
                ),
                "row_count": (
                    (
                        item.get(
                            "result"
                        )
                        or {}
                    ).get(
                        "row_count"
                    )
                ),
            }
        )

    graph = (
        evidence.get("graph")
        or {}
    )

    for item in graph.get(
        "search_results",
        [],
    ):
        if not isinstance(
            item,
            dict,
        ):
            continue

        refs.append(
            {
                "type": "graph_search",
                "term": item.get(
                    "term"
                ),
            }
        )

    for item in graph.get(
        "neighborhoods",
        [],
    ):
        if not isinstance(
            item,
            dict,
        ):
            continue

        iri = item.get(
            "iri"
        )

        if iri:
            refs.append(
                {
                    "type": "graph_entity",
                    "iri": iri,
                    "triple_count": (
                        item.get(
                            "row_count"
                        )
                    ),
                }
            )

    for item in graph.get(
        "sparql_results",
        [],
    ):
        if not isinstance(
            item,
            dict,
        ):
            continue

        refs.append(
            {
                "type": "graph_sparql",
                "name": item.get(
                    "name"
                ),
                "purpose": item.get(
                    "purpose"
                ),
                "sparql": item.get(
                    "query"
                ),
            }
        )

    adaptive = evidence.get("adaptive_evidence") or {}
    for item in adaptive.get("evidence_items", []):
        if not isinstance(item, dict):
            continue
        refs.append(
            {
                "type": "typed_evidence",
                "evidence_id": item.get("evidence_id"),
                "requirement_id": item.get("requirement_id"),
                "store": item.get("store"),
                "evidence_type": item.get("evidence_type"),
                "epistemic_type": item.get("epistemic_type"),
                "source_id": item.get("source_id"),
                "source_record_id": item.get("source_record_id"),
            }
        )

    for item in evidence.get("agentic_tools", []):
        if not isinstance(item, dict):
            continue
        tool = str(item.get("tool") or "")
        inputs = item.get("input") or {}
        result = item.get("result") or {}
        ref: dict[str, Any] = {
            "type": "agent_tool",
            "evidence_id": item.get("evidence_id"),
            "tool": tool,
            "status": item.get("status"),
            "row_count": item.get("result_count"),
        }
        if tool == "run_readonly_sql":
            ref.update(type="dwh_sql", sql=inputs.get("sql"))
        elif tool == "describe_dataset":
            ref.update(type="dwh_dataset", dataset=inputs.get("dataset"))
        elif tool == "run_readonly_sparql":
            ref.update(type="graph_sparql", sparql=inputs.get("query"))
        elif tool == "search_graph":
            ref.update(type="graph_search", term=inputs.get("query"))
        elif tool == "get_graph_neighborhood":
            ref.update(type="graph_entity", iri=inputs.get("iri"))
        elif tool == "get_data_catalog":
            ref["dataset_count"] = result.get("dataset_count")
        refs.append(ref)

    return refs


def create_decision_report(
    *,
    question: str,
    title: str | None = None,
    user_id: int | None = None,
    thread_id: int | None = None,
    runtime: Any | None = None,
    synthesis_provider: str = "claude",
    water_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from .decision_routing import is_database_inventory
    if is_database_inventory(question):
        from .digest import create_data_digest_report
        return create_data_digest_report(user_id=user_id, thread_id=thread_id)
    generated_at = datetime.now(
        ALMATY_TZ
    )

    pipeline = (
        DecisionPipeline(runtime=runtime)
        if synthesis_provider == "claude"
        else DecisionPipeline(
            runtime=runtime,
            synthesis_provider=synthesis_provider,
        )
    )

    try:
        area_analyses = prepare_surface_area_attachments(question, water_context)
        agent_mode = os.getenv("DECISION_AGENT_MODE", "research_tool_loop").strip().lower()
        if area_analyses and (synthesis_provider == "ai_su_local" or agent_mode == "legacy_pipeline"):
            result = {
                "report": surface_area_markdown(area_analyses),
                "decision_state": "PARTIAL" if any(item["state"] != "COMPLETE" for item in area_analyses) else "ANSWER",
                "evidence": {"surface_area_analyses": area_analyses},
                "metadata": {"architecture": "deterministic_surface_area_analysis", "llm_usage": "none_deterministic_path"},
                "demand": {"intent": "SURFACE_AREA_DYNAMICS", "question": question},
            }
        elif synthesis_provider == "claude" and agent_mode != "legacy_pipeline":
            extra = {"surface_area_analyses": area_analyses} if area_analyses else {}
            result = run_claude_research(
                question,
                user_id=user_id,
                runtime=pipeline.runtime,
                water_context=water_context,
                **extra,
            )
            if area_analyses:
                result["report"] += "\n\n" + surface_area_markdown(area_analyses)
        else:
            result = pipeline.run(
                question
            )

        markdown = str(
            result["report"]
        )

        evidence = (
            result.get(
                "evidence"
            )
            or {}
        )

        metadata = (
            result.get(
                "metadata"
            )
            or {}
        )

        dwh = (
            evidence.get(
                "dwh"
            )
            or {}
        )

        graph = (
            evidence.get(
                "graph"
            )
            or {}
        )
        adaptive = evidence.get("adaptive_evidence") or {}
        adaptive_plan = adaptive.get("retrieval_plan") or {}
        adaptive_coverage = adaptive.get("coverage") or {}

        return insert_report(
            report_type="decision",
            title=title
            or (
                "Аналитическое решение — "
                f"{generated_at:%Y-%m-%d %H:%M}"
            ),
            summary=_summary(
                markdown
            ),
            content_markdown=markdown,
            content_json={
                "question": question,
                "water_context": water_context,
                "attachments": area_analyses,
                "decision_state": result.get("decision_state") or adaptive_coverage.get("decision"),
                "architecture": metadata.get("architecture") or (
                    "DecisionPlanner -> HybridRetriever -> DecisionSynthesizer"
                ),
                "demand": result.get(
                    "demand"
                ),
                "evidence": evidence,
                "pipeline_metadata": metadata,
            },
            agent_name="Decision Agent",
            provider=("dwh" if metadata.get("llm_usage") == "none_deterministic_path"
                      else (metadata.get("synthesis") or {}).get("provider_effective")
                      or getattr(pipeline.runtime, "provider", "anthropic")),
            model=(None if metadata.get("llm_usage") == "none_deterministic_path"
                   else (metadata.get("synthesis") or {}).get("model")
                   or pipeline.runtime.model),
            trigger_type="manual",
            status="failed" if result.get("decision_state") == "FAILED" or metadata.get("error_class") in {"PLANNER_FAILED", "PLANNER_TIMEOUT"} else "completed",
            error=metadata.get("error_class") if result.get("decision_state") == "FAILED" or metadata.get("error_class") in {"PLANNER_FAILED", "PLANNER_TIMEOUT"} else None,
            source_refs=_source_refs(
                evidence
            ),
            metrics={
                "generated_at": (
                    generated_at.isoformat()
                ),
                "timezone": (
                    "Asia/Almaty"
                ),
                "architecture": metadata.get("architecture") or (
                    "planner_retriever_synthesizer"
                ),
                "selected_datasets": len(
                    dwh.get(
                        "selected_dataset_descriptions",
                        [],
                    )
                ),
                "sql_success_count": len(
                    dwh.get(
                        "sql_results",
                        [],
                    )
                ),
                "sql_failure_count": len(
                    dwh.get(
                        "sql_failures",
                        [],
                    )
                ),
                "graph_search_count": len(
                    graph.get(
                        "search_results",
                        [],
                    )
                ),
                "graph_neighborhood_count": len(
                    graph.get(
                        "neighborhoods",
                        [],
                    )
                ),
                "sparql_count": len(
                    graph.get(
                        "sparql_results",
                        [],
                    )
                ),
                "decision_state": result.get("decision_state") or adaptive_coverage.get("decision"),
                "retrieval_step_count": len(adaptive_plan.get("steps") or [])
                or int(metadata.get("tool_call_count") or 0),
                "evidence_count": len(adaptive.get("evidence_items") or [])
                or len(evidence.get("agentic_tools") or []),
                "retrieval_latency_ms": int(
                    (evidence.get("retrieval_metrics") or {}).get(
                        "retrieval_latency_ms"
                    )
                    or 0
                ),
            },
            created_by_user_id=user_id,
            thread_id=thread_id,
        )

    except Exception as exc:
        auth_failure = type(exc).__name__ == "AuthenticationError" or (
            getattr(getattr(exc, "response", None), "status_code", None) in {401, 403})
        safe_reason = "LLM_AUTHENTICATION_FAILED" if auth_failure else type(exc).__name__
        if auth_failure:
            logger.warning(
                "Decision LLM authentication failed (user_id=%s, thread_id=%s)",
                user_id,
                thread_id,
            )
        else:
            logger.exception(
                "Decision pipeline failed (user_id=%s, thread_id=%s, error_type=%s)",
                user_id,
                thread_id,
                type(exc).__name__,
            )
        failed_report = insert_report(
            report_type="decision",
            title=title
            or (
                "Ошибка Decision Agent — "
                f"{generated_at:%Y-%m-%d %H:%M}"
            ),
            summary=("Ошибка авторизации LLM-провайдера. Проверьте API key в настройках."
                     if auth_failure else f"Decision pipeline failed: {safe_reason}."),
            content_markdown=((
                "# Ошибка авторизации LLM-провайдера\n\n"
                "Проверьте API key в настройках. Сбой произошёл при обращении к выбранному "
                "LLM-провайдеру; доступность DWH и GraphDB этим не опровергается.\n\n"
                "Другой провайдер не использовался."
            ) if auth_failure else (
                f"Failure reason: {safe_reason}.\n\n"
                "# Ошибка\n\n"
                "Decision pipeline не смог сформировать отчет.\n\n"
                "Проверьте LLM-настройки и доступность источников данных."
            )),
            content_json={
                "question": question,
                "failure_reason": safe_reason,
                "decision_state": safe_reason if auth_failure else "FAILED",
                "architecture": (
                    "DecisionPlanner -> HybridRetriever -> DecisionSynthesizer"
                ),
            },
            agent_name="Decision Agent",
            provider=getattr(pipeline.runtime, "provider", "anthropic"),
            model=getattr(
                getattr(
                    pipeline,
                    "runtime",
                    None,
                ),
                "model",
                None,
            ),
            trigger_type="manual",
            status="failed",
            source_refs=[],
            metrics={
                "timezone": (
                    "Asia/Almaty"
                ),
                "architecture": (
                    "planner_retriever_synthesizer"
                ),
            },
            created_by_user_id=user_id,
            thread_id=thread_id,
            error=safe_reason,
        )

        if auth_failure:
            return failed_report
        raise
