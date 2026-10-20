from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv

from .water_tools import water_tool_schemas


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


DECISION_TOOLS = [
    {
        "name": "get_data_catalog",
        "description": (
            "Inspect the complete DWH catalog (all tables/views and columns). "
            "Use search to narrow the catalog by table/column names. "
            "CALL THIS before claiming a requested metric is unavailable."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "search": {
                    "type": "string",
                    "description": (
                        "Optional terms such as 'hydropower generation' "
                        "or 'facility region'."
                    ),
                },
                "include_counts": {
                    "type": "boolean",
                    "default": False,
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "describe_dataset",
        "description": (
            "Describe one DWH table/view: columns, types, primary/foreign keys, "
            "row count and a 5-row preview. Use this before writing SQL against "
            "an unfamiliar dataset."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "dataset": {"type": "string"},
            },
            "required": ["dataset"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_readonly_sql",
        "description": (
            "Run full read-only analytical SQL over the DWH. Supports SELECT, "
            "CTEs, JOINs, GROUP BY, window functions and aggregates across any "
            "DWH tables/views. Backend enforces READ ONLY transaction, timeout "
            "and row cap. Use actual SQL results for quantitative conclusions."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string"},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 500,
                    "default": 200,
                },
            },
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_graph_schema",
        "description": (
            "Inspect GraphDB semantic classes and predicates with counts. "
            "Use this when the graph vocabulary is not yet known."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "search_graph",
        "description": (
            "Search the semantic knowledge graph for triples whose subject or "
            "object contains the supplied text. Useful for finding entity IRIs "
            "and source-backed semantic relations."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 500,
                    "default": 80,
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_graph_neighborhood",
        "description": (
            "Retrieve incoming/outgoing triples around a specific entity IRI. "
            "Can optionally include the provenance named graph."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "iri": {"type": "string"},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 500,
                    "default": 120,
                },
                "include_provenance": {
                    "type": "boolean",
                    "default": False,
                },
            },
            "required": ["iri"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_readonly_sparql",
        "description": (
            "Run a bounded read-only SPARQL SELECT/ASK/CONSTRUCT/DESCRIBE query "
            "against GraphDB. UPDATE and federated SERVICE are blocked."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 500,
                    "default": 200,
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_platform_snapshot",
        "description": (
            "Get high-level deterministic platform statistics from DWH, "
            "GraphDB, parser metadata and known source coverage."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_source_coverage",
        "description": (
            "Get source-coverage evidence, including known public archive gaps."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_recent_reports",
        "description": "Get summaries of recent stored AI reports.",
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "default": 5,
                }
            },
            "additionalProperties": False,
        },
    },
]

# Explicit domain schemas keep water retrieval separate from free-form query
# languages and provider/network configuration.
DECISION_TOOLS.extend(water_tool_schemas())


def _block_dict(block: Any) -> dict[str, Any]:
    if hasattr(block, "model_dump"):
        return block.model_dump()
    if isinstance(block, dict):
        return block

    result = {"type": getattr(block, "type", "")}
    for attr in ("id", "name", "input", "text"):
        if hasattr(block, attr):
            result[attr] = getattr(block, attr)
    return result


def _usage_dict(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "model_dump"):
        return value.model_dump()
    return str(value)


def _bounded_tool_result(value: Any, max_chars: int = 60000) -> str:
    """Serialize tool evidence without allowing one result to exhaust context."""

    rendered = json.dumps(value, ensure_ascii=False, default=str)
    if len(rendered) <= max_chars:
        return rendered
    if isinstance(value, dict):
        for key in ("rows", "datasets", "results", "reports", "bindings"):
            items = value.get(key)
            if not isinstance(items, list):
                continue
            compact = {name: item for name, item in value.items() if name != key}
            compact[key] = []
            compact[f"{key}_total"] = len(items)
            compact[f"{key}_truncated"] = True
            for item in items:
                compact[key].append(item)
                candidate = json.dumps(compact, ensure_ascii=False, default=str)
                if len(candidate) > max_chars:
                    compact[key].pop()
                    break
            return json.dumps(compact, ensure_ascii=False, default=str)
    return json.dumps(
        {
            "payload_truncated": True,
            "preview": rendered[: max(0, max_chars - 100)],
        },
        ensure_ascii=False,
    )


class AnthropicDecisionProvider:
    def __init__(self, *, model: str | None = None, api_key: str | None = None) -> None:
        api_key = (api_key or os.getenv("ANTHROPIC_API_KEY", "")).strip()
        model = (model or os.getenv("CLAUDE_MODEL", "")).strip()

        if not api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not configured in the project .env"
            )
        if not model:
            raise RuntimeError(
                "CLAUDE_MODEL is not configured in the project .env"
            )

        import anthropic

        self.model = model
        self.client = anthropic.Anthropic(api_key=api_key)
        self.sdk_version = getattr(anthropic, "__version__", "unknown")

    def _create_message(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
    ):
        # Intentionally no `temperature` kwarg here.
        # The installed Anthropic SDK in this project rejects it.
        return self.client.messages.create(
            model=self.model,
            max_tokens=2400,
            system=system_prompt,
            messages=messages,
            tools=DECISION_TOOLS,
        )

    def generate(
        self,
        *,
        question: str,
        system_prompt: str,
        tool_runner: Callable[[str, dict[str, Any]], Any],
    ) -> tuple[str, dict[str, Any]]:
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": question}
        ]
        tool_trace: list[dict[str, Any]] = []
        last_text = ""

        for _ in range(5):
            response = self._create_message(
                system_prompt=system_prompt,
                messages=messages,
            )

            blocks = [_block_dict(block) for block in response.content]

            texts = [
                str(block.get("text") or "")
                for block in blocks
                if block.get("type") == "text"
            ]
            if texts:
                last_text = "\n".join(
                    text for text in texts if text
                ).strip()

            tool_uses = [
                block
                for block in blocks
                if block.get("type") == "tool_use"
            ]

            if not tool_uses:
                return last_text, {
                    "model": self.model,
                    "sdk_version": self.sdk_version,
                    "stop_reason": getattr(response, "stop_reason", None),
                    "tool_trace": tool_trace,
                    "usage": _usage_dict(getattr(response, "usage", None)),
                }

            messages.append(
                {
                    "role": "assistant",
                    "content": blocks,
                }
            )

            tool_results: list[dict[str, Any]] = []

            for call in tool_uses:
                name = str(call.get("name") or "")
                inputs = call.get("input") or {}

                try:
                    result = tool_runner(name, inputs)
                    is_error = False
                except Exception as exc:
                    result = {"error": str(exc)}
                    is_error = True

                tool_trace.append(
                    {
                        "tool": name,
                        "input": inputs,
                        "is_error": is_error,
                    }
                )

                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": call.get("id"),
                        "is_error": is_error,
                        "content": _bounded_tool_result(result),
                    }
                )

            messages.append(
                {
                    "role": "user",
                    "content": tool_results,
                }
            )

        if last_text:
            return last_text, {
                "model": self.model,
                "sdk_version": self.sdk_version,
                "tool_trace": tool_trace,
                "warning": "tool loop limit reached",
            }

        raise RuntimeError(
            "Anthropic Decision Agent did not produce a final text response"
        )


class AnthropicDigestProvider:
    """Claude-backed narrative layer for deterministic platform metrics."""

    def __init__(self) -> None:
        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        self.model = os.getenv("CLAUDE_MODEL", "").strip()
        if not api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not configured in the project .env"
            )
        if not self.model:
            raise RuntimeError(
                "CLAUDE_MODEL is not configured in the project .env"
            )

        import anthropic

        self.client = anthropic.Anthropic(api_key=api_key)
        self.sdk_version = getattr(anthropic, "__version__", "unknown")

    @staticmethod
    def _system_prompt() -> str:
        return (
            "Ты Data Digest Agent платформы AI-For-Energy. "
            "Тебе переданы только детерминированно рассчитанные метрики. "
            "Не придумывай числа и факты. Если поле недоступно, так и напиши. "
            "Статус parser-а трактуй строго по returncode: 0 = успех; "
            "10 = pipeline failed; 20 = acceptance failed; "
            "30 = pipeline + acceptance failed. "
            "Код parser-а 30 означает одновременный сбой pipeline "
            "и production acceptance; никогда не называй такой запуск успешным. "
            "Сформируй короткий профессиональный Markdown-отчет на русском: "
            "что доступно, DWH, GraphDB, источники и покрытие, "
            "пробелы/ошибки и что проверить дальше."
        )

    def generate(self, *, payload: dict[str, Any]) -> str:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=1800,
            system=self._system_prompt(),
            messages=[
                {
                    "role": "user",
                    "content": json.dumps(
                        payload, ensure_ascii=False, default=str
                    ),
                }
            ],
        )
        texts = [
            str(getattr(block, "text", ""))
            for block in response.content
            if getattr(block, "type", "") == "text"
        ]
        content = "\n".join(text for text in texts if text).strip()
        if not content:
            raise RuntimeError("Anthropic Data Digest returned an empty response")
        return content

def provider_status() -> dict[str, Any]:
    anthropic_model = os.getenv("CLAUDE_MODEL", "").strip()
    anthropic_configured = bool(
        os.getenv("ANTHROPIC_API_KEY", "").strip()
        and anthropic_model
    )

    anthropic_sdk = None
    try:
        import anthropic

        anthropic_sdk = getattr(
            anthropic,
            "__version__",
            "unknown",
        )
    except Exception:
        pass

    from .ai_su_local import local_status

    ai_su = local_status()
    ai_su["planner_provider"] = "ai_su_local_semantic_research"
    ai_su["claude_fallback_available"] = anthropic_configured

    return {
        "decision_agent": {
            "provider": "anthropic",
            "configured": anthropic_configured,
            "model": anthropic_model or None,
            "sdk_version": anthropic_sdk,
        },
        "data_digest_agent": {
            "provider": "anthropic",
            "configured": anthropic_configured,
            "model": anthropic_model or None,
            "sdk_version": anthropic_sdk,
        },
        "decision_models": {
            "default": "claude",
            "options": [
                {
                    "id": "claude",
                    "label": "Claude",
                    "configured": anthropic_configured,
                    "available": anthropic_configured,
                    "model": anthropic_model or None,
                },
                {
                    "id": "ai_su_local",
                    "label": "AI-Su Local",
                    **ai_su,
                },
            ],
        },
    }
