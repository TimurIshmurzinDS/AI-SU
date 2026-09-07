from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .db import insert_report
from .decision_pipeline import DecisionPipeline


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

    return refs


def create_decision_report(
    *,
    question: str,
    title: str | None = None,
    user_id: int | None = None,
    thread_id: int | None = None,
    runtime: Any | None = None,
) -> dict[str, Any]:
    generated_at = datetime.now(
        ALMATY_TZ
    )

    pipeline = DecisionPipeline(runtime=runtime)

    try:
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
                "architecture": (
                    "DecisionPlanner -> HybridRetriever -> DecisionSynthesizer"
                ),
                "demand": result.get(
                    "demand"
                ),
                "evidence": evidence,
                "pipeline_metadata": metadata,
            },
            agent_name="Decision Agent",
            provider=getattr(pipeline.runtime, "provider", "anthropic"),
            model=pipeline.runtime.model,
            trigger_type="manual",
            status="completed",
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
                "architecture": (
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
            },
            created_by_user_id=user_id,
            thread_id=thread_id,
        )

    except Exception as exc:
        insert_report(
            report_type="decision",
            title=title
            or (
                "Ошибка Decision Agent — "
                f"{generated_at:%Y-%m-%d %H:%M}"
            ),
            summary="Decision pipeline could not complete the request.",
            content_markdown=(
                "# Ошибка\n\n"
                "Decision pipeline не смог сформировать отчет.\n\n"
                "Проверьте LLM-настройки и доступность источников данных."
            ),
            content_json={
                "question": question,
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
            error=type(exc).__name__,
        )

        raise
