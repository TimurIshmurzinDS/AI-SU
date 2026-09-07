from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any

from .db import insert_report
from .profiler import observation_stats, platform_snapshot, source_coverage
from .providers import OllamaDigestProvider


ALMATY_TZ = ZoneInfo("Asia/Almaty")


def _fallback_markdown(payload: dict[str, Any], error: str) -> str:
    snapshot = payload["platform_snapshot"]
    dwh = snapshot.get("dwh") or {}
    graph = snapshot.get("graph") or {}
    obs = payload.get("observation_stats") or {}

    return f"""# Сводка данных

Детерминированная часть отчёта сформирована успешно. Локальная модель Data Digest сейчас недоступна, поэтому генеративные комментарии пропущены.

## DWH

- Таблицы: {dwh.get("tables")}
- Views: {dwh.get("views")}
- Наблюдения: {obs.get("fact_observation")}
- Гидрологические станции: {obs.get("hydrological_stations")}
- Параметры: {obs.get("parameters")}

## GraphDB

- Semantic triples: {graph.get("semantic_triples")}
- Provenance triples: {graph.get("provenance_triples")}
- Всего knowledge triples: {graph.get("knowledge_triples_total")}

## Источники и покрытие

Сведения о покрытии сохранены в `content_json`. Отсутствующий период не интерпретируется как нулевое значение.

## Data Digest

Статус локальной модели: **временно недоступна**.

Система продолжила работу в безопасном детерминированном режиме. Техническая диагностика сохранена в metadata отчёта и не выводится в основной текст.
""".strip()

def _summary(payload: dict[str, Any]) -> str:
    dwh = payload["platform_snapshot"].get("dwh") or {}
    graph = payload["platform_snapshot"].get("graph") or {}
    obs = payload.get("observation_stats") or {}
    return (
        f"DWH: {dwh.get('tables')} tables / {dwh.get('views')} views; "
        f"observations: {obs.get('fact_observation')}; "
        f"knowledge triples: {graph.get('knowledge_triples_total')}."
    )


def create_data_digest_report(
    *,
    trigger_type: str = "manual",
    user_id: int | None = None,
    thread_id: int | None = None,
    parser_run: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        "generated_at": datetime.now(ALMATY_TZ).isoformat(),
        "platform_snapshot": platform_snapshot(),
        "observation_stats": observation_stats(),
        "source_coverage": source_coverage(),
        "parser_run": parser_run or {},
    }

    provider = OllamaDigestProvider()
    status = "completed"
    provider_name = "ollama"
    error = None

    try:
        markdown = provider.generate(payload=payload)
    except Exception as exc:
        error = str(exc)
        markdown = _fallback_markdown(payload, error)
        provider_name = "deterministic-fallback"
        status = "completed_with_fallback"

    graph = payload["platform_snapshot"].get("graph") or {}
    dwh = payload["platform_snapshot"].get("dwh") or {}

    return insert_report(
        report_type="data_digest",
        title=(
            "Автоматическая сводка данных — "
            f"{datetime.now(ALMATY_TZ):%Y-%m-%d %H:%M}"
        ),
        summary=_summary(payload),
        content_markdown=markdown,
        content_json=payload,
        agent_name="Data Digest Agent",
        provider=provider_name,
        model=provider.model,
        trigger_type=trigger_type,
        status=status,
        source_refs=[
            {"type": "dwh", "status": dwh.get("status")},
            {
                "type": "graphdb",
                "semantic_graph": graph.get("semantic_graph"),
                "provenance_graph": graph.get("provenance_graph"),
            },
            {
                "type": "parser",
                "latest": payload["platform_snapshot"]
                .get("parser_latest", {})
                .get("path"),
            },
        ],
        metrics={
            "dwh_tables": dwh.get("tables"),
            "dwh_views": dwh.get("views"),
            "semantic_triples": graph.get("semantic_triples"),
            "provenance_triples": graph.get("provenance_triples"),
            "knowledge_triples_total": graph.get("knowledge_triples_total"),
            "ollama_error": error,
        },
        created_by_user_id=user_id,
        thread_id=thread_id,
        error=(
            "Local Data Digest model unavailable; "
            "deterministic fallback used."
            if status != "completed"
            else None
        ),
    )
