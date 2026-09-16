"""Bridge adaptive requirements to deterministic EO execution and explicit gaps."""
from __future__ import annotations

import re

from backend.analytics import service as graph_service
from backend.agent_hub.adaptive_evidence import EvidenceType, as_json
from .models import ActionType
from .service import configured_provider, evidence_for_result, execute_water_extent, plan_for_entity


def collect_eo_for_agent(question: str, demand: dict, requirements: list) -> tuple[dict, list, dict[str, str]]:
    eo_requirements = [r for r in requirements if r.type == EvidenceType.EARTH_OBSERVATION]
    if not eo_requirements:
        return {}, [], {}
    missing = {r.id: "EO_NOT_EXECUTED" for r in eo_requirements}
    names = [str(name).strip() for name in demand.get("entities") or [] if str(name).strip()]
    if len(names) != 1:
        return {"state": "PARTIAL", "reason": "CANONICAL_ENTITY_REQUIRED"}, [], missing
    try:
        matches = graph_service.graph_search(names[0], limit=5)["results"]
        reservoirs = [m for m in matches if "reservoir" in m.get("type", "").casefold()]
        candidates = reservoirs or matches
        if len(candidates) != 1:
            return {"state": "PARTIAL", "reason": "ENTITY_AMBIGUOUS_OR_NOT_FOUND",
                    "candidate_count": len(candidates)}, [], missing
        iri = candidates[0]["iri"]
        period = eo_requirements[0].period
        if not period or not period.start:
            return {"state": "PARTIAL", "reason": "PERIOD_REQUIRED", "entity_iri": iri}, [], missing
        compare = any(marker in question.casefold() for marker in ("сравн", "между", "compare"))
        if not compare and period.start.endswith("-01-01") and period.end and period.end.endswith("-12-31") and not (demand.get("time_constraints") or {}).get("start"):
            return {"state": "PARTIAL", "reason": "SPECIFIC_DATE_OR_MONTH_REQUIRED", "entity_iri": iri}, [], {
                r.id: "SPECIFIC_DATE_OR_MONTH_REQUIRED" for r in eo_requirements}
        if compare and period.start.endswith("-01-01") and period.end and period.end.endswith("-12-31") and not (demand.get("time_constraints") or {}).get("start"):
            return {"state": "PARTIAL", "reason": "TWO_PERIODS_REQUIRED", "entity_iri": iri}, [], {
                r.id: "TWO_PERIODS_REQUIRED" for r in eo_requirements}
        if compare and (not period.end or period.end[:7] == period.start[:7]):
            return {"state": "PARTIAL", "reason": "TWO_PERIODS_REQUIRED", "entity_iri": iri}, [], {
                r.id: "TWO_PERIODS_REQUIRED" for r in eo_requirements}
        exact_dates = re.findall(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b", question)
        def representative(value: str) -> str:
            return value[:10] if exact_dates else value[:8] + "15"
        dates = (representative(period.start), representative(period.end)) if compare else (representative(period.start),)
        action = ActionType.COMPARE_WATER_EXTENT if len(dates) == 2 else ActionType.SHOW_WATER_MASK
        provider = configured_provider()
        plan = plan_for_entity(iri, action, dates, provider=provider)
        if plan["state"] != "READY":
            missing = {r.id: plan["reason"] for r in eo_requirements}
            return {"state": "PARTIAL", "reason": plan["reason"], "plan": plan}, [], missing
        execution = execute_water_extent(iri, action, dates, provider=provider)
        item = evidence_for_result(eo_requirements[0].id, execution)
        if item:
            related = [r for r in requirements if r.type in {
                EvidenceType.SPATIAL, EvidenceType.TEMPORAL, EvidenceType.PROVENANCE,
            } or (r.type == EvidenceType.NUMERIC and r.parameter == "surface_water_area")]
            item.requirement_ids = tuple([eo_requirements[0].id] + [r.id for r in related])
            item.supported_evidence_types = tuple([EvidenceType.EARTH_OBSERVATION] + [r.type for r in related])
            return execution, [item], {}
        missing = {r.id: execution.get("reason", "EO_NOT_EXECUTED") for r in eo_requirements}
        return execution, [], missing
    except Exception as exc:
        reason = str(exc)[:180] if isinstance(exc, (ValueError, RuntimeError, OSError)) else "EO_EXECUTION_ERROR"
        return {"state": "PARTIAL", "reason": reason}, [], {r.id: reason for r in eo_requirements}
