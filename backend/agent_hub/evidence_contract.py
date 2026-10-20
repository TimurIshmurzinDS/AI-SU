"""Deterministic evidence contract for production Anthropic synthesis.

This module deliberately does not retrieve evidence or ask a model to classify it.
It derives a compact contract from the already completed backend evidence bundle.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable


STATISTICAL_PAIR_KEYS = ("paired_observation_count", "paired_quarter_count")
STATISTICAL_CORRELATION_KEYS = ("pearson_correlation", "pearson")
COVERAGE_KEYS = ("coverage_threshold_met", "meets_coverage_threshold")
MINIMUM_STATISTICAL_PAIR_COUNT = 2
PROTECTED_RELATIONS = {
    "locatedon": (
        r"\blocated\s+on\b",
        r"\bрасполож\w*\s+на\s+рек\w*",
    ),
    "usesreservoir": (
        r"\buses?\s+(?:the\s+)?reservoir\b",
        r"\bиспольз\w*\s+водохранилищ\w*",
    ),
    "hasobservationsummary": (
        r"\bhas\s+(?:an?\s+)?observation\s+summary\b",
        r"\bиме\w*\s+сводк\w*\s+наблюден\w*",
    ),
    "tributaryof": (
        r"\btributary\s+of\b",
        r"\bприток\w*\s+(?:реки\s+)?",
    ),
    "flowsinto": (
        r"\bflows?\s+into\b",
        r"\bвпада\w*\s+в\b",
    ),
}
SCHEMA_PREDICATES = frozenset(PROTECTED_RELATIONS)
WATER_EVIDENCE_KINDS = frozenset({
    "OBSERVATION", "FORECAST", "SATELLITE_DERIVED", "TOPOLOGY_DIRECT",
    "TOPOLOGY_COMPUTED", "REFERENCE_ONLY",
})


def classify_water_evidence(envelope: dict[str, Any]) -> str:
    """Return a validated epistemic class for one bounded water-tool result."""
    kind = str(envelope.get("evidence_kind") or "").strip().upper()
    if kind not in WATER_EVIDENCE_KINDS:
        raise ValueError(f"Unsupported water evidence kind: {kind or 'EMPTY'}")
    return kind


def validate_water_evidence_bundle(envelopes: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Validate facts before they are eligible for natural-language synthesis."""
    blockers: list[str] = []
    warnings: list[str] = []
    rules = ["MISSING_VALUES_ARE_NOT_ZERO"]
    classifications: list[dict[str, Any]] = []

    for index, envelope in enumerate(envelopes):
        try:
            kind = classify_water_evidence(envelope)
        except ValueError:
            blockers.append("WATER_EVIDENCE_KIND_INVALID")
            continue
        data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
        provenance = envelope.get("provenance") if isinstance(envelope.get("provenance"), dict) else {}
        item_blockers = [str(value) for value in envelope.get("blockers") or [] if value]
        blockers.extend(item_blockers)
        classifications.append({
            "index": index,
            "evidence_kind": kind,
            "tool": provenance.get("tool"),
            "blockers": item_blockers,
        })
        if not provenance.get("tool") or provenance.get("read_only") is not True:
            blockers.append("EVIDENCE_PROVENANCE_MISSING")

        if kind == "OBSERVATION":
            rules.append("OBSERVATION_REQUIRES_STATION_SCOPE")
            observations = data.get("observations") or []
            if not observations and not item_blockers:
                blockers.append("OBSERVATION_EVIDENCE_EMPTY")
            for row in observations:
                if not isinstance(row, dict):
                    blockers.append("OBSERVATION_RECORD_INVALID")
                    continue
                value = row.get("value_numeric") if "value_numeric" in row else row.get("value")
                if value is None:
                    blockers.append("NUMERIC_VALUE_MISSING")
                if not str(row.get("parameter_name") or row.get("parameter") or "").strip():
                    blockers.append("NUMERIC_PARAMETER_MISSING")
                if not str(row.get("unit") or "").strip():
                    blockers.append("NUMERIC_UNIT_MISSING")
                if not str(row.get("observation_date") or row.get("observed_at") or row.get("datetime") or "").strip():
                    blockers.append("EVIDENCE_TIME_MISSING")
                if not str(row.get("canonical_fact_id") or row.get("evidence_id") or "").strip():
                    blockers.append("EVIDENCE_RECORD_PROVENANCE_MISSING")
                if not str(row.get("station_entity_id") or row.get("station_name") or data.get("entity_id") or "").strip():
                    blockers.append("EVIDENCE_OBJECT_MISSING")

        if kind == "FORECAST":
            rules.append("FORECAST_IS_NOT_OBSERVATION")
            run = data.get("run") if isinstance(data.get("run"), dict) else {}
            if not run.get("run_id"):
                blockers.append("FORECAST_RUN_ID_MISSING")
            if not run.get("run_time"):
                blockers.append("FORECAST_RUN_TIME_MISSING")
            if not run.get("valid_times"):
                blockers.append("FORECAST_VALID_TIME_MISSING")
            if (run.get("freshness") or {}).get("stale"):
                warnings.append("FORECAST_RUN_STALE")

        if kind == "SATELLITE_DERIVED":
            rules.append("SATELLITE_DERIVED_IS_NOT_GAUGE_OBSERVATION")
            roles = data.get("roles") if isinstance(data.get("roles"), dict) else {}
            area = roles.get("surface_area_observation") if isinstance(roles.get("surface_area_observation"), dict) else {}
            if area.get("quantity") == "SURFACE_AREA_NOT_VOLUME":
                rules.append("SURFACE_AREA_IS_NOT_VOLUME")
            if data.get("association") is not None or "correlation" in str(data.get("caveat") or "").casefold():
                rules.append("CORRELATION_IS_NOT_CAUSATION")

        risk = data.get("risk_indicator") if isinstance(data.get("risk_indicator"), dict) else None
        if risk and str(risk.get("type") or "").upper() == "FLOOD":
            warning = str(risk.get("warning") or "").casefold()
            if "experimental" not in warning or "not a certified public warning" not in warning:
                blockers.append("EXPERIMENTAL_FLOOD_WARNING_MISSING")
            else:
                rules.append("FLOOD_RISK_IS_EXPERIMENTAL_NOT_PUBLIC_WARNING")

    unique_blockers = list(dict.fromkeys(blockers))
    return {
        "status": "ABSTAIN" if unique_blockers else "OK",
        "classifications": classifications,
        "blockers": unique_blockers,
        "warnings": list(dict.fromkeys(warnings)),
        "rules": list(dict.fromkeys(rules)),
    }


@dataclass(frozen=True)
class EvidenceContractState:
    statistical_analysis_available: bool
    paired_observation_count: int | None
    pearson_correlation: float | None
    causal_inference_allowed: bool
    coverage_threshold_met: bool | None
    confirmed_relations: tuple[str, ...] = ()
    confirmed_relation_predicates: tuple[str, ...] = ()
    missing_relations: tuple[str, ...] = ()
    ontology_predicates: tuple[str, ...] = ()
    supported_conclusions: tuple[str, ...] = ()
    forbidden_conclusions: tuple[str, ...] = ()
    conflicting_evidence: bool = False
    external_domain_knowledge_allowed: bool = False
    statistical_records: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    query_intent: str | None = None
    allowed_conclusions: tuple[str, ...] = ()
    water_resource_overview_satisfied: bool = False
    full_water_balance_satisfied: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ClaimViolation:
    code: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def _walk(value: Any, path: tuple[str, ...] = ()) -> Iterable[tuple[tuple[str, ...], Any]]:
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _walk(child, path + (str(key).casefold(),))
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            yield from _walk(child, path + (str(index),))


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _boolean(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in {"true", "yes", "1", "met", "satisfied"}:
            return True
        if normalized in {"false", "no", "0", "failed", "not_met", "insufficient"}:
            return False
    return None


def _first_present(mapping: dict[str, Any], keys: tuple[str, ...]) -> tuple[bool, Any]:
    for key in keys:
        if key in mapping:
            return True, mapping.get(key)
    return False, None


def _predicate_name(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    local = re.split(r"[/#:]", text)[-1]
    return re.sub(r"[^a-z0-9]", "", local.casefold())


def _relation_label(row: dict[str, Any]) -> str:
    return " | ".join(
        str(row.get(key) or "").strip()
        for key in ("subject", "predicate", "object")
    )


def _domain_context_requested(question: str) -> bool:
    normalized = " ".join(str(question or "").casefold().split())
    markers = (
        "physical mechanism",
        "theoretical context",
        "general literature",
        "domain knowledge",
        "физический механизм",
        "теоретический контекст",
        "общая литература",
        "общей литературой",
        "общеотраслевой контекст",
    )
    return any(marker in normalized for marker in markers)


def build_evidence_state(question: str, evidence: dict[str, Any]) -> EvidenceContractState:
    """Build a conservative synthesis contract from backend evidence only."""
    statistical_records: list[dict[str, Any]] = []
    confirmed_relations: set[str] = set()
    confirmed_predicates: set[str] = set()
    missing_relations: set[str] = set()
    ontology_predicates: set[str] = set()
    explicit_causal_allowance = False
    not_causal = False
    conflicting = False
    adaptive = evidence.get("adaptive_evidence") or {}
    query_intent = str(adaptive.get("query_intent") or "").strip().upper() or None
    allowed_conclusions = tuple(str(value) for value in adaptive.get("allowed_conclusions") or [])
    requirement_coverage = (adaptive.get("coverage") or {}).get("requirements") or []
    coverage_by_type = {
        str(item.get("evidence_type") or ""): str(item.get("status") or "")
        for item in requirement_coverage if isinstance(item, dict)
    }
    overview_satisfied = coverage_by_type.get("WATER_RESOURCE_DATA") == "SATISFIED"
    full_balance_satisfied = coverage_by_type.get("FULL_WATER_BALANCE") == "SATISFIED"

    for path, value in _walk(evidence):
        if (
            isinstance(value, str)
            and any(token in path for token in ("predicates", "ontology", "schema"))
            and (predicate := _predicate_name(value))
        ):
            ontology_predicates.add(predicate)
        if not isinstance(value, dict):
            continue

        pair_present, pair_raw = _first_present(value, STATISTICAL_PAIR_KEYS)
        correlation_present, correlation_raw = _first_present(value, STATISTICAL_CORRELATION_KEYS)
        coverage_present, coverage_raw = _first_present(value, COVERAGE_KEYS)
        interpretation = str(value.get("interpretation") or "").strip()
        if pair_present or correlation_present or coverage_present or interpretation:
            pair_number = _number(pair_raw)
            statistical_records.append(
                {
                    "path": ".".join(path),
                    "paired_observation_count": (
                        int(pair_number) if pair_number is not None else None
                    ),
                    "pearson_correlation": _number(correlation_raw),
                    "coverage_threshold_met": _boolean(coverage_raw),
                    "interpretation": interpretation or None,
                }
            )
        if "STATISTICAL_ASSOCIATION_NOT_CAUSAL" in interpretation.upper():
            not_causal = True
        if value.get("causal_inference_allowed") is True:
            explicit_causal_allowance = True

        path_text = ".".join(path)
        predicate = _predicate_name(value.get("predicate"))
        has_triple = all(str(value.get(key) or "").strip() for key in ("subject", "predicate", "object"))
        schema_path = any(token in path for token in ("schema", "vocabulary", "ontology", "predicates"))
        graph_path = any(token in path_text for token in ("graph", "sparql", "neighborhood", "relation"))
        if predicate and (schema_path or not has_triple):
            ontology_predicates.add(predicate)
        if has_triple and graph_path and not schema_path:
            relation = _relation_label(value)
            confirmed_relations.add(relation)
            if predicate:
                confirmed_predicates.add(predicate)

        status = str(value.get("status") or "").strip().upper()
        evidence_type = str(value.get("evidence_type") or value.get("type") or "").upper()
        if status in {"MISSING", "PARTIAL", "UNRESOLVED", "NOT_FOUND"} and (
            "RELATION" in evidence_type or "relation" in path_text
        ):
            relation_name = value.get("relation") or value.get("predicate") or value.get("name") or value.get("id")
            if relation_name:
                missing_relations.add(str(relation_name))
        if status in {"CONFLICT", "CONFLICTING"} or "conflict" in path_text and bool(value):
            conflicting = True

    # Empty conflict arrays should not turn the contract into CONFLICTING.
    for path, value in _walk(evidence):
        if path and "conflict" in path[-1] and isinstance(value, (list, tuple)) and value:
            conflicting = True

    pair_values = {
        record["paired_observation_count"]
        for record in statistical_records
        if record["paired_observation_count"] is not None
    }
    correlation_values = {
        record["pearson_correlation"]
        for record in statistical_records
        if record["pearson_correlation"] is not None
    }
    coverage_values = {
        record["coverage_threshold_met"]
        for record in statistical_records
        if record["coverage_threshold_met"] is not None
    }
    paired = next(iter(pair_values)) if len(pair_values) == 1 else None
    pearson = next(iter(correlation_values)) if len(correlation_values) == 1 else None
    coverage = next(iter(coverage_values)) if len(coverage_values) == 1 else None
    if False in coverage_values:
        coverage = False

    statistical_available = bool(
        statistical_records
        and pearson is not None
        and paired is not None
        and paired >= MINIMUM_STATISTICAL_PAIR_COUNT
        and coverage is not False
    )
    causal_allowed = bool(explicit_causal_allowance and not not_causal)

    supported: list[str] = []
    forbidden: list[str] = []
    if confirmed_relations:
        supported.append("Only the listed instantiated source-backed relations are confirmed.")
    overview_mode = query_intent in {"DOMAIN_OVERVIEW", "RESOURCE_INVENTORY", "WATER_BALANCE"}
    if overview_mode:
        supported.extend(allowed_conclusions)
        if overview_satisfied:
            supported.append("The retrieved evidence supports a water-resource overview.")
        if query_intent == "WATER_BALANCE" and not full_balance_satisfied:
            forbidden.append("A complete quantitative water balance is not supported because required components are missing.")
    else:
        if statistical_available:
            supported.append("The supplied deterministic result supports a statistical association.")
        else:
            forbidden.append("Statistical confirmation or quantified association is not supported.")
        if not causal_allowed:
            forbidden.append("Causal or impact conclusions are not supported.")
    if coverage is False:
        forbidden.append("A complete-coverage conclusion is not supported.")
    if ontology_predicates - confirmed_predicates:
        forbidden.append("Schema predicates without listed instances are not entity-level facts.")

    return EvidenceContractState(
        statistical_analysis_available=statistical_available,
        paired_observation_count=paired,
        pearson_correlation=pearson,
        causal_inference_allowed=causal_allowed,
        coverage_threshold_met=coverage,
        confirmed_relations=tuple(sorted(confirmed_relations)),
        confirmed_relation_predicates=tuple(sorted(confirmed_predicates)),
        missing_relations=tuple(sorted(missing_relations)),
        ontology_predicates=tuple(sorted(ontology_predicates)),
        supported_conclusions=tuple(supported),
        forbidden_conclusions=tuple(forbidden),
        conflicting_evidence=conflicting,
        external_domain_knowledge_allowed=_domain_context_requested(question),
        statistical_records=tuple(statistical_records),
        query_intent=query_intent,
        allowed_conclusions=allowed_conclusions,
        water_resource_overview_satisfied=overview_satisfied,
        full_water_balance_satisfied=full_balance_satisfied,
    )


def render_evidence_state(state: EvidenceContractState) -> str:
    """Render stable, explicit runtime state without query-specific prompt mutation."""
    def scalar(value: Any) -> str:
        if value is None:
            return "null"
        if isinstance(value, bool):
            return str(value).lower()
        return str(value)

    return "\n".join(
        (
            "EVIDENCE_STATE",
            f"USER_INTENT: {scalar(state.query_intent)}",
            f"WATER_RESOURCE_OVERVIEW_SATISFIED: {scalar(state.water_resource_overview_satisfied)}",
            f"FULL_WATER_BALANCE_SATISFIED: {scalar(state.full_water_balance_satisfied)}",
            f"STATISTICAL_ANALYSIS_AVAILABLE: {scalar(state.statistical_analysis_available)}",
            f"PAIRED_OBSERVATION_COUNT: {scalar(state.paired_observation_count)}",
            f"PEARSON_CORRELATION: {scalar(state.pearson_correlation)}",
            f"CAUSAL_INFERENCE_ALLOWED: {scalar(state.causal_inference_allowed)}",
            f"COVERAGE_THRESHOLD_MET: {scalar(state.coverage_threshold_met)}",
            f"CONFLICTING_EVIDENCE: {scalar(state.conflicting_evidence)}",
            f"EXTERNAL_DOMAIN_KNOWLEDGE_ALLOWED: {scalar(state.external_domain_knowledge_allowed)}",
            "CONFIRMED_RELATIONS: " + json.dumps(state.confirmed_relations, ensure_ascii=False),
            "MISSING_RELATIONS: " + json.dumps(state.missing_relations, ensure_ascii=False),
            "SUPPORTED_CONCLUSIONS: " + json.dumps(state.supported_conclusions, ensure_ascii=False),
            "FORBIDDEN_CONCLUSIONS: " + json.dumps(state.forbidden_conclusions, ensure_ascii=False),
            "ALLOWED_QUERY_SPECIFIC_CONCLUSIONS: " + json.dumps(state.allowed_conclusions, ensure_ascii=False),
        )
    )


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()]


def _negated(sentence: str) -> bool:
    normalized = sentence.casefold()
    markers = (
        "not established", "not confirmed", "no evidence", "cannot be determined",
        "не установ", "не подтверж", "нет доказ", "нельзя определить", "невозможно определить",
        "не выявлен", "не позволяет", "отсутствует подтверждение",
    )
    return any(marker in normalized for marker in markers)


def validate_synthesis_draft(text: str, state: EvidenceContractState) -> list[ClaimViolation]:
    """Reject claims that exceed the structured evidence contract.

    Structured state is the authority; phrase matching only locates incompatible
    assertions in the generated natural-language draft.
    """
    violations: list[ClaimViolation] = []
    sentences = _sentences(text)

    statistical_patterns = (
        r"statistically\s+(?:confirmed|significant|established)",
        r"significant\s+correlation", r"correlation\s+(?:was\s+)?established",
        r"статистическ\w*\s+подтвержд", r"выявлен\w*\s+корреляц",
        r"установлен\w*\s+(?:прямая\s+)?(?:и\s+)?статистическ\w*\s+(?:связ|завис)",
    )
    if not state.statistical_analysis_available:
        for sentence in sentences:
            if not _negated(sentence) and any(re.search(pattern, sentence, re.I) for pattern in statistical_patterns):
                violations.append(ClaimViolation(
                    "STATISTICAL_ASSOCIATION_UNSUPPORTED",
                    "Draft claims statistical confirmation although paired/non-null/coverage evidence is unavailable.",
                ))
                break

    causal_patterns = (
        r"\bcauses?\b", r"\bcaused\b", r"\bleads?\s+to\b", r"\bresults?\s+in\b",
        r"\bcausal\s+(?:effect|impact|relationship)\b",
        r"\bвызыва\w*\b", r"\bпривод\w*\s+к\b", r"\bвлия\w*\s+на\b",
        r"\bобуслов\w*\b", r"\bявля\w*\s+причин\w*\b", r"\bпричинн\w*\s+(?:связ|эффект|влияни)\b",
    )
    if not state.causal_inference_allowed:
        for sentence in sentences:
            if not _negated(sentence) and any(re.search(pattern, sentence, re.I) for pattern in causal_patterns):
                violations.append(ClaimViolation(
                    "CAUSAL_CLAIM_UNSUPPORTED",
                    "Draft uses causal/impact language while the evidence contract forbids causal inference.",
                ))
                break

    confirmed = set(state.confirmed_relation_predicates)
    for predicate, patterns in PROTECTED_RELATIONS.items():
        if predicate in confirmed:
            continue
        for sentence in sentences:
            if not _negated(sentence) and any(re.search(pattern, sentence, re.I) for pattern in patterns):
                violations.append(ClaimViolation(
                    "INSTANTIATED_RELATION_UNSUPPORTED",
                    f"Draft asserts {predicate}, but no instantiated source-backed relation is present.",
                ))
                break

    if state.coverage_threshold_met is False:
        limitation_patterns = (
            r"coverage.{0,40}(?:insufficient|incomplete|not met|failed)",
            r"(?:insufficient|incomplete).{0,40}coverage",
            r"покрыт\w*.{0,40}(?:недостат|неполн|не достиг|не выполн)",
            r"(?:недостат|неполн).{0,40}покрыт",
            r"порог.{0,30}не (?:достиг|выполн|пройден)",
        )
        if not any(re.search(pattern, text, re.I | re.S) for pattern in limitation_patterns):
            violations.append(ClaimViolation(
                "COVERAGE_LIMITATION_OMITTED",
                "Draft does not disclose that the evidence coverage threshold was not met.",
            ))

    if state.conflicting_evidence and not re.search(
        r"\bconflict\w*\b|\bcontradict\w*\b|\bконфликт\w*\b|\bпротивореч\w*\b",
        text,
        re.I,
    ):
        violations.append(ClaimViolation(
            "EVIDENCE_CONFLICT_OMITTED",
            "Draft does not disclose the authoritative evidence conflict.",
        ))

    if state.external_domain_knowledge_allowed:
        platform_heading = re.search(r"PLATFORM EVIDENCE|ДАННЫЕ ПЛАТФОРМЫ|СВИДЕТЕЛЬСТВА ПЛАТФОРМЫ", text, re.I)
        domain_heading = re.search(r"GENERAL DOMAIN CONTEXT|ОБЩИЙ ТЕОРЕТИЧЕСКИЙ КОНТЕКСТ|ОТРАСЛЕВОЙ КОНТЕКСТ", text, re.I)
        if not platform_heading or not domain_heading:
            violations.append(ClaimViolation(
                "DOMAIN_CONTEXT_NOT_SEPARATED",
                "Explicitly requested general context must be separated from platform evidence.",
            ))

    # Stable de-duplication by violation code.
    return list({violation.code: violation for violation in violations}.values())


def build_regeneration_user(original_payload: str, draft: str, violations: list[ClaimViolation]) -> str:
    details = "\n".join(f"- {item.code}: {item.message}" for item in violations)
    return (
        f"{original_payload}\n\n"
        "Your previous draft violated the evidence contract.\n\n"
        f"Violations:\n{details}\n\n"
        "Rewrite the response using only supplied evidence.\n"
        "Do not add new facts.\n"
        "Do not strengthen any conclusion.\n\n"
        f"PREVIOUS DRAFT:\n{draft}"
    )


def safe_evidence_response(state: EvidenceContractState) -> str:
    """Return a deterministic, evidence-bounded response after a failed retry."""
    if state.query_intent in {"DOMAIN_OVERVIEW", "RESOURCE_INVENTORY", "WATER_BALANCE"}:
        balance_limit = (
            "Полный количественный водный баланс по имеющемуся bundle вычислить нельзя: "
            "не представлен полный набор компонентов (осадки, приток, отток, испарение, "
            "водозабор/перебросы и изменение запасов)."
            if state.query_intent == "WATER_BALANCE" and not state.full_water_balance_satisfied
            else "Запрос не требует расчёта полного водного баланса."
        )
        overview = (
            "Доступный evidence позволяет описать представленные водные объекты и "
            "гидрологические наблюдения."
            if state.water_resource_overview_satisfied
            else "Доступного evidence недостаточно даже для подтверждённого обзора водных ресурсов."
        )
        return (
            "# Вывод\n\n" + overview + " " + balance_limit + "\n\n"
            "# Фактические данные\n\n"
            "Следует использовать только перечисленные в evidence bundle реки, озёра, "
            "водохранилища, гидропосты и фактически найденные показатели расхода/уровня.\n\n"
            "# Анализ\n\n"
            "Доступные наблюдения подходят для характеристики ресурсов, покрытия и динамики; "
            "они не заменяют отсутствующие компоненты балансового уравнения.\n\n"
            "# Риски и ограничения\n\n- " + balance_limit + "\n\n"
            "# Рекомендации\n\n"
            "Для полного баланса нужны сопоставимые по периоду и пространственному контуру "
            "все входные, выходные и накопительные компоненты.\n\n"
            "# Источники данных платформы\n\n"
            "Использован только переданный backend evidence bundle.\n\n"
            "```claim_trace_json\n{\"claims\": []}\n```"
        )
    facts: list[str] = []
    if state.confirmed_relations:
        facts.append(
            "В evidence bundle присутствуют instantiated GraphDB triples; они подтверждают "
            "только явно перечисленные топологические/контекстные связи и не доказывают "
            "статистическую или причинную зависимость."
        )
    else:
        facts.append("Подтверждённых entity-level связей, достаточных для требуемого вывода, не найдено.")
    if state.statistical_analysis_available:
        facts.append(
            "Доступен детерминированный статистический результат; его следует трактовать только как ассоциацию."
        )
    else:
        facts.append(
            "Статистическая зависимость не подтверждена; её количественную силу определить нельзя."
        )

    limitations = ["Причинность не установлена."]
    if state.coverage_threshold_met is False:
        limitations.append("Порог покрытия данных не достигнут; покрытие недостаточно для полного вывода.")
    if state.conflicting_evidence:
        limitations.append("Авторитетные свидетельства конфликтуют; конфликт не разрешён.")

    return (
        "# Вывод\n\n"
        "Доступных данных недостаточно для более сильного вывода (INSUFFICIENT/PARTIAL).\n\n"
        "# Фактические данные\n\n- " + "\n- ".join(facts) + "\n\n"
        "# Анализ\n\nДополнительные утверждения не сформированы, поскольку они превышали бы evidence contract.\n\n"
        "# Риски и ограничения\n\n- " + "\n- ".join(limitations) + "\n\n"
        "# Рекомендации\n\nСобрать недостающие сопоставимые наблюдения и повторить детерминированный анализ.\n\n"
        "# Источники данных платформы\n\nИспользован только переданный backend evidence bundle.\n\n"
        "```claim_trace_json\n{\"claims\": []}\n```"
    )
