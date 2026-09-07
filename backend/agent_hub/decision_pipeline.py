from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv

from .profiler import platform_snapshot, source_coverage
from .evidence_validator import EvidenceValidator
from .retrieval import (
    data_catalog,
    describe_dataset,
    graph_neighborhood,
    graph_schema,
    run_readonly_sparql,
    run_readonly_sql,
    search_graph,
)


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

MAX_SQL_QUERIES = 4
MAX_SPARQL_QUERIES = 3
MAX_GRAPH_SEARCH_TERMS = 8
MAX_GRAPH_NEIGHBORHOODS = 6

OUT_OF_SCOPE_OBJECTS = {
    "irtysh": "Irtysh",
    "иртыш": "Иртыш",
    "syr darya": "Syr Darya",
    "syrdarya": "Syr Darya",
    "сырдарья": "Сырдарья",
    "сырдарье": "Сырдарья",
    "сырдарьи": "Сырдарья",
    "ishim": "Ishim",
    "есиль": "Есиль / Ishim",
    "tobol": "Tobol",
    "тобол": "Тобол",
}


def out_of_scope_object(question: str) -> str | None:
    normalized = " ".join(str(question or "").casefold().split())
    for alias, label in OUT_OF_SCOPE_OBJECTS.items():
        if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", normalized):
            return label
    return None


def _json_default(value: Any) -> str:
    return str(value)


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []

    for value in values:
        text = str(value or "").strip()
        key = text.lower()

        if not text or key in seen:
            continue

        seen.add(key)
        result.append(text)

    return result


def _extract_json_object(text_value: str) -> dict[str, Any]:
    """
    Parse strict JSON, but tolerate markdown fences / a small amount of
    model narration around the object.
    """
    value = str(text_value or "").strip()

    value = re.sub(
        r"^```(?:json)?\s*",
        "",
        value,
        flags=re.I,
    )
    value = re.sub(
        r"\s*```$",
        "",
        value,
    ).strip()

    try:
        parsed = json.loads(value)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = value.find("{")
    end = value.rfind("}")

    if start == -1 or end == -1 or end <= start:
        raise ValueError(
            "LLM did not return a JSON object"
        )

    parsed = json.loads(
        value[start : end + 1]
    )

    if not isinstance(parsed, dict):
        raise ValueError(
            "LLM JSON root must be an object"
        )

    return parsed


def _compact_catalog(
    catalog: dict[str, Any],
) -> dict[str, Any]:
    datasets = []

    for item in catalog.get("datasets", []):
        datasets.append(
            {
                "name": item.get("name"),
                "kind": item.get("kind"),
                "row_count": item.get("row_count"),
                "columns": [
                    {
                        "name": column.get("name"),
                        "type": column.get("type"),
                    }
                    for column in item.get(
                        "columns",
                        [],
                    )
                ],
                "primary_key": item.get(
                    "primary_key",
                    [],
                ),
                "foreign_keys": item.get(
                    "foreign_keys",
                    [],
                ),
            }
        )

    return {
        "database": catalog.get(
            "database",
            "hydro_dwh",
        ),
        "dataset_count": len(datasets),
        "datasets": datasets,
    }


def _compact_graph_schema(
    schema: dict[str, Any],
) -> dict[str, Any]:
    return {
        "semantic_graph": schema.get(
            "semantic_graph"
        ),
        "types": (
            schema.get("types")
            or []
        )[:80],
        "predicates": (
            schema.get("predicates")
            or []
        )[:100],
    }


def _valid_http_iri(value: Any) -> bool:
    text_value = str(value or "").strip()

    if not text_value.startswith(
        ("http://", "https://")
    ):
        return False

    try:
        parsed = urlparse(text_value)
    except Exception:
        return False

    return bool(
        parsed.scheme
        and parsed.netloc
    )


STRUCTURED_OUTPUT_REPAIR_SYSTEM = """
Ты исправляешь структурированный JSON для внутреннего pipeline AI-For-Energy.

Верни ТОЛЬКО один валидный JSON object без Markdown fences, комментариев и
пояснений. Сохрани смысл исходного запроса и соблюдай JSON contract из
первоначальной system instruction. Не отвечай пользователю и не добавляй факты.
""".strip()


QUESTION_STOPWORDS = {
    "and", "are", "for", "from", "how", "the", "what", "which", "with",
    "как", "какие", "какой", "которая", "которые", "между", "они", "река",
    "реке", "реки", "рекой", "связана", "связаны", "что", "это",
}


def _question_terms(question: str) -> list[str]:
    """Return stable entity-oriented fallback terms without using an LLM."""
    values = re.findall(
        r"[^\W\d_][\w-]{2,}",
        str(question or ""),
        flags=re.UNICODE,
    )
    return _dedupe(
        [
            value
            for value in values
            if value.casefold() not in QUESTION_STOPWORDS
        ]
    )[:MAX_GRAPH_SEARCH_TERMS]


def _fallback_chat_title(question: str) -> str:
    words = str(question or "").strip().split()
    title = " ".join(words[:7]).strip(" \t\r\n.,:;!?\"'")
    return title[:120] or "Анализ данных"


def _fallback_decision_demand(question: str) -> dict[str, Any]:
    normalized = str(question or "").casefold()
    graph_markers = (
        "связ", "располож", "объект", "станц", "гидропост", "river",
        "relationship", "located", "station",
    )
    dwh_markers = (
        "динами", "тренд", "выработ", "тариф", "мощност", "значен", "год",
        "месяц", "квартал", "time", "trend", "generation", "tariff",
        "capacity", "value",
    )
    need_graph = any(marker in normalized for marker in graph_markers)
    need_dwh = any(marker in normalized for marker in dwh_markers)
    if not need_graph and not need_dwh:
        need_graph = True
        need_dwh = True

    terms = _question_terms(question)
    intent = (
        "relationship_analysis"
        if need_graph and not need_dwh
        else "general_analysis"
    )
    return {
        "chat_title": _fallback_chat_title(question),
        "intent": intent,
        "domain": ["hydrology", "hydropower"],
        "entities": terms,
        "metrics": [],
        "time_constraints": {
            "start": None,
            "end": None,
            "granularity": None,
        },
        "dwh_search_terms": terms if need_dwh else [],
        "graph_search_terms": terms if need_graph else [],
        "need_dwh": need_dwh,
        "need_graph": need_graph,
        "analysis_tasks": [intent],
        "notes": "Deterministic fallback used after malformed planner JSON.",
    }


def _fallback_retrieval_plan(
    question: str,
    demand: dict[str, Any],
) -> dict[str, Any]:
    graph_terms = _dedupe(
        [str(value) for value in demand.get("entities", [])]
        + [str(value) for value in demand.get("graph_search_terms", [])]
        + _question_terms(question)
    )[:MAX_GRAPH_SEARCH_TERMS]
    return {
        "selected_datasets": [],
        "sql_queries": [],
        "graph_search_terms": graph_terms,
        "sparql_queries": [],
        "retrieval_notes": (
            "Deterministic safe fallback used after malformed retrieval-plan "
            "JSON; graph search/neighborhood retrieval remains enabled."
        ),
    }


def _parse_plan_with_repair(
    *,
    runtime: Any,
    raw: str,
    initial_meta: dict[str, Any],
    original_system: str,
    original_user: str,
    max_tokens: int,
    fallback: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Parse planner JSON, perform one bounded repair, then fail safely."""
    try:
        return _extract_json_object(raw), {
            **initial_meta,
            "structured_output": {"status": "valid"},
        }
    except (ValueError, json.JSONDecodeError) as initial_exc:
        repair_user = (
            "ORIGINAL INPUT:\n"
            + original_user
            + "\n\nINVALID RESPONSE:\n"
            + str(raw or "")[:12000]
            + "\n\nReturn a corrected JSON object only."
        )
        try:
            repaired_raw, repair_meta = runtime.invoke(
                system=(
                    original_system
                    + "\n\n"
                    + STRUCTURED_OUTPUT_REPAIR_SYSTEM
                ),
                user=repair_user,
                max_tokens=max_tokens,
            )
            parsed = _extract_json_object(repaired_raw)
            return parsed, {
                **initial_meta,
                "structured_output": {
                    "status": "repaired",
                    "initial_error": type(initial_exc).__name__,
                    "repair": repair_meta,
                },
            }
        except Exception as repair_exc:
            return fallback, {
                **initial_meta,
                "structured_output": {
                    "status": "deterministic_fallback",
                    "initial_error": type(initial_exc).__name__,
                    "repair_error": type(repair_exc).__name__,
                },
            }


@dataclass
class AnthropicRuntime:
    model: str
    api_key: str | None = None

    def __post_init__(self) -> None:
        self.provider = "anthropic"
        api_key = (self.api_key or os.getenv("ANTHROPIC_API_KEY", "")).strip()

        if not api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not configured in .env"
            )

        if not self.model:
            raise RuntimeError(
                "CLAUDE_MODEL is not configured in .env"
            )

        import anthropic

        self.sdk_version = getattr(
            anthropic,
            "__version__",
            "unknown",
        )
        self.client = anthropic.Anthropic(
            api_key=api_key
        )

    def invoke(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int,
    ) -> tuple[str, dict[str, Any]]:
        """
        Tool-free Anthropic call.

        `temperature` is intentionally omitted because the Anthropic SDK
        installed in this project rejected that keyword earlier.
        """
        response = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[
                {
                    "role": "user",
                    "content": user,
                }
            ],
        )

        texts: list[str] = []

        for block in response.content:
            block_type = getattr(
                block,
                "type",
                "",
            )

            if block_type == "text":
                text_value = str(
                    getattr(
                        block,
                        "text",
                        "",
                    )
                    or ""
                ).strip()

                if text_value:
                    texts.append(text_value)

        content = "\n".join(
            texts
        ).strip()

        if not content:
            raise RuntimeError(
                "Anthropic returned an empty text response"
            )

        usage = getattr(
            response,
            "usage",
            None,
        )

        if hasattr(
            usage,
            "model_dump",
        ):
            usage_value: Any = (
                usage.model_dump()
            )
        else:
            usage_value = str(
                usage
            )

        metadata = {
            "model": self.model,
            "sdk_version": self.sdk_version,
            "stop_reason": getattr(
                response,
                "stop_reason",
                None,
            ),
            "usage": usage_value,
        }

        return content, metadata

    def continue_text(
        self,
        *,
        system: str,
        original_user: str,
        partial_answer: str,
        max_tokens: int = 3000,
    ) -> tuple[str, dict[str, Any]]:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[
                {
                    "role": "user",
                    "content": original_user,
                },
                {
                    "role": "assistant",
                    "content": partial_answer,
                },
                {
                    "role": "user",
                    "content": (
                        "Продолжи отчет ровно с места остановки. "
                        "Не повторяй уже написанные разделы. "
                        "Обязательно заверши отчет полностью."
                    ),
                },
            ],
        )

        texts = []

        for block in response.content:
            if getattr(
                block,
                "type",
                "",
            ) == "text":
                part = str(
                    getattr(
                        block,
                        "text",
                        "",
                    )
                    or ""
                ).strip()

                if part:
                    texts.append(part)

        content = "\n".join(
            texts
        ).strip()

        if not content:
            raise RuntimeError(
                "Anthropic continuation returned empty text"
            )

        return content, {
            "model": self.model,
            "stop_reason": getattr(
                response,
                "stop_reason",
                None,
            ),
        }


@dataclass
class OpenAICompatibleRuntime:
    provider: str
    model: str
    base_url: str
    api_key: str | None = None

    def _messages(self, messages: list[dict[str, str]], max_tokens: int):
        import httpx

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.provider == "ollama":
            url = self.base_url.rstrip("/") + "/api/chat"
            payload = {"model": self.model, "messages": messages, "stream": False}
        else:
            url = self.base_url.rstrip("/") + "/chat/completions"
            payload = {
                "model": self.model,
                "messages": messages,
                "max_completion_tokens": max_tokens,
            }
        response = httpx.post(url, headers=headers, json=payload, timeout=180.0)
        if (
            self.provider == "openai"
            and response.status_code == 400
            and "max_completion_tokens" in response.text
        ):
            payload["max_tokens"] = payload.pop("max_completion_tokens")
            response = httpx.post(url, headers=headers, json=payload, timeout=180.0)
        response.raise_for_status()
        data = response.json()
        if self.provider == "ollama":
            content = str((data.get("message") or {}).get("content") or "").strip()
            usage = {
                "prompt_tokens": data.get("prompt_eval_count"),
                "completion_tokens": data.get("eval_count"),
            }
            stop_reason = data.get("done_reason")
        else:
            choice = (data.get("choices") or [{}])[0]
            content = str((choice.get("message") or {}).get("content") or "").strip()
            usage = data.get("usage")
            stop_reason = choice.get("finish_reason")
        if not content:
            raise RuntimeError(f"{self.provider} returned an empty text response")
        return content, {
            "provider": self.provider,
            "model": self.model,
            "usage": usage,
            "stop_reason": stop_reason,
        }

    def invoke(self, *, system: str, user: str, max_tokens: int):
        return self._messages(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens,
        )

    def continue_text(
        self,
        *,
        system: str,
        original_user: str,
        partial_answer: str,
        max_tokens: int = 3000,
    ):
        return self._messages(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": original_user},
                {"role": "assistant", "content": partial_answer},
                {"role": "user", "content": "Continue exactly where the report stopped; do not repeat completed sections."},
            ],
            max_tokens,
        )


class DecisionPlanner:
    SYSTEM = """
Ты DecisionPlanner платформы AI-For-Energy.

Твоя задача НЕ отвечать пользователю. Твоя задача превратить вопрос в
структурированный retrieval demand для PostgreSQL DWH + GraphDB.

Верни ТОЛЬКО JSON. Никакого Markdown и пояснений вокруг JSON.

Не придумывай точные названия таблиц или колонок: на этом этапе ты еще не
видел схему DWH. Формируй только смысловые поисковые термы.

JSON CONTRACT:
{
  "chat_title": "3-7 word topic title in the same language as the user",
  "intent": "timeseries_analysis | comparison | entity_lookup | relationship_analysis | risk_analysis | data_quality | general_analysis",
  "domain": ["hydropower", "hydrology", "..."],
  "entities": ["названия объектов из вопроса"],
  "metrics": ["requested metric concepts"],
  "time_constraints": {
    "start": null,
    "end": null,
    "granularity": null
  },
  "dwh_search_terms": ["short English database-oriented terms"],
  "graph_search_terms": ["entity/relationship search terms"],
  "need_dwh": true,
  "need_graph": true,
  "analysis_tasks": ["trend", "growth_rate", "comparison", "..."],
  "notes": ""
}

Правила:
- Русский запрос можно нормализовать в короткие английские search terms.
- Для чисел, временных рядов, генерации, тарифов, мощностей и наблюдений
  need_dwh=true.
- Для объектов, связей, расположения, ownership, topology и provenance
  need_graph=true.
- chat_title должен кратко отражать тему диалога, быть на языке пользователя и не быть полным вопросом.
- Не отвечай на сам вопрос.
""".strip()

    def __init__(
        self,
        runtime: AnthropicRuntime,
    ) -> None:
        self.runtime = runtime

    def plan(
        self,
        question: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        user_text = (
            "USER QUESTION:\n"
            + question
        )
        raw, meta = self.runtime.invoke(
            system=self.SYSTEM,
            user=user_text,
            max_tokens=1600,
        )

        plan, meta = _parse_plan_with_repair(
            runtime=self.runtime,
            raw=raw,
            initial_meta=meta,
            original_system=self.SYSTEM,
            original_user=user_text,
            max_tokens=1600,
            fallback=_fallback_decision_demand(question),
        )

        plan.setdefault(
            "chat_title",
            "",
        )
        plan.setdefault(
            "intent",
            "general_analysis",
        )
        plan.setdefault(
            "domain",
            [],
        )
        plan.setdefault(
            "entities",
            [],
        )
        plan.setdefault(
            "metrics",
            [],
        )
        plan.setdefault(
            "time_constraints",
            {
                "start": None,
                "end": None,
                "granularity": None,
            },
        )
        plan.setdefault(
            "dwh_search_terms",
            [],
        )
        plan.setdefault(
            "graph_search_terms",
            [],
        )
        plan.setdefault(
            "need_dwh",
            True,
        )
        plan.setdefault(
            "need_graph",
            True,
        )
        plan.setdefault(
            "analysis_tasks",
            [],
        )
        plan.setdefault(
            "notes",
            "",
        )

        return plan, meta


class RetrievalPlanner:
    SYSTEM = """
Ты RetrievalPlanner платформы AI-For-Energy.

REGISTRY DATA RULES:
- For tariff/workforce/generation analysis, prefer vw_hydropower_registry_station_analysis and vw_hydropower_registry_correlation_summary when present.
- Source workforce columns are jobs/workplaces (рабочие места), NOT verified employee headcount.
- Never invent tariff currency/unit. The workbook source header is unit-unspecified.
- Never infer correlation direction from a few rows; use the deterministic correlation summary.

Ты получаешь:
- исходный вопрос;
- structured demand;
- ПОЛНУЮ реальную схему PostgreSQL DWH;
- реальный vocabulary summary GraphDB.

Твоя задача НЕ отвечать пользователю. Верни ТОЛЬКО JSON retrieval plan.

Используй ТОЛЬКО существующие table/view/column names из переданной схемы.

SQL:
- только SELECT или WITH;
- разрешены JOIN, CTE, GROUP BY, window functions, aggregates;
- не добавляй UPDATE/INSERT/DELETE/DDL;
- не ставь точку с запятой;
- для временного ряда обязательно ORDER BY времени;
- не угадывай единицы: извлекай unit column, если она существует;
- максимум 4 SQL queries;
- предпочитай компактные агрегированные результаты, а не тысячи raw rows.

GraphDB:
- graph_search_terms должны быть короткими entity/property terms;
- SPARQL только SELECT/ASK/CONSTRUCT/DESCRIBE;
- максимум 3 SPARQL queries;
- используй только реальные graph/type/predicate сведения из schema summary;
- если точный SPARQL ненадежен, оставь sparql_queries пустым: backend все равно
  выполнит graph entity search + neighborhood expansion.

JSON CONTRACT:
{
  "selected_datasets": ["existing_table_or_view"],
  "sql_queries": [
    {
      "name": "trend",
      "purpose": "what this retrieves",
      "sql": "SELECT ...",
      "limit": 120
    }
  ],
  "graph_search_terms": ["..."],
  "sparql_queries": [
    {
      "name": "graph_context",
      "purpose": "...",
      "query": "SELECT ...",
      "limit": 100
    }
  ],
  "retrieval_notes": ""
}

Если DWH схема уже содержит нужные данные, ОБЯЗАТЕЛЬНО сформируй SQL, а не
пиши, что нужен новый tool.

SPECIAL HYDROPOWER GENERATION RULE:
- If vw_hydropower_generation_normalized exists, use it for trend/comparison.
- fact_hydropower_generation_quarterly is RAW provenance data and may contain
  mixed cross-period scales when source units are unspecified.
- Never label generation values as kWh/MWh/GWh unless a source-backed unit field
  explicitly proves that unit.
- For facility joins use station_entity_id = dim_energy_facility.entity_id when
  those columns exist.

""".strip()

    REPAIR_SYSTEM = """
Ты SQL repair planner.

Получаешь реальную DWH schema и неудачные read-only SELECT/WITH queries с
ошибками PostgreSQL. Верни ТОЛЬКО JSON:

{
  "sql_queries": [
    {
      "name": "repaired_name",
      "purpose": "...",
      "sql": "SELECT ...",
      "limit": 120
    }
  ]
}

Используй только реально существующие таблицы/колонки. Никакого write SQL.
Не ставь точку с запятой.
""".strip()

    def __init__(
        self,
        runtime: AnthropicRuntime,
    ) -> None:
        self.runtime = runtime

    def plan(
        self,
        *,
        question: str,
        demand: dict[str, Any],
        catalog: dict[str, Any],
        graph_vocabulary: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        payload = {
            "question": question,
            "demand": demand,
            "dwh_schema": _compact_catalog(
                catalog
            ),
            "graph_schema": _compact_graph_schema(
                graph_vocabulary
            ),
        }

        original_user = json.dumps(
            payload,
            ensure_ascii=False,
            default=_json_default,
        )

        raw, meta = self.runtime.invoke(
            system=self.SYSTEM,
            user=original_user,
            max_tokens=3200,
        )

        plan, meta = _parse_plan_with_repair(
            runtime=self.runtime,
            raw=raw,
            initial_meta=meta,
            original_system=self.SYSTEM,
            original_user=original_user,
            max_tokens=3200,
            fallback=_fallback_retrieval_plan(question, demand),
        )

        plan.setdefault(
            "selected_datasets",
            [],
        )
        plan.setdefault(
            "sql_queries",
            [],
        )
        plan.setdefault(
            "graph_search_terms",
            [],
        )
        plan.setdefault(
            "sparql_queries",
            [],
        )
        plan.setdefault(
            "retrieval_notes",
            "",
        )

        return plan, meta

    def repair_sql(
        self,
        *,
        question: str,
        demand: dict[str, Any],
        catalog: dict[str, Any],
        failures: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        payload = {
            "question": question,
            "demand": demand,
            "dwh_schema": _compact_catalog(
                catalog
            ),
            "failed_queries": failures,
        }

        raw, meta = self.runtime.invoke(
            system=self.REPAIR_SYSTEM,
            user=json.dumps(
                payload,
                ensure_ascii=False,
                default=_json_default,
            ),
            max_tokens=2200,
        )

        parsed = _extract_json_object(
            raw
        )

        queries = parsed.get(
            "sql_queries",
            [],
        )

        if not isinstance(
            queries,
            list,
        ):
            queries = []

        return queries, meta


class HybridRetriever:
    """
    Deterministic execution layer.

    LLMs may PLAN retrieval, but they never directly touch PostgreSQL/GraphDB.
    Every SQL/SPARQL statement goes through the V3 read-only validators and
    backend-enforced execution guards.
    """

    def __init__(
        self,
        retrieval_planner: RetrievalPlanner,
    ) -> None:
        self.retrieval_planner = (
            retrieval_planner
        )

    @staticmethod
    def _safe_query_limit(
        item: dict[str, Any],
        default: int,
        maximum: int,
    ) -> int:
        try:
            value = int(
                item.get(
                    "limit",
                    default,
                )
            )
        except Exception:
            value = default

        return max(
            1,
            min(
                value,
                maximum,
            ),
        )

    def _execute_sql_batch(
        self,
        queries: list[dict[str, Any]],
    ) -> tuple[
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        successes = []
        failures = []

        for item in queries[
            :MAX_SQL_QUERIES
        ]:
            if not isinstance(
                item,
                dict,
            ):
                continue

            sql = str(
                item.get(
                    "sql",
                    "",
                )
                or ""
            ).strip()

            if not sql:
                continue

            record = {
                "name": str(
                    item.get(
                        "name",
                        "query",
                    )
                ),
                "purpose": str(
                    item.get(
                        "purpose",
                        "",
                    )
                ),
                "sql": sql,
            }

            try:
                result = run_readonly_sql(
                    sql,
                    limit=self._safe_query_limit(
                        item,
                        120,
                        250,
                    ),
                )

                successes.append(
                    {
                        **record,
                        "result": result,
                    }
                )

            except Exception as exc:
                failures.append(
                    {
                        **record,
                        "error": str(exc),
                    }
                )

        return successes, failures

    @staticmethod
    def _collect_graph_iris(
        graph_searches: list[
            dict[str, Any]
        ],
    ) -> list[str]:
        values: list[str] = []

        for search_result in graph_searches:
            result = (
                search_result.get(
                    "result",
                    {}
                )
                or {}
            )

            for row in result.get(
                "rows",
                [],
            ):
                for key in (
                    "subject",
                    "object",
                ):
                    value = row.get(
                        key
                    )

                    if _valid_http_iri(
                        value
                    ):
                        values.append(
                            str(value)
                        )

        return _dedupe(
            values
        )[:MAX_GRAPH_NEIGHBORHOODS]

    def retrieve(
        self,
        *,
        question: str,
        demand: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        catalog = data_catalog(
            include_counts=True
        )

        graph_vocabulary: dict[str, Any]

        if bool(
            demand.get(
                "need_graph",
                True,
            )
        ):
            try:
                graph_vocabulary = (
                    graph_schema()
                )
            except Exception as exc:
                graph_vocabulary = {
                    "error": str(exc),
                    "types": [],
                    "predicates": [],
                }
        else:
            graph_vocabulary = {
                "skipped": True,
                "types": [],
                "predicates": [],
            }

        retrieval_plan, retrieval_meta = (
            self.retrieval_planner.plan(
                question=question,
                demand=demand,
                catalog=catalog,
                graph_vocabulary=graph_vocabulary,
            )
        )

        selected_datasets = _dedupe(
            [
                str(value)
                for value in retrieval_plan.get(
                    "selected_datasets",
                    [],
                )
            ]
        )

        descriptions = []

        for dataset in selected_datasets[
            :10
        ]:
            try:
                descriptions.append(
                    {
                        "dataset": dataset,
                        "description": (
                            describe_dataset(
                                dataset
                            )
                        ),
                    }
                )
            except Exception as exc:
                descriptions.append(
                    {
                        "dataset": dataset,
                        "error": str(exc),
                    }
                )

        sql_successes: list[
            dict[str, Any]
        ] = []
        sql_failures: list[
            dict[str, Any]
        ] = []
        sql_repair_meta: dict[
            str,
            Any,
        ] | None = None

        if bool(
            demand.get(
                "need_dwh",
                True,
            )
        ):
            queries = retrieval_plan.get(
                "sql_queries",
                [],
            )

            if not isinstance(
                queries,
                list,
            ):
                queries = []

            (
                sql_successes,
                sql_failures,
            ) = self._execute_sql_batch(
                queries
            )

            # One bounded repair pass. No agent loop.
            if (
                sql_failures
                and len(sql_successes)
                < 2
            ):
                try:
                    repaired, sql_repair_meta = (
                        self.retrieval_planner.repair_sql(
                            question=question,
                            demand=demand,
                            catalog=catalog,
                            failures=sql_failures,
                        )
                    )

                    (
                        repaired_successes,
                        repaired_failures,
                    ) = self._execute_sql_batch(
                        repaired
                    )

                    sql_successes.extend(
                        repaired_successes
                    )
                    sql_failures.extend(
                        repaired_failures
                    )

                except Exception as exc:
                    sql_failures.append(
                        {
                            "name": "repair_pass",
                            "purpose": (
                                "repair failed SQL"
                            ),
                            "error": str(exc),
                        }
                    )

        plan_graph_terms = [
            str(value)
            for value in retrieval_plan.get(
                "graph_search_terms",
                [],
            )
        ]

        demand_graph_terms = [
            str(value)
            for value in demand.get(
                "graph_search_terms",
                [],
            )
        ]

        demand_entities = [
            str(value)
            for value in demand.get(
                "entities",
                [],
            )
        ]

        graph_terms = _dedupe(
            demand_entities
            + demand_graph_terms
            + plan_graph_terms
        )[:MAX_GRAPH_SEARCH_TERMS]

        graph_searches: list[
            dict[str, Any]
        ] = []

        graph_neighborhoods: list[
            dict[str, Any]
        ] = []

        sparql_results: list[
            dict[str, Any]
        ] = []

        if bool(
            demand.get(
                "need_graph",
                True,
            )
        ):
            for term in graph_terms:
                try:
                    graph_searches.append(
                        {
                            "term": term,
                            "result": search_graph(
                                term,
                                limit=80,
                            ),
                        }
                    )
                except Exception as exc:
                    graph_searches.append(
                        {
                            "term": term,
                            "error": str(exc),
                        }
                    )

            iris = (
                self._collect_graph_iris(
                    graph_searches
                )
            )

            for iri in iris:
                try:
                    graph_neighborhoods.append(
                        graph_neighborhood(
                            iri,
                            limit=120,
                            include_provenance=True,
                        )
                    )
                except Exception as exc:
                    graph_neighborhoods.append(
                        {
                            "iri": iri,
                            "error": str(exc),
                        }
                    )

            sparql_queries = retrieval_plan.get(
                "sparql_queries",
                [],
            )

            if not isinstance(
                sparql_queries,
                list,
            ):
                sparql_queries = []

            for item in sparql_queries[
                :MAX_SPARQL_QUERIES
            ]:
                if not isinstance(
                    item,
                    dict,
                ):
                    continue

                query = str(
                    item.get(
                        "query",
                        "",
                    )
                    or ""
                ).strip()

                if not query:
                    continue

                record = {
                    "name": str(
                        item.get(
                            "name",
                            "graph_query",
                        )
                    ),
                    "purpose": str(
                        item.get(
                            "purpose",
                            "",
                        )
                    ),
                    "query": query,
                }

                try:
                    record["result"] = (
                        run_readonly_sparql(
                            query,
                            limit=self._safe_query_limit(
                                item,
                                100,
                                250,
                            ),
                        )
                    )
                except Exception as exc:
                    record["error"] = str(
                        exc
                    )

                sparql_results.append(
                    record
                )

        try:
            coverage = source_coverage()
        except Exception as exc:
            coverage = {
                "status": "error",
                "error": str(exc),
            }

        try:
            snapshot = platform_snapshot()
        except Exception as exc:
            snapshot = {
                "status": "error",
                "error": str(exc),
            }

        evidence = {
            "retrieval_mode": (
                "planner -> deterministic hybrid retriever -> synthesizer"
            ),
            "question": question,
            "demand": demand,
            "retrieval_plan": retrieval_plan,
            "dwh": {
                "catalog_summary": {
                    "database": catalog.get(
                        "database"
                    ),
                    "dataset_count": catalog.get(
                        "dataset_count"
                    ),
                },
                "selected_dataset_descriptions": (
                    descriptions
                ),
                "sql_results": (
                    sql_successes
                ),
                "sql_failures": (
                    sql_failures
                ),
            },
            "graph": {
                "schema": _compact_graph_schema(
                    graph_vocabulary
                ),
                "search_results": (
                    graph_searches
                ),
                "neighborhoods": (
                    graph_neighborhoods
                ),
                "sparql_results": (
                    sparql_results
                ),
            },
            "source_coverage": coverage,
            "platform_snapshot": snapshot,
        }

        metadata = {
            "retrieval_planner": (
                retrieval_meta
            ),
            "sql_repair": (
                sql_repair_meta
            ),
            "selected_datasets": (
                selected_datasets
            ),
            "sql_success_count": len(
                sql_successes
            ),
            "sql_failure_count": len(
                sql_failures
            ),
            "graph_search_terms": (
                graph_terms
            ),
            "graph_neighborhood_count": len(
                graph_neighborhoods
            ),
            "sparql_query_count": len(
                sparql_results
            ),
        }

        return evidence, metadata


class DecisionSynthesizer:
    SYSTEM = """
Ты DecisionSynthesizer платформы AI-For-Energy.

REGISTRY GROUNDING RULES:
- If validation contains registry_verified_counts or registry_analysis_summary, those deterministic values override qualitative impressions from retrieved previews.
- Tariff values must NEVER be called rubles or thousands. The workbook column itself has no unit. Official Kazakhstan RES market context uses KZT/kWh, but label that explicitly as market context unless the source unit is verified.
- 'Женские рабочие места' and 'Мужские рабочие места' mean female/male JOBS/WORKPLACES. Do not call them verified employee headcount or actual staff gender composition.
- Use Pearson/Spearman coefficients from deterministic validation for correlation direction/strength. No causal claims from correlation.
- A preview of five rows is not total coverage. Use the validator row counts.
- If ecology data are absent in DWH/GraphDB, say the platform currently lacks direct ecological evidence. Do not present generic literature knowledge as platform evidence.

Retrieval УЖЕ полностью завершён backend-ом.
У тебя НЕТ tools и тебе НЕ нужно ничего искать дальше.

Ты получишь Evidence Bundle, содержащий:
- structured demand;
- реальные DWH dataset descriptions;
- результаты READ-ONLY SQL;
- GraphDB search/neighborhood/SPARQL evidence;
- source coverage;
- platform snapshot.

Твоя задача: сразу сформировать ПОЛНЫЙ конечный отчет.

ЖЕСТКИЕ ПРАВИЛА:
1. Нельзя писать промежуточные фразы вроде «теперь посмотрю», «дополню анализ»
   или «нужно запросить». Retrieval уже закончен.
2. Численные выводы делай только из sql_results / graph evidence.
3. Не выдумывай значения, даты, единицы, связи, источники или причинность.
4. Не считай отсутствие данных нулём.
5. Если SQL query завершился ошибкой, не используй его как evidence.
6. Отделяй факты/SQL-агрегаты от интерпретации.
7. Для тренда укажи фактический период, значения и направление изменения,
   если эти значения есть в evidence.
8. Если evidence недостаточно, точно перечисли, что реально было проверено.
9. Не предлагай «добавить tool»: universal retrieval слой уже существует.
10. Ответ — Markdown на русском языке.

11. Если evidence содержит validation, правила validation имеют приоритет над
    свободной интерпретацией retrieval results.
12. Если PHYSICAL_UNIT_UNKNOWN=true/warning присутствует, не называй значения
    GWh/MWh/kWh и не делай capacity-factor/physical-impossibility выводов.
13. Если CROSS_PERIOD_SCALE_SHIFT_DETECTED присутствует, используй
    normalized source-scale values для тренда и явно называй нормализацию
    статистически inferred, а не подтвержденной конверсией единиц.
14. Не рассчитывай годовой YoY для неполного года (quarter_count < 4).

15. Пиши как аналитический отчет для человека, а не как лог пайплайна. Сначала дай короткий понятный вывод, затем детали.
16. Используй Markdown без экранирования: не ставь обратный слэш перед #, **, ` или таблицами. UI сам отрисует Markdown.
17. Не делай чрезмерно глубокую вложенность заголовков; обычно достаточно # и ##. Большие массивы чисел оформляй таблицей.
18. Технические имена SQL/SPARQL и validation rules выноси в последний раздел, если они не нужны для понимания основного вывода.

ОБЯЗАТЕЛЬНАЯ СТРУКТУРА:
# Вывод
# Фактические данные
# Анализ
# Риски и ограничения
# Рекомендации
# Источники данных платформы

В последнем разделе перечисли реально использованные DWH datasets,
SQL retrieval names и GraphDB evidence. Не придумывай внешние источники.
""".strip()

    def __init__(
        self,
        runtime: AnthropicRuntime,
    ) -> None:
        self.runtime = runtime

    def synthesize(
        self,
        *,
        question: str,
        evidence: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        user_payload = (
            "ORIGINAL QUESTION:\n"
            + question
            + "\n\nEVIDENCE BUNDLE:\n"
            + json.dumps(
                evidence,
                ensure_ascii=False,
                default=_json_default,
            )
        )

        text_value, meta = (
            self.runtime.invoke(
                system=self.SYSTEM,
                user=user_payload,
                max_tokens=6000,
            )
        )

        continuation_meta = None

        if str(
            meta.get(
                "stop_reason",
                "",
            )
        ).lower() in {
            "max_tokens",
            "max_output_tokens",
        }:
            continuation, continuation_meta = (
                self.runtime.continue_text(
                    system=self.SYSTEM,
                    original_user=user_payload,
                    partial_answer=text_value,
                    max_tokens=3000,
                )
            )

            text_value = (
                text_value.rstrip()
                + "\n\n"
                + continuation.lstrip()
            )

        meta["continuation"] = (
            continuation_meta
        )

        return text_value, meta


class DecisionPipeline:
    """
    Production Decision RAG pipeline.

    DecisionPlanner
        -> HybridRetriever
           -> DWH read-only SQL
           -> GraphDB retrieval
        -> DecisionSynthesizer

    There is deliberately NO open-ended Claude tool loop.
    """

    def __init__(self, runtime: Any | None = None) -> None:
        model = os.getenv("CLAUDE_MODEL", "").strip()
        self.runtime = runtime or AnthropicRuntime(model=model)
        self.decision_planner = (
            DecisionPlanner(
                self.runtime
            )
        )
        self.retrieval_planner = (
            RetrievalPlanner(
                self.runtime
            )
        )
        self.retriever = (
            HybridRetriever(
                self.retrieval_planner
            )
        )
        self.validator = EvidenceValidator()
        self.synthesizer = (
            DecisionSynthesizer(
                self.runtime
            )
        )

    def run(
        self,
        question: str,
    ) -> dict[str, Any]:
        blocked_object = out_of_scope_object(question)
        if blocked_object:
            return {
                "report": (
                    "# Вывод\n\n"
                    f"Объект «{blocked_object}» находится вне текущего "
                    "рабочего домена Иле–Балхашского бассейна.\n\n"
                    "# Ограничение данных\n\n"
                    "Nationwide raw-источники могут содержать этот объект, "
                    "но они намеренно не публикуются в DWH/GraphDB/RAG "
                    "контексте текущего PoC."
                ),
                "demand": {
                    "question": question,
                    "scope": "out_of_scope",
                },
                "evidence": {
                    "scope": {
                        "status": "out_of_scope",
                        "domain": "Ile-Balkhash Basin",
                        "matched_object": blocked_object,
                    }
                },
                "metadata": {
                    "scope": "out_of_scope",
                    "retrieval_skipped": True,
                    "synthesis_skipped": True,
                },
            }

        demand, demand_meta = (
            self.decision_planner.plan(
                question
            )
        )

        evidence, retrieval_meta = (
            self.retriever.retrieve(
                question=question,
                demand=demand,
            )
        )

        validation = self.validator.validate(
            question=question,
            demand=demand,
            evidence=evidence,
        )

        evidence["validation"] = validation

        report, synthesis_meta = (
            self.synthesizer.synthesize(
                question=question,
                evidence=evidence,
            )
        )

        return {
            "report": report,
            "demand": demand,
            "evidence": evidence,
            "metadata": {
                "decision_planner": (
                    demand_meta
                ),
                "retrieval": (
                    retrieval_meta
                ),
                "validation": {
                    "status": validation.get("status"),
                    "scope": validation.get("scope"),
                    "warning_count": len(
                        validation.get("warnings", [])
                    ),
                    "detected_scale_shift_count": len(
                        validation.get(
                            "detected_scale_shift_periods",
                            [],
                        )
                    ),
                },
                "synthesis": (
                    synthesis_meta
                ),
            },
        }
