"""Optional AI-Su v0.3.0 evidence synthesizer.

The local model owns only the bounded semantic response. Retrieval, sufficiency,
opaque identifiers and the authoritative decision remain backend-owned.
"""
from __future__ import annotations

import json
import os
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
    "You are the AI-For-Energy planner/synthesizer for the Ile-Balkhash "
    "evidence platform. Return one JSON object only and no chain-of-thought. "
    "Use only supplied evidence. Never infer identity from proximity/name "
    "similarity and never treat missing values as zero. Decisions are "
    "SATISFIED, INSUFFICIENT, CONFLICTING, NOT_APPLICABLE. Each factual claim "
    "must select only supplied short evidence aliases."
)


def _compact_local_value(value: Any, *, depth: int = 0) -> Any:
    """Keep production prompts inside the frozen 896-token input boundary."""
    if isinstance(value, str):
        return value[:600]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if depth > 7:
        return "<NESTING_LIMIT>"
    if isinstance(value, dict):
        return {
            str(key): _compact_local_value(child, depth=depth + 1)
            for key, child in list(value.items())[:24]
            if key not in {"sql", "columns", "limit"}
        }
    if isinstance(value, (list, tuple)):
        result = [
            _compact_local_value(child, depth=depth + 1)
            for child in list(value)[:8]
        ]
        if len(value) > 8:
            result.append({"truncated_items": len(value) - 8})
        return result
    return str(value)[:600]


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


def _report(answer: str, unsupported: list[str], decision: DecisionState) -> str:
    limitations = [f"- {item}" for item in unsupported]
    if decision != DecisionState.ANSWER:
        limitations.insert(
            0,
            f"- Backend decision is {decision.value}; one or more mandatory evidence requirements are not fully satisfied.",
        )
    if not limitations:
        limitations.append("- None declared by the model.")
    limitations_text = "\n".join(limitations)
    return (
        f"<!-- authoritative-decision:{decision.value} -->\n\n"
        f"# Вывод\n\n{answer.strip()}\n\n"
        f"# Ограничения evidence\n\n{limitations_text}\n\n"
        "# Метод\n\nAI-Su Local сформировала краткий вывод только из переданного backend evidence; "
        "достаточность и итоговый decision определены backend."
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
        view, aliases, _ = build_anthropic_synthesis_view(evidence, maximum_items=8)
        compact_items = []
        for item in view.get("evidence_items") or []:
            compact_items.append({
                "evidence_ref": item.get("evidence_ref"),
                "evidence_type": item.get("evidence_type"),
                "epistemic_type": item.get("epistemic_type"),
                "value": item.get("value"),
                "unit": item.get("unit"),
                "time_range": item.get("time_range"),
                "source": item.get("source"),
            })
        coverage = dict(view.get("coverage") or {})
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
            "computations": view.get("computations"),
            "conflicts": view.get("conflicts"),
        })
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Question: {question}\nEvidence mode: E_QLORA_EVIDENCE_PIPELINE\n"
                    f"Evidence:\n{json.dumps(view, ensure_ascii=False, default=str)}\n"
                    "Return exactly four keys: decision, answer, evidence_refs, unsupported_claims. "
                    "evidence_refs may contain only supplied E aliases. answer <=35 words. "
                    "Do not emit canonical IDs, evidence IDs, asset IDs, UUIDs, hashes, tools, stores, "
                    "citations, provenance IDs, or hidden reasoning."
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
        if contains_opaque_identifier(
            str(envelope.response["answer"])
            + " "
            + " ".join(envelope.response["unsupported_claims"])
        ):
            raise ValueError("AI_SU_LOCAL_OPAQUE_IDENTIFIER_OUTPUT")
        model_decision = str(envelope.response["decision"])
        authoritative = _authoritative_internal_decision(authoritative_decision)
        report = _report(
            str(envelope.response["answer"]),
            list(envelope.response["unsupported_claims"]),
            authoritative_decision,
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
            "validated_evidence_refs": list(envelope.validated_evidence_refs),
            "alias_violations": list(envelope.violations),
            "deterministic_aliases": {
                item.alias: item.evidence_id for item in aliases
            },
            "service": {
                key: value for key, value in service_meta.items() if key != "text"
            },
        }
