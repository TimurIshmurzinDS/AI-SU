from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

import httpx
from dotenv import load_dotenv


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


class AnthropicDecisionProvider:
    def __init__(self) -> None:
        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        model = os.getenv("CLAUDE_MODEL", "").strip()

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
                        "content": json.dumps(
                            result,
                            ensure_ascii=False,
                            default=str,
                        ),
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


class OllamaDigestProvider:
    """Local digest provider with native, OpenAI-compatible and CLI fallbacks."""

    def __init__(self) -> None:
        self.base_url = os.getenv(
            "OLLAMA_BASE_URL",
            "http://127.0.0.1:11434",
        ).rstrip("/")
        self.model = os.getenv("OLLAMA_MODEL", "qwen3:8b").strip()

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

    @staticmethod
    def _payload_text(payload: dict[str, Any]) -> str:
        return json.dumps(payload, ensure_ascii=False, default=str)

    def _candidate_bases(self) -> list[str]:
        extra = [
            value.strip().rstrip("/")
            for value in os.getenv("OLLAMA_ALT_BASE_URLS", "").split(",")
            if value.strip()
        ]
        values = [
            self.base_url,
            "http://127.0.0.1:11434",
            "http://localhost:11434",
            *extra,
        ]
        result: list[str] = []
        for value in values:
            if value and value not in result:
                result.append(value)
        return result

    @staticmethod
    def _brief_exc(exc: Exception) -> str:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
        if status is not None:
            return f"HTTP {status}"
        name = type(exc).__name__
        text = str(exc).strip().replace("\n", " ")
        if len(text) > 150:
            text = text[:147] + "..."
        return f"{name}: {text}" if text else name

    def _native_chat(self, base_url: str, payload: dict[str, Any]) -> str:
        response = httpx.post(
            f"{base_url}/api/chat",
            json={
                "model": self.model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": self._system_prompt()},
                    {"role": "user", "content": self._payload_text(payload)},
                ],
                "options": {"temperature": 0.1},
            },
            timeout=180.0,
        )
        response.raise_for_status()
        content = ((response.json().get("message") or {}).get("content") or "").strip()
        if not content:
            raise RuntimeError("empty /api/chat response")
        return content

    def _native_generate(self, base_url: str, payload: dict[str, Any]) -> str:
        response = httpx.post(
            f"{base_url}/api/generate",
            json={
                "model": self.model,
                "stream": False,
                "prompt": self._system_prompt() + "\n\nDATA JSON:\n" + self._payload_text(payload),
                "options": {"temperature": 0.1},
            },
            timeout=180.0,
        )
        response.raise_for_status()
        content = str(response.json().get("response") or "").strip()
        if not content:
            raise RuntimeError("empty /api/generate response")
        return content

    def _openai_compatible(self, base_url: str, payload: dict[str, Any]) -> str:
        response = httpx.post(
            f"{base_url}/v1/chat/completions",
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": self._system_prompt()},
                    {"role": "user", "content": self._payload_text(payload)},
                ],
                "temperature": 0.1,
                "stream": False,
            },
            timeout=180.0,
        )
        response.raise_for_status()
        choices = response.json().get("choices") or []
        content = ""
        if choices:
            content = ((choices[0].get("message") or {}).get("content") or "").strip()
        if not content:
            raise RuntimeError("empty /v1/chat/completions response")
        return content

    def _cli_generate(self, payload: dict[str, Any]) -> str:
        executable = shutil.which("ollama")
        if not executable:
            raise RuntimeError("ollama executable is not in PATH")

        prompt = self._system_prompt() + "\n\nDATA JSON:\n" + self._payload_text(payload)
        env = os.environ.copy()
        if self.base_url:
            env.setdefault("OLLAMA_HOST", self.base_url)

        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        completed = subprocess.run(
            [executable, "run", self.model, prompt],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=240,
            env=env,
            creationflags=creationflags,
        )

        if completed.returncode != 0:
            stderr = (completed.stderr or "").strip()
            if len(stderr) > 350:
                stderr = stderr[:347] + "..."
            raise RuntimeError(stderr or f"ollama run exited with {completed.returncode}")

        content = (completed.stdout or "").strip()
        if not content:
            raise RuntimeError("ollama CLI returned an empty response")
        return content

    def generate(self, *, payload: dict[str, Any]) -> str:
        errors: list[str] = []

        for base_url in self._candidate_bases():
            for label, method in (
                ("api/chat", self._native_chat),
                ("api/generate", self._native_generate),
                ("v1/chat/completions", self._openai_compatible),
            ):
                try:
                    return method(base_url, payload)
                except Exception as exc:
                    errors.append(f"{base_url} {label}: {self._brief_exc(exc)}")

        cli_enabled = os.getenv("OLLAMA_CLI_FALLBACK", "1").strip().lower() not in {
            "0", "false", "no", "off"
        }
        if cli_enabled:
            try:
                return self._cli_generate(payload)
            except Exception as exc:
                errors.append("ollama CLI: " + self._brief_exc(exc))

        compact = "; ".join(errors[-5:])
        if len(compact) > 650:
            compact = compact[:647] + "..."

        raise RuntimeError(
            "Local Data Digest model is unavailable. "
            f"model={self.model}. " + compact
        )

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

    ollama = OllamaDigestProvider()
    ollama_ok = False
    ollama_models: list[str] = []
    ollama_error = None
    endpoint_mode = None

    try:
        response = httpx.get(
            f"{ollama.base_url}/api/tags",
            timeout=3.0,
        )
        response.raise_for_status()
        ollama_ok = True
        endpoint_mode = "ollama-native"
        ollama_models = [
            str(item.get("name"))
            for item in response.json().get("models", [])
            if item.get("name")
        ][:30]
    except Exception as native_exc:
        try:
            response = httpx.get(
                f"{ollama.base_url}/v1/models",
                timeout=3.0,
            )
            response.raise_for_status()
            ollama_ok = True
            endpoint_mode = "openai-compatible"
            ollama_models = [
                str(item.get("id"))
                for item in response.json().get("data", [])
                if item.get("id")
            ][:30]
        except Exception as compat_exc:
            ollama_error = (
                f"/api/tags: {native_exc}; "
                f"/v1/models: {compat_exc}"
            )

    return {
        "decision_agent": {
            "provider": "anthropic",
            "configured": anthropic_configured,
            "model": anthropic_model or None,
            "sdk_version": anthropic_sdk,
        },
        "data_digest_agent": {
            "provider": "ollama/local",
            "reachable": ollama_ok,
            "endpoint_mode": endpoint_mode,
            "base_url": ollama.base_url,
            "model": ollama.model,
            "installed_models": ollama_models,
            "error": ollama_error,
        },
    }
