"""Optional AI-Su v0.3.0 evidence synthesizer.

The local model owns only the bounded semantic response. Retrieval, sufficiency,
opaque identifiers and the authoritative decision remain backend-owned.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

from .adaptive_evidence import DecisionState
from .deterministic_envelope import (
    assemble_external_response,
    build_anthropic_synthesis_view,
    contains_opaque_identifier,
    parse_internal_response,
)


AI_SU_CONTRACT_VERSION = "v0.3.0"
AI_SU_MODEL_REPOSITORY = "TimurIshmurzinDS/AI-Su-model-8b"
AI_SU_MODEL_REVISION = "86e31823a05b23b1bfa236424d7581501d4c2e94"
AI_SU_EVALUATION_CONTRACT = "2ea1ea0"

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

SYSTEM_PROMPT = (
    "You synthesize Ile-Balkhash platform evidence. Return one JSON object only. "
    "Use only supplied facts; missing is not zero. Never infer identity. Decisions: "
    "SATISFIED, INSUFFICIENT, CONFLICTING, NOT_APPLICABLE. Cite only supplied E aliases."
)


def _compact_local_value(value: Any, *, depth: int = 0) -> Any:
    """Keep production prompts inside the frozen 896-token input boundary."""
    if isinstance(value, str):
        return value[:240]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if depth > 7:
        return "<NESTING_LIMIT>"
    if isinstance(value, dict):
        return {
            str(key): _compact_local_value(child, depth=depth + 1)
            for key, child in list(value.items())[:10]
            if key not in {"sql", "columns", "limit"}
        }
    if isinstance(value, (list, tuple)):
        result = [
            _compact_local_value(child, depth=depth + 1)
            for child in list(value)[:3]
        ]
        if len(value) > 3:
            result.append({"truncated_items": len(value) - 3})
        return result
    return str(value)[:600]


def _compact_evidence_value(value: Any) -> Any:
    """Preserve representative facts while bounding raw retrieval payloads."""
    if not isinstance(value, dict):
        return _compact_local_value(value)
    rows = value.get("rows")
    if not isinstance(rows, list):
        return _compact_local_value(value)
    compact_rows = []
    for row in rows[:2]:
        if isinstance(row, dict):
            compact_rows.append({
                str(key): _compact_local_value(child)
                for key, child in list(row.items())[:6]
            })
        else:
            compact_rows.append(_compact_local_value(row))
    return {
        "row_count": value.get("row_count", len(rows)),
        "rows": compact_rows,
        **({"truncated_rows": len(rows) - len(compact_rows)} if len(rows) > len(compact_rows) else {}),
    }


def _endpoint() -> str:
    return os.getenv("AI_SU_LOCAL_URL", "http://127.0.0.1:8010").rstrip("/")


def is_enabled() -> bool:
    return os.getenv("AI_SU_LOCAL_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on",
    }


def local_status(*, probe: bool = True) -> dict[str, Any]:
    status: dict[str, Any] = {
        "provider": "ai_su_local",
        "configured": is_enabled(),
        "available": False,
        "model": os.getenv("AI_SU_LOCAL_MODEL", AI_SU_MODEL_REPOSITORY),
        "revision": AI_SU_MODEL_REVISION,
        "contract_version": AI_SU_CONTRACT_VERSION,
        "evaluation_contract": AI_SU_EVALUATION_CONTRACT,
        "endpoint": _endpoint(),
    }
    if not status["configured"] or not probe:
        return status
    try:
        response = httpx.get(f"{_endpoint()}/health", timeout=0.75)
        response.raise_for_status()
        body = response.json()
        status["available"] = bool(body.get("ready"))
        status["service"] = body
    except Exception:
        status["available"] = False
    return status


def _authoritative_internal_decision(decision: DecisionState) -> str:
    return {
        DecisionState.ANSWER: "SATISFIED",
        DecisionState.PARTIAL: "INSUFFICIENT",
        DecisionState.ABSTAIN: "NOT_APPLICABLE",
        DecisionState.RETRIEVE_MORE: "INSUFFICIENT",
    }.get(decision, "INSUFFICIENT")


def _report(
    answer: str,
    unsupported: list[str],
    decision: DecisionState,
    *,
    deterministic_guard: bool = False,
    evidence_summary: list[str] | None = None,
) -> str:
    limitations = [f"- {item}" for item in unsupported]
    if deterministic_guard:
        limitations.append(
            "- Единица измерения выработки отсутствует в источнике; "
            "unit_status=UNSPECIFIED_IN_SOURCE."
        )
    if decision != DecisionState.ANSWER:
        limitations.insert(
            0,
            f"- Backend decision is {decision.value}; one or more mandatory evidence requirements are not fully satisfied.",
        )
    if not limitations:
        limitations.append("- None declared by the model.")
    limitations_text = "\n".join(limitations)
    method = (
        "AI-Su Local выполнила evidence synthesis; backend unit guard детерминированно "
        "сохранил обязательное разделение показателей и исходные единицы."
        if deterministic_guard
        else "AI-Su Local сформировала фактический вывод только из переданного backend evidence; "
        "достаточность и итоговый decision определены backend."
    )
    evidence_lines = evidence_summary or ["- Backend не передал модели пригодные для показа ссылки на evidence."]
    evidence_text = "\n".join(evidence_lines)
    sufficiency = {
        DecisionState.ANSWER: "Достаточно для ответа в заявленных границах.",
        DecisionState.PARTIAL: "Частично достаточно: подтверждённые факты приведены, более сильный вывод ограничен.",
        DecisionState.ABSTAIN: "Недостаточно применимых данных для предметного ответа.",
        DecisionState.RETRIEVE_MORE: "Нужно дополнительное извлечение данных.",
    }.get(decision, "Частично достаточно.")
    return (
        f"<!-- authoritative-decision:{decision.value} -->\n\n"
        f"# Фактический ответ\n\n{answer.strip()}\n\n"
        f"# Технические детали\n\n"
        f"## Использованные данные\n\n{evidence_text}\n\n"
        f"## Достаточность\n\n{sufficiency}\n\n"
        f"## Ограничения\n\n{limitations_text}\n\n"
        f"## Метод\n\n{method}"
    )


def _technical_evidence_summary(view: dict[str, Any], refs: tuple[str, ...]) -> list[str]:
    """Render safe human-facing evidence details without leaking internal identifiers."""
    selected = set(refs)
    lines: list[str] = []
    for item in view.get("evidence_items") or []:
        if selected and item.get("evidence_ref") not in selected:
            continue
        parts = [str(item.get("evidence_type") or "EVIDENCE")]
        time_range = item.get("time_range")
        if isinstance(time_range, dict) and (time_range.get("start") or time_range.get("end")):
            parts.append(f"период {time_range.get('start') or '—'} — {time_range.get('end') or '—'}")
        elif time_range:
            parts.append(f"период {time_range}")
        if item.get("unit"):
            parts.append(f"единица {item['unit']}")
        source = item.get("source")
        if isinstance(source, str) and source.strip():
            parts.append(f"источник {source[:160]}")
        elif isinstance(source, dict):
            label = next((source.get(key) for key in (
                "source_name", "dataset_name", "dataset", "table", "view", "title",
            ) if source.get(key)), None)
            if label:
                parts.append(f"источник {str(label)[:160]}")
        lines.append("- " + "; ".join(parts) + ".")
    return lines


def deterministic_fallback_report(
    question: str,
    evidence: dict[str, Any],
    decision: DecisionState,
    *,
    failure: str,
) -> str:
    """Expose retrieved human-readable facts when local JSON synthesis fails."""
    del question
    items = ((evidence.get("adaptive_evidence") or {}).get("evidence_items") or [])
    facts: list[str] = []
    row_total = 0
    blocked_keys = ("id", "iri", "uuid", "hash", "checksum", "subject", "predicate", "graph")
    for item in items:
        value = item.get("value") if isinstance(item, dict) else None
        rows = value.get("rows") if isinstance(value, dict) else None
        if not isinstance(rows, list):
            continue
        row_total += int(value.get("row_count") or len(rows))
        for row in rows:
            if not isinstance(row, dict):
                continue
            visible = []
            for key, child in row.items():
                lowered = str(key).casefold()
                if any(token in lowered for token in blocked_keys) or child in (None, "", []):
                    continue
                rendered = str(child)
                if contains_opaque_identifier(rendered):
                    continue
                visible.append(f"{key}: {rendered[:120]}")
                if len(visible) == 6:
                    break
            if visible:
                fact = "- " + "; ".join(visible) + "."
                if fact not in facts:
                    facts.append(fact)
            if len(facts) == 12:
                break
        if len(facts) == 12:
            break
    factual = "\n".join(facts) if facts else (
        "Backend извлёк evidence, но в нём нет безопасных человекочитаемых полей, "
        "которые можно вывести без искажения."
    )
    sufficiency = (
        "Backend классифицировал evidence как достаточный в заявленных границах."
        if decision == DecisionState.ANSWER else
        "Evidence частично отвечает на запрос; недостающие обязательные элементы не заменялись предположениями."
    )
    return (
        f"# Фактический ответ\n\nИзвлечено {row_total} строк evidence. Доступные факты:\n\n{factual}\n\n"
        f"# Технические детали\n\n## Достаточность\n\n{sufficiency}\n\n"
        f"## Ограничение синтеза\n\nЛокальная модель не сформировала валидный JSON-ответ "
        f"({failure}); поэтому backend показал извлечённые факты без генеративных дополнений."
    )


def _unit_answer_guard(question: str, view: dict[str, Any]) -> str | None:
    text = str(question or "").casefold()
    if not any(marker in text for marker in ("единиц", "unit", "измерен")):
        return None
    generation: dict[str, Any] | None = None
    discharge: dict[str, Any] | None = None
    for item in view.get("evidence_items") or []:
        value = item.get("value") if isinstance(item, dict) else None
        for row in (value or {}).get("rows") or []:
            if not isinstance(row, dict):
                continue
            if "generation_unit" in row:
                generation = row
            if str(row.get("parameter_name") or "").casefold() == "discharge":
                discharge = row
    if generation is None or discharge is None:
        return None

    generation_unit = generation.get("generation_unit")
    generation_status = str(generation.get("unit_status") or "").strip()
    generation_text = str(generation_unit).strip() if generation_unit else "не указана в источнике"
    if generation_status and generation_status != "VERIFIED" and generation_status not in generation_text:
        generation_text += f" ({generation_status})"
    fact_count = generation.get("fact_count")
    year_start = generation.get("period_start_year")
    year_end = generation.get("period_end_year")
    def count_text(value: Any, forms: tuple[str, str, str]) -> str:
        try:
            number = int(value)
        except (TypeError, ValueError):
            return str(value)
        tail = number % 100
        if 11 <= tail <= 14:
            form = forms[2]
        elif number % 10 == 1:
            form = forms[0]
        elif 2 <= number % 10 <= 4:
            form = forms[1]
        else:
            form = forms[2]
        return f"{number:,}".replace(",", " ") + f" {form}"

    generation_scope = (
        f"; {count_text(fact_count, ('факт', 'факта', 'фактов'))}, {year_start}–{year_end}"
        if fact_count is not None and year_start is not None and year_end is not None
        else ""
    )
    discharge_scope = ""
    if discharge.get("observation_count") is not None:
        discharge_scope = "; " + count_text(
            discharge["observation_count"],
            ("наблюдение", "наблюдения", "наблюдений"),
        )
    if discharge.get("period_start") and discharge.get("period_end"):
        discharge_scope += f", {discharge['period_start']}–{discharge['period_end']}"
    return (
        f"Выработка ГЭС: единица {generation_text}{generation_scope}. "
        f"Расход воды: {discharge.get('unit') or 'единица не указана'}{discharge_scope}."
    )


@dataclass
class AiSuEvidenceSynthesizer:
    timeout_seconds: float = 180.0

    def _invoke(self, messages: list[dict[str, str]]) -> tuple[str, dict[str, Any]]:
        headers = {"Content-Type": "application/json"}
        api_key = os.getenv("AI_SU_LOCAL_API_KEY", "").strip()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        response = httpx.post(
            f"{_endpoint()}/v1/generate",
            headers=headers,
            json={
                "messages": messages,
                "max_new_tokens": 128,
                "do_sample": False,
                "enable_thinking": False,
                "contract_version": AI_SU_CONTRACT_VERSION,
            },
            timeout=self.timeout_seconds,
        )
        if getattr(response, "is_error", False):
            raise RuntimeError(
                f"AI_SU_LOCAL_HTTP_{response.status_code}: {response.text[:360]}; "
                f"prompt_chars={sum(len(item.get('content') or '') for item in messages)}"
            )
        response.raise_for_status()
        body = response.json()
        raw = str(body.get("text") or "").strip()
        if not raw:
            raise RuntimeError("AI_SU_LOCAL_EMPTY_OUTPUT")
        return raw, body

    def synthesize(
        self,
        *,
        question: str,
        evidence: dict[str, Any],
        authoritative_decision: DecisionState,
    ) -> tuple[str, dict[str, Any]]:
        view, aliases, _ = build_anthropic_synthesis_view(evidence, maximum_items=2)
        full_view = view
        guarded_answer = _unit_answer_guard(question, view)
        compact_items = []
        for item in view.get("evidence_items") or []:
            compact_items.append({
                "evidence_ref": item.get("evidence_ref"),
                "evidence_type": item.get("evidence_type"),
                "epistemic_type": item.get("epistemic_type"),
                "value": _compact_evidence_value(item.get("value")),
                "unit": item.get("unit"),
                "time_range": item.get("time_range"),
                "source": item.get("source"),
            })
        raw_coverage = dict(view.get("coverage") or {})
        coverage = {
            "decision": raw_coverage.get("decision"),
            "missing_mandatory": list(raw_coverage.get("missing_mandatory") or [])[:6],
            "requirements": [
                {
                    "type": item.get("evidence_type") or item.get("type"),
                    "status": item.get("status"),
                    "reason": str(item.get("reason") or "")[:120],
                }
                for item in (raw_coverage.get("requirements") or [])[:4]
                if isinstance(item, dict)
            ],
        }
        coverage["decision"] = {
            "ANSWER": "SATISFIED",
            "PARTIAL": "INSUFFICIENT",
            "ABSTAIN": "NOT_APPLICABLE",
            "RETRIEVE_MORE": "INSUFFICIENT",
        }.get(str(coverage.get("decision") or ""), "INSUFFICIENT")
        view = _compact_local_value({
            "contract": view.get("contract"),
            "evidence_items": compact_items,
            "coverage": coverage,
            "has_conflicts": bool(view.get("conflicts")),
        })
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Question: {question}\nEvidence mode: E_QLORA_EVIDENCE_PIPELINE\n"
                    f"Evidence:\n{json.dumps(view, ensure_ascii=False, default=str)}\n"
                    "Return keys decision, answer, evidence_refs, unsupported_claims only. "
                    "Use only E aliases. Give the fullest factual answer, <=65 words; put gaps in "
                    "unsupported_claims. Never emit IDs, UUIDs, hashes, tools, stores or reasoning."
                ),
            },
        ]
        raw, service_meta = self._invoke(messages)
        retry_used = False
        try:
            internal = parse_internal_response(raw)
        except (ValueError, json.JSONDecodeError):
            retry_used = True
            retry_messages = [dict(item) for item in messages]
            retry_messages[-1]["content"] += (
                "\nSTRICT FORMAT RETRY: start the response from scratch. Return one complete valid JSON "
                "object with exactly these top-level keys in this order: decision, answer, evidence_refs, "
                "unsupported_claims. No markdown or extra text."
            )
            raw, service_meta = self._invoke(retry_messages)
            internal = parse_internal_response(raw)

        envelope = assemble_external_response(internal, aliases)
        if envelope.violations:
            raise ValueError("AI_SU_LOCAL_EVIDENCE_ALIAS_VIOLATION")
        if re.fullmatch(r"\s*E\d+(?:\s*[,;]\s*E\d+)*\s*", str(envelope.response["answer"]), re.I):
            raise ValueError("AI_SU_LOCAL_ALIAS_ONLY_ANSWER")
        if contains_opaque_identifier(
            str(envelope.response["answer"])
            + " "
            + " ".join(envelope.response["unsupported_claims"])
        ):
            raise ValueError("AI_SU_LOCAL_OPAQUE_IDENTIFIER_OUTPUT")
        model_decision = str(envelope.response["decision"])
        authoritative = _authoritative_internal_decision(authoritative_decision)
        report = _report(
            guarded_answer or str(envelope.response["answer"]),
            list(envelope.response["unsupported_claims"]),
            authoritative_decision,
            deterministic_guard=guarded_answer is not None,
            evidence_summary=_technical_evidence_summary(
                full_view, tuple(envelope.validated_evidence_refs)
            ),
        )
        return report, {
            "provider_requested": "ai_su_local",
            "provider_effective": "ai_su_local",
            "model": os.getenv("AI_SU_LOCAL_MODEL", AI_SU_MODEL_REPOSITORY),
            "model_revision": AI_SU_MODEL_REVISION,
            "contract_version": AI_SU_CONTRACT_VERSION,
            "evaluation_contract": AI_SU_EVALUATION_CONTRACT,
            "schema_retry_used": retry_used,
            "model_decision": model_decision,
            "authoritative_decision": authoritative,
            "decision_overridden_by_backend": model_decision != authoritative,
            "deterministic_answer_guard": (
                "GENERATION_AND_DISCHARGE_UNITS"
                if guarded_answer is not None
                else None
            ),
            "validated_evidence_refs": list(envelope.validated_evidence_refs),
            "alias_violations": list(envelope.violations),
            "deterministic_aliases": {
                item.alias: item.evidence_id for item in aliases
            },
            "service": {
                key: value for key, value in service_meta.items() if key != "text"
            },
        }
