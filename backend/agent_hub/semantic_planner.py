"""Provider-independent semantic planner with a bounded local-LLM adapter."""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from typing import Any

import httpx

from .semantic_catalog import (
    CATALOG, CONCEPT_ALIASES, CONCEPT_SEARCH_LABELS, METRIC_ALIASES, METRICS,
    OPERATIONS, OPERATION_SEARCH_LABELS, RELATIONS, public_capabilities,
)
from .semantic_similarity import cosine_rank_labels


PLANNER_CONTRACT_VERSION = "semantic-plan-v1"
ALLOWED_FILTER_FIELDS = frozenset({
    "name", "river", "lake", "reservoir", "region", "entity", "parameter",
    "status", "year", "quarter", "date", "scope", "has_coordinates",
})
ALLOWED_FILTER_OPERATORS = frozenset({"=", "!=", "IN", "BETWEEN", ">", ">=", "<", "<=", "CONTAINS"})


@dataclass(frozen=True)
class EntitySurface:
    surface: str
    type_hint: str | None = None


@dataclass(frozen=True)
class PlanSubtask:
    id: str
    operation: str
    subject: str
    metric: str | None = None
    filters: tuple[dict[str, Any], ...] = ()
    group_by: tuple[str, ...] = ()
    order: str | None = None
    limit: int | None = None
    time_range: dict[str, str] | None = None
    relation: str | None = None


@dataclass(frozen=True)
class SemanticPlan:
    in_domain: bool
    domains: tuple[str, ...]
    entities: tuple[EntitySurface, ...]
    time_range: dict[str, str] | None
    subtasks: tuple[PlanSubtask, ...]
    provider: str
    raw_output: str
    repair_used: bool = False
    validation_errors: tuple[str, ...] = ()

    def public_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value.pop("raw_output", None)
        return value


class PlanValidationError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _endpoint() -> str:
    return os.getenv("AI_SU_LOCAL_URL", "http://127.0.0.1:8010").rstrip("/")


def _extract_json(raw: str) -> dict[str, Any]:
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I)
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        try:
            value, _ = json.JSONDecoder().raw_decode(text[text.find("{"):])
        except (json.JSONDecodeError, ValueError):
            value = None
    if value is None:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("PLAN_JSON_NOT_FOUND")
        value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("PLAN_NOT_OBJECT")
    return value


def _invoke(messages: list[dict[str, str]], *, timeout: float = 180.0,
            adapter_mode: str = "planner", max_new_tokens: int = 384) -> tuple[str, dict[str, Any]]:
    headers = {"Content-Type": "application/json"}
    api_key = os.getenv("AI_SU_LOCAL_API_KEY", "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    # The runtime loads model shards lazily (observed cold load:169s). Health
    # is service liveness, not model readiness. Allow one bounded cold request,
    # without retrying generation that may still be running after a timeout.
    try:
        health = httpx.get(f"{_endpoint()}/health", headers=headers, timeout=2.0)
        if health.status_code == 200 and health.json().get("loaded") is False:
            timeout = max(timeout, 360.0)
    except (httpx.HTTPError, ValueError, AttributeError):
        pass  # Normal generation remains authoritative when health is absent.
    response = httpx.post(
        f"{_endpoint()}/v1/generate",
        headers=headers,
        json={
            "messages": messages,
            "max_new_tokens": max_new_tokens,
            "do_sample": False,
            "enable_thinking": False,
            "contract_version": "v0.3.0",
            "adapter_mode": adapter_mode,
        },
        timeout=timeout,
    )
    response.raise_for_status()
    body = response.json()
    raw = str(body.get("text") or "").strip()
    if not raw:
        raise RuntimeError("PLANNER_EMPTY_OUTPUT")
    return raw, {key: value for key, value in body.items() if key != "text"}


def _valid_iso_date(value: Any) -> bool:
    if value in (None, ""):
        return True
    try:
        date.fromisoformat(str(value))
        return True
    except ValueError:
        return False


def validate_plan(payload: dict[str, Any], *, raw_output: str, provider: str,
                  repair_used: bool = False) -> SemanticPlan:
    errors: list[str] = []
    in_domain = payload.get("in_domain")
    if not isinstance(in_domain, bool):
        errors.append("INVALID_IN_DOMAIN")
        in_domain = False
    raw_domains = payload.get("domain", payload.get("domains", []))
    if isinstance(raw_domains, str):
        raw_domains = [raw_domains]
    domains = tuple(str(item).casefold() for item in (raw_domains or []) if str(item).strip())
    unknown_domains = sorted({item for item in domains if item not in CATALOG})
    if unknown_domains:
        errors.append("INVALID_DOMAIN:" + ",".join(unknown_domains))

    entities: list[EntitySurface] = []
    for item in payload.get("entities") or []:
        if not isinstance(item, dict) or not str(item.get("surface") or "").strip():
            errors.append("INVALID_ENTITY_SURFACE")
            continue
        hint = str(item.get("type_hint") or "").casefold() or None
        if hint and hint not in CATALOG:
            errors.append(f"INVALID_ENTITY_TYPE:{hint}")
        entities.append(EntitySurface(str(item["surface"]).strip(), hint))

    raw_common_time = payload.get("time_range")
    common_time = raw_common_time if isinstance(raw_common_time, dict) else None
    if raw_common_time not in (None, {}) and common_time is None:
        errors.append("INVALID_TIME_RANGE_TYPE")
    if common_time and (not _valid_iso_date(common_time.get("start")) or not _valid_iso_date(common_time.get("end"))):
        errors.append("INVALID_TIME_RANGE")

    subtasks: list[PlanSubtask] = []
    raw_subtasks = payload.get("subtasks")
    if in_domain and not isinstance(raw_subtasks, list):
        errors.append("SUBTASKS_REQUIRED")
        raw_subtasks = []
    for index, item in enumerate(raw_subtasks or [], 1):
        if not isinstance(item, dict):
            errors.append(f"INVALID_SUBTASK:{index}")
            continue
        operation = str(item.get("operation") or "").upper()
        subject = str(item.get("subject") or "").casefold()
        metric = str(item.get("metric") or "").casefold() or None
        if operation not in OPERATIONS:
            errors.append(f"INVALID_OPERATION:{operation or '<empty>'}")
        if subject not in CATALOG:
            errors.append(f"INVALID_SUBJECT:{subject or '<empty>'}")
        elif operation in OPERATIONS and operation not in CATALOG[subject].operations:
            errors.append(f"UNSUPPORTED_CAPABILITY:{subject}:{operation}")
        if metric and metric not in METRICS:
            errors.append(f"INVALID_METRIC:{metric}")
        elif metric and subject in CATALOG and subject not in METRICS[metric].subjects:
            errors.append(f"METRIC_SUBJECT_MISMATCH:{metric}:{subject}")
        filters: list[dict[str, Any]] = []
        raw_filters = item.get("filters") or []
        if not isinstance(raw_filters, list):
            errors.append(f"INVALID_FILTERS_TYPE:{index}")
            raw_filters = []
        for filter_item in raw_filters:
            if not isinstance(filter_item, dict):
                errors.append(f"INVALID_FILTER:{index}")
                continue
            field_name = str(filter_item.get("field") or "").casefold()
            operator = str(filter_item.get("operator") or "=").upper()
            operator = {"EQUALS": "=", "EQ": "=", "NOT_EQUALS": "!=", "NE": "!="}.get(operator, operator)
            if field_name not in ALLOWED_FILTER_FIELDS or operator not in ALLOWED_FILTER_OPERATORS:
                errors.append(f"INVALID_FILTER:{field_name}:{operator}")
                continue
            filters.append({"field": field_name, "operator": operator, "value": filter_item.get("value")})
        task_time = item.get("time_range") if isinstance(item.get("time_range"), dict) else common_time
        if task_time and (not _valid_iso_date(task_time.get("start")) or not _valid_iso_date(task_time.get("end"))):
            errors.append(f"INVALID_TASK_TIME_RANGE:{index}")
        order = str(item.get("order") or "").upper() or None
        if order not in {None, "ASC", "DESC"}:
            errors.append(f"INVALID_ORDER:{order}")
        limit = item.get("limit")
        if limit is not None:
            try:
                limit = int(limit)
            except (TypeError, ValueError):
                errors.append("INVALID_LIMIT")
                limit = None
            if limit is not None and not 1 <= limit <= 250:
                errors.append("INVALID_LIMIT")
        relation_value = item.get("relation")
        if relation_value is not None and not isinstance(relation_value, str):
            errors.append(f"INVALID_RELATION_TYPE:{index}")
            relation_value = None
        relation = str(relation_value or "").upper() or None
        relation = {"RIVER": "LOCATED_ON", "RESERVOIR": "USES_RESERVOIR"}.get(relation or "", relation)
        if relation and relation not in RELATIONS:
            errors.append(f"INVALID_RELATION:{relation}")
        subtasks.append(PlanSubtask(
            id=str(item.get("id") or f"S{index}"), operation=operation, subject=subject,
            metric=metric, filters=tuple(filters),
            group_by=tuple(str(value).casefold() for value in (item.get("group_by") or [])),
            order=order, limit=limit, time_range=task_time,
            relation=relation,
        ))
    if in_domain and not subtasks:
        errors.append("EMPTY_IN_DOMAIN_PLAN")
    if len(subtasks) > 12:
        errors.append("TOO_MANY_SUBTASKS")
    if errors:
        raise PlanValidationError(errors)
    return SemanticPlan(
        in_domain=bool(in_domain), domains=domains, entities=tuple(entities),
        time_range=common_time, subtasks=tuple(subtasks), provider=provider,
        raw_output=raw_output, repair_used=repair_used,
    )


def _semantic_sketch(question: str) -> tuple[dict[str, list[str]], dict[str, Any]]:
    caps = public_capabilities()
    messages = [
        {"role": "system", "content": "Classify the analytical request compositionally. JSON only. Never answer."},
        {"role": "user", "content": (
            f"Question={question}\nAllowed operations={','.join(caps['operations'])}\n"
            f"Allowed subjects={','.join(caps['subjects'])}\nAllowed metrics={','.join(caps['metrics'])}\n"
            "Concept lexicon=" + json.dumps(CONCEPT_ALIASES, ensure_ascii=False, separators=(",", ":")) + "\n"
            "Return one compact JSON object {operations:[],subjects:[],metrics:[]}. Select ONLY explicitly requested items (typically 1-3, at most 6); never pad or copy the catalog. "
            "Charts and tables are presentation formats, not database inventories. "
            "DATASET_PROFILE/dataset only for database/dataset profiling; GROUP_BY only for hydrology_observation/generation; "
            "spatial_coverage/gis/eo/water_quality/STATISTICAL_ASSOCIATION/pearson_correlation only when explicitly requested. "
            "Units => UNIT; correlation/association => STATISTICAL_ASSOCIATION; impact/effect => IMPACT_ANALYSIS. "
            "A basin scope alone is not a spatial request; use SPATIAL_LOOKUP only for map/coordinates/geometry/location. "
            "A plain inventory is LIST, without GROUP_BY."
        )},
    ]
    raw, service = _invoke(messages, max_new_tokens=256)
    try:
        payload = _extract_json(raw)
    except (ValueError, json.JSONDecodeError):
        payload = {}
    normalized_question = " ".join(question.casefold().replace("ё", "е").split())
    grounded_subjects = []
    for subject, aliases in CONCEPT_SEARCH_LABELS.items():
        if any(str(alias).casefold().replace("ё", "е") in normalized_question for alias in aliases):
            grounded_subjects.append(subject)
    grounded_metrics = []
    for metric, aliases in METRIC_ALIASES.items():
        if any(str(alias).casefold().replace("ё", "е") in normalized_question for alias in aliases):
            grounded_metrics.append(metric)
    model_operations = [str(item).upper() for item in payload.get("operations") or [] if str(item).upper() in OPERATIONS]
    for operation, labels in OPERATION_SEARCH_LABELS.items():
        if any(str(label).casefold().replace("ё", "е") in normalized_question for label in labels):
            model_operations.append(operation)
    vector_subjects = cosine_rank_labels(
        question, CONCEPT_SEARCH_LABELS, top_k=4, threshold=0.12,
    )
    if vector_subjects and vector_subjects[0].cosine_score >= 0.15:
        grounded_subjects.append(vector_subjects[0].value)
    vector_operations = cosine_rank_labels(
        question, OPERATION_SEARCH_LABELS, top_k=3, threshold=0.14,
    )
    if vector_operations:
        best_operation = vector_operations[0]
        if not model_operations or best_operation.cosine_score >= 0.15:
            model_operations.append(best_operation.value)
    if "gis" not in grounded_subjects:
        model_operations = [item for item in model_operations if item not in {"SPATIAL_LOOKUP", "SPATIAL_RELATION"}]
    if "dataset" not in grounded_subjects and "platform" not in grounded_subjects:
        model_operations = [item for item in model_operations if item not in {"DATASET_PROFILE", "GAP_ANALYSIS"}]
    raw_metrics = [str(item).casefold() for item in payload.get("metrics") or [] if str(item).casefold() in METRICS]
    if "gis" not in grounded_subjects and "platform" not in grounded_subjects and "spatial_coverage" not in grounded_metrics:
        raw_metrics = [item for item in raw_metrics if item != "spatial_coverage"]
    if "hpp_hydrology" not in grounded_subjects and "pearson_correlation" not in grounded_metrics:
        raw_metrics = [item for item in raw_metrics if item != "pearson_correlation"]
        model_operations = [item for item in model_operations if item != "STATISTICAL_ASSOCIATION"]
    if "water_quality" not in grounded_subjects and "water_quality" not in grounded_metrics:
        raw_metrics = [item for item in raw_metrics if item != "water_quality"]
    raw_subjects = [str(item).casefold() for item in payload.get("subjects") or [] if str(item).casefold() in CATALOG]
    if "water_quality" not in grounded_subjects and "water_quality" not in grounded_metrics:
        raw_subjects = [item for item in raw_subjects if item != "water_quality"]
    sketch = {
        "operations": list(dict.fromkeys(model_operations)),
        "subjects": list(dict.fromkeys([
            *grounded_subjects,
            *raw_subjects,
        ])),
        "metrics": list(dict.fromkeys([
            *grounded_metrics,
            *raw_metrics,
        ])),
    }
    return sketch, {
        "raw_output": raw, "service": service,
        "vector_candidates": {
            "subjects": [asdict(item) for item in vector_subjects],
            "operations": [asdict(item) for item in vector_operations],
        },
    }


def _prompt(question: str, sketch: dict[str, list[str]] | None = None) -> list[dict[str, str]]:
    caps = public_capabilities()
    compact = {
        "ops": caps["operations"], "subjects": caps["subjects"], "metrics": caps["metrics"],
        "relations": caps["relations"],
        "subject_ops": caps["subject_operations"],
        "metric_subjects": caps["metric_subjects"],
    }
    return [
        {
            "role": "system",
            "content": (
                "You are AI-Su semantic research planner. Never answer the user. Return JSON only. "
                "Decompose every independent request. Use only catalog values. Do not write SQL, SPARQL, IDs or tool names. "
                "hpp means hydroelectric plant; generation means generation records; hydrological_station means hydropost. "
                "The subject is the thing being listed/ranked, not the storage layer."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Catalog={json.dumps(compact, ensure_ascii=False, separators=(',', ':'))}\n"
                f"Question={question}\n"
                f"SemanticSketch={json.dumps(sketch or {}, ensure_ascii=False, separators=(',', ':'))}\n"
                "Cover requested sketch operations and metrics where supported by Catalog.subject_ops and Catalog.metric_subjects; "
                "omit or correct unsupported/unrequested sketch items. "
                "Every task must satisfy operation in Catalog.subject_ops[subject] and (when metric is set) subject in Catalog.metric_subjects[metric]; "
                "DATASET_PROFILE, GAP_ANALYSIS, PROVENANCE, EO_LOOKUP, FORECAST take no metric; GROUP_BY applies only to hydrology_observation or generation. "
                "Return {in_domain,domain,entities,time_range,subtasks}. Entity={surface,type_hint}. "
                "Task={id,operation,subject,metric,filters,group_by,order,limit,time_range,relation}. "
                "filters MUST be an array of {field,operator,value}; time_range MUST be {start,end} ISO dates. "
                "Omit null optional keys. Use compact JSON without indentation, at most six tasks. "
                "Retain every named object in entities and applicable filters. Charts/tables are presentation, not separate inventories. "
                "Never invent dates when the user gives no period. "
                "Example: list plants, find largest, compare quarterly output => "
                "{\"in_domain\":true,\"domain\":[\"hpp\",\"generation\"],\"entities\":[],"
                "\"subtasks\":[{\"id\":\"S1\",\"operation\":\"LIST\",\"subject\":\"hpp\"},"
                "{\"id\":\"S2\",\"operation\":\"MAX\",\"subject\":\"hpp\",\"metric\":\"capacity\"},"
                "{\"id\":\"S3\",\"operation\":\"COMPARE\",\"subject\":\"generation\",\"metric\":\"generation\","
                "\"group_by\":[\"quarter\"]}]}. "
                "Patterns: measurement units => UNIT on each measured subject/metric. "
                "Entity relationship => RELATION with subject and relation, no metric. "
                "Generation/discharge association => STATISTICAL_ASSOCIATION on hpp_hydrology. "
                "Hydropower impact => IMPACT_ANALYSIS on hpp_hydrology. "
                "Weather / temperature / precipitation / hazard forecast (ML ensemble AI-SU Fusion v4.0 + IFS/GFS/ICON) => "
                "FORECAST on forecast (in_domain=true, no metric). "
                "Hydropower potential / LCOE / optimization / 24-72h HPP generation => DESCRIBE on hydropower_potential."
            ),
        },
    ]


def _canonical_subject_for_operation(operation: str, subject: str) -> str:
    return {
        ("DATASET_PROFILE", "platform"): "dataset",
        ("PROVENANCE", "document"): "source",
        ("PROVENANCE", "dataset"): "source",
        ("GAP_ANALYSIS", "dataset"): "platform",
        ("GAP_ANALYSIS", "hpp"): "platform",
        ("GAP_ANALYSIS", "hydrological_station"): "platform",
        ("UNIT", "hpp"): "generation",
        ("UNIT", "hydrological_station"): "hydrology_observation",
        ("SPATIAL_RELATION", "hydrological_station"): "gis",
        ("SPATIAL_RELATION", "river"): "gis",
        ("SPATIAL_RELATION", "lake"): "gis",
        ("SPATIAL_RELATION", "reservoir"): "gis",
        ("SPATIAL_RELATION", "hpp"): "gis",
    }.get((operation, subject), subject)


def _normalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Canonicalize planner semantics using the registry, never user phrases."""
    value = json.loads(json.dumps(payload, ensure_ascii=False, default=str))
    raw_entities = value.get("entities")
    if isinstance(raw_entities, list):
        normalized_entities = []
        for item in raw_entities:
            if isinstance(item, dict) and "surface" not in item:
                inner = item.get("Entity") or item.get("entity")
                if isinstance(inner, dict):
                    item = inner
            normalized_entities.append(item)
        value["entities"] = normalized_entities
    raw_subtasks = value.get("subtasks")
    if isinstance(raw_subtasks, list):
        normalized_subtasks = []
        for item in raw_subtasks:
            if isinstance(item, dict) and "operation" not in item:
                inner = item.get("Task") or item.get("task") or item.get("Subtask") or item.get("subtask")
                if isinstance(inner, dict):
                    item = inner
            normalized_subtasks.append(item)
        value["subtasks"] = normalized_subtasks
    metric_optional = {
        "LIST", "COUNT", "SEARCH", "FILTER", "DESCRIBE", "RELATION", "TOPOLOGY",
        "SPATIAL_LOOKUP", "SPATIAL_RELATION", "OVERVIEW", "DATASET_PROFILE",
        "GAP_ANALYSIS", "PROVENANCE", "EO_LOOKUP", "FORECAST", "COVERAGE",
    }
    for task in value.get("subtasks") or []:
        if not isinstance(task, dict):
            continue
        operation = str(task.get("operation") or "").upper()
        subject = str(task.get("subject") or "").casefold()
        metric = str(task.get("metric") or "").casefold() or None
        subject = _canonical_subject_for_operation(operation, subject)
        task["subject"] = subject
        if operation in {"RELATION", "TOPOLOGY"} and subject == "hydrological_station":
            operation = "LIST"
            task["operation"] = operation
            task.pop("relation", None)
        if operation == "GROUP_BY" and subject in {"hydrological_station", "river", "lake", "reservoir"}:
            if metric in {None, "spatial_coverage", "observation_count"}:
                operation = "COVERAGE"
                task["operation"] = operation
                if metric == "spatial_coverage":
                    metric = None
                    task.pop("metric", None)
        if operation in {"RANK", "MAX", "MIN", "COVERAGE"} and subject == "hydrological_station" and not metric:
            metric = "observation_count"
            task["metric"] = metric
        if operation in {"RANK", "MAX", "MIN"} and subject == "hpp" and not metric:
            metric = "capacity"
            task["metric"] = metric
        if operation in {"STATISTICAL_ASSOCIATION", "IMPACT_ANALYSIS"}:
            task["subject"] = "hpp_hydrology"
            subject = "hpp_hydrology"
            if not isinstance(task.get("relation"), str):
                task.pop("relation", None)
        if metric in METRICS and subject not in METRICS[metric].subjects:
            compatible = [candidate for candidate in METRICS[metric].subjects
                          if candidate in CATALOG and operation in CATALOG[candidate].operations]
            if compatible:
                task["subject"] = compatible[0]
                subject = compatible[0]
        if metric and (metric not in METRICS or subject not in METRICS[metric].subjects) and operation in metric_optional:
            task.pop("metric", None)
        relation = task.get("relation")
        if isinstance(relation, str):
            mapped = {"river": "LOCATED_ON", "reservoir": "USES_RESERVOIR"}.get(relation.casefold())
            if mapped:
                task["relation"] = mapped
                relation = mapped
            if operation in {"RELATION", "TOPOLOGY"} and subject == "river" and str(relation).upper() == "LOCATED_ON":
                subject = "hpp"
                task["subject"] = subject
        raw_filters = task.get("filters")
        if isinstance(raw_filters, list):
            normalized_filters = []
            for item in raw_filters:
                if not isinstance(item, dict):
                    normalized_filters.append(item)
                    continue
                field_name = str(item.get("field") or "").casefold()
                operator = str(item.get("operator") or "=").upper()
                operator = {
                    "EQUALS": "=", "EQ": "=", "NOT_EQUALS": "!=", "NE": "!=",
                    "LIKE": "CONTAINS", "ILIKE": "CONTAINS", "GT": ">", "GTE": ">=",
                    "LT": "<", "LTE": "<=",
                }.get(operator, operator)
                normalized_filters.append({"field": field_name, "operator": operator, "value": item.get("value")})
            task["filters"] = normalized_filters
        # Unknown filters must reach validation. Dropping them could silently
        # expand a named-object request to the whole database.
    return value


def _ground_user_constraints(question: str, plan: SemanticPlan) -> SemanticPlan:
    """Remove planner-created filters that are not grounded in the raw query."""
    years = sorted({int(value) for value in re.findall(r"\b(?:19|20)\d{2}\b", question)})
    explicit_dates = sorted(re.findall(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b",question))
    grounded_range = None
    if years:
        grounded_range = {
            "start": f"{min(years)}-01-01",
            "end": f"{max(years)}-12-31",
        }
    if explicit_dates:
        grounded_range = {'start':date.fromisoformat(explicit_dates[0]).isoformat(),
                          'end':date.fromisoformat(explicit_dates[-1]).isoformat()}
    generic_surfaces = set(CATALOG) | {"river", "station", "generation", "hydrological_station"}
    entities = list(entity for entity in plan.entities if entity.surface.casefold() not in generic_surfaces)
    # A filter may carry the requested name even when the model leaves the
    # entities array empty. Carry that exact surface across executor tasks;
    # otherwise a following aggregation could lose the river restriction.
    for task in plan.subtasks:
        for item in task.filters:
            if item.get('field') not in {'name','river','lake','reservoir','entity'}:
                continue
            values=item.get('value') if isinstance(item.get('value'),list) else [item.get('value')]
            for value in values:
                if isinstance(value,str) and value.strip() and value.casefold() in question.casefold() and not any(e.surface.casefold()==value.casefold() for e in entities):
                    hint=item['field'] if item['field'] in {'river','lake','reservoir'} else task.subject if task.subject in CATALOG else None
                    entities.append(EntitySurface(value,hint))
    tasks = tuple(replace(task, time_range=grounded_range if years else None) for task in plan.subtasks)
    return replace(plan, entities=tuple(entities), time_range=grounded_range, subtasks=tasks)


def _plan_from_validated_sketch(sketch: dict[str, list[str]], *, raw_output: str,
                                errors: list[str]) -> SemanticPlan:
    """Safe degraded planner: compose only registry-valid sketch dimensions."""
    subjects = list(sketch.get("subjects") or [])
    metrics = list(sketch.get("metrics") or [])
    tasks: list[PlanSubtask] = []
    for operation in sketch.get("operations") or []:
        if operation in {"STATISTICAL_ASSOCIATION", "IMPACT_ANALYSIS"}:
            subject = "hpp_hydrology"
        elif operation == "GAP_ANALYSIS":
            subject = "platform"
        elif operation == "DATASET_PROFILE":
            subject = "dataset"
        elif operation == "PROVENANCE":
            subject = "source"
        else:
            compatible_subjects = [subject for subject in subjects if operation in CATALOG[subject].operations]
            if not compatible_subjects:
                compatible_subjects = [
                    subject for metric in metrics for subject in METRICS[metric].subjects
                    if subject in CATALOG and operation in CATALOG[subject].operations
                ]
            if not compatible_subjects:
                continue
            subject = compatible_subjects[0]
        subject = _canonical_subject_for_operation(operation, subject)
        compatible_metrics = [metric for metric in metrics if subject in METRICS[metric].subjects]
        metric = compatible_metrics[0] if compatible_metrics else None
        if operation in {"RANK", "MAX", "MIN", "COVERAGE"} and subject == "hydrological_station" and not metric:
            metric = "observation_count"
        if operation in {"RANK", "MAX", "MIN"} and subject == "hpp" and not metric:
            metric = "capacity"
        relation = None
        if operation in {"RELATION", "TOPOLOGY"}:
            if subject == "hpp" and "river" in subjects:
                relation = "LOCATED_ON"
            elif subject == "hpp" and "reservoir" in subjects:
                relation = "USES_RESERVOIR"
        tasks.append(PlanSubtask(
            id=f"S{len(tasks) + 1}", operation=operation, subject=subject,
            metric=metric, relation=relation,
        ))
    if not tasks:
        raise PlanValidationError(errors + ["SKETCH_FALLBACK_EMPTY"])
    return SemanticPlan(
        in_domain=True, domains=tuple(subjects), entities=(), time_range=None,
        subtasks=tuple(tasks), provider="ai_su_local+validated_sketch_fallback",
        raw_output=raw_output, repair_used=True, validation_errors=tuple(errors),
    )


def _enforce_sketch_coverage(plan: SemanticPlan, sketch: dict[str, list[str]]) -> SemanticPlan:
    """Ensure the detailed plan did not drop dimensions from the LLM sketch."""
    subjects = (
        set(sketch.get("subjects") or []) | set(plan.domains) |
        {task.subject for task in plan.subtasks}
    )
    tasks = []
    for task in plan.subtasks:
        if task.operation in {"RELATION", "TOPOLOGY"} and {"hpp", "river"} <= subjects:
            if task.subject in {"hpp", "river"}:
                task = replace(task, subject="hpp", relation="LOCATED_ON")
        elif task.operation in {"RELATION", "TOPOLOGY"} and {"hpp", "reservoir"} <= subjects:
            if task.subject in {"hpp", "reservoir"}:
                task = replace(task, subject="hpp", relation="USES_RESERVOIR")
        tasks.append(task)
    for operation in sketch.get("operations") or []:
        if operation == "UNIT" and not sketch.get("metrics"):
            unit_subjects = list(dict.fromkeys(
                _canonical_subject_for_operation("UNIT", subject)
                for subject in sketch.get("subjects") or []
            ))
            for subject in unit_subjects:
                if subject not in CATALOG or "UNIT" not in CATALOG[subject].operations:
                    continue
                if any(task.operation == "UNIT" and task.subject == subject for task in tasks):
                    continue
                tasks.append(PlanSubtask(
                    id=f"S{len(tasks) + 1}", operation="UNIT", subject=subject,
                ))
            continue
        required_metrics = sketch.get("metrics") or [] if operation == "UNIT" else [None]
        if operation == "UNIT" and not required_metrics:
            required_metrics = [None]
        if operation == "GROUP_BY" and any(
            task.operation in {"GROUP_BY", "TIME_SERIES", "COMPARE", "TREND", "AGGREGATE", "COVERAGE"}
            for task in tasks
        ):
            continue
        if operation == "OVERVIEW" and tasks:
            continue
        common_filters: tuple[dict[str, Any], ...] = ()
        if tasks and all(task.filters for task in tasks):
            first_filters = tasks[0].filters
            if all(task.filters == first_filters for task in tasks[1:]):
                common_filters = first_filters
        for metric in required_metrics:
            if any(task.operation == operation and (metric is None or task.metric == metric) for task in tasks):
                continue
            if operation in {"STATISTICAL_ASSOCIATION", "IMPACT_ANALYSIS"}:
                subject = "hpp_hydrology"
            elif operation in {"RELATION", "TOPOLOGY"} and {"hpp", "river"} <= subjects:
                subject = "hpp"
            elif operation in {"RELATION", "TOPOLOGY"} and {"hpp", "reservoir"} <= subjects:
                subject = "hpp"
            else:
                compatible = [subject for subject in sketch.get("subjects") or []
                              if subject in CATALOG and operation in CATALOG[subject].operations
                              and (metric is None or subject in METRICS[metric].subjects)]
                if not compatible and metric:
                    compatible = [subject for subject in METRICS[metric].subjects
                                  if subject in CATALOG and operation in CATALOG[subject].operations]
                if not compatible:
                    continue
                subject = compatible[0]
            subject = _canonical_subject_for_operation(operation, subject)
            if operation in {"RANK", "MAX", "MIN"} and subject == "hpp" and metric is None:
                metric = "capacity"
            if operation in {"RANK", "MAX", "MIN", "COVERAGE"} and subject == "hydrological_station" and metric is None:
                metric = "observation_count"
            tasks.append(PlanSubtask(
                id=f"S{len(tasks) + 1}", operation=operation, subject=subject, metric=metric,
                filters=common_filters,
                relation=("LOCATED_ON" if operation in {"RELATION", "TOPOLOGY"}
                          and subject == "hpp" and "river" in sketch.get("subjects", []) else None),
            ))
    if any(task.operation == "GAP_ANALYSIS" for task in tasks):
        tasks = [
            task for task in tasks
            if task.operation != "COVERAGE" or task.subject in {"dataset", "platform"}
        ]
    return replace(plan, subtasks=tuple(tasks))


def _has_object_constraints(payload: dict[str, Any]) -> bool:
    tasks=payload.get('subtasks')
    return bool(payload.get('entities') or (isinstance(tasks,list) and any(isinstance(t,dict) and t.get('filters') for t in tasks)))


def plan_with_local_llm(question: str) -> tuple[SemanticPlan, dict[str, Any]]:
    sketch, sketch_meta = _semantic_sketch(question)
    messages = _prompt(question, sketch)
    raw, service = _invoke(messages, max_new_tokens=1024)
    repair_used = False
    constrained_payload = False
    try:
        payload = _normalize_payload(_extract_json(raw))
        constrained_payload = _has_object_constraints(payload)
        plan = validate_plan(payload, raw_output=raw, provider="ai_su_local")
    except (ValueError, json.JSONDecodeError, PlanValidationError) as exc:
        repair_used = True
        errors = exc.errors if isinstance(exc, PlanValidationError) else [type(exc).__name__]
        messages.append({"role": "assistant", "content": raw})
        messages.append({
            "role": "user",
            "content": (
                "Return the complete corrected compact JSON object, no indentation or explanation. Errors=" + json.dumps(errors, ensure_ascii=False) +
                ". The earlier output may have been truncated; finish every array/object. At most six tasks. "
                "Preserve named objects and requested dates. Valid operations/subjects/metrics are exactly those in Catalog."
            ),
        })
        try:
            raw, service = _invoke(messages, max_new_tokens=2048)
            payload = _normalize_payload(_extract_json(raw))
            plan = validate_plan(payload, raw_output=raw, provider="ai_su_local", repair_used=True)
        except Exception as repair_exc:
            repair_errors = repair_exc.errors if isinstance(repair_exc, PlanValidationError) else [type(repair_exc).__name__]
            if 'payload' in locals():
                constrained_payload = constrained_payload or _has_object_constraints(payload)
            named_object = bool(re.search(r'(?i:рек[аеиу]|озер[аоуе]|водохранилищ[аеу]|гэс|river|lake|reservoir)\s+[А-ЯA-ZІҚ][\w-]+',question))
            if constrained_payload or named_object:
                raise PlanValidationError([*errors,*repair_errors,'CANNOT_RECOVER_WITHOUT_DROPPING_OBJECT_CONSTRAINTS']) from repair_exc
            plan = _plan_from_validated_sketch(
                sketch, raw_output=locals().get("raw", ""), errors=[*errors, *repair_errors],
            )
    plan = _ground_user_constraints(question, _enforce_sketch_coverage(plan, sketch))
    return plan, {"service": service, "sketch": sketch_meta, "repair_used": repair_used,
                  "contract": PLANNER_CONTRACT_VERSION}


def validate_followup(payload: dict[str, Any], *, prior_task_ids: set[str], round_number: int,
                      raw_output: str) -> tuple[bool, tuple[PlanSubtask, ...]]:
    done = bool(payload.get("done"))
    if done:
        return True, ()
    wrapper = {"in_domain": True, "domain": [], "entities": [], "subtasks": payload.get("subtasks") or []}
    plan = validate_plan(wrapper, raw_output=raw_output, provider="ai_su_local")
    tasks = []
    for index, task in enumerate(plan.subtasks, 1):
        task_id = task.id if task.id not in prior_task_ids else f"R{round_number}S{index}"
        tasks.append(PlanSubtask(**{**asdict(task), "id": task_id}))
    return False, tuple(tasks)


def request_followup(question: str, plan: SemanticPlan, observations: list[dict[str, Any]],
                     *, round_number: int) -> tuple[bool, tuple[PlanSubtask, ...], dict[str, Any]]:
    compact_observations = [
        {
            "task_id": item.get("task_id"), "status": item.get("status"),
            "semantic_type": item.get("semantic_type"), "row_count": item.get("row_count"),
            "coverage": item.get("coverage"), "limitations": item.get("limitations"),
        }
        for item in observations[-12:]
    ]
    messages = [
        {"role": "system", "content": "You are AI-Su research planner. Return JSON only. Request only useful missing retrieval; no SQL/SPARQL/IDs."},
        {"role": "user", "content": (
            f"Question={question}\nPlan={json.dumps(plan.public_dict(), ensure_ascii=False, default=str)}\n"
            f"Observations={json.dumps(compact_observations, ensure_ascii=False, default=str)}\n"
            "If enough useful facts were retrieved return {\"done\":true}. Otherwise return "
            "{\"done\":false,\"subtasks\":[...]}; tasks follow the same plan schema and catalog."
        )},
    ]
    raw, service = _invoke(messages)
    payload = _extract_json(raw)
    done, tasks = validate_followup(
        payload, prior_task_ids={str(item.get("task_id")) for item in observations},
        round_number=round_number, raw_output=raw,
    )
    return done, tasks, {"raw_output": raw, "service": service}


def select_river_findings(question: str, findings: list[dict[str, Any]]) -> tuple[str | None, dict[str, Any]]:
    """Local model chooses relevance/order; only exact proven statements render."""
    by_id = {item["id"]: item for item in findings}
    if len(by_id) != len(findings):
        raise ValueError("Duplicate canonical finding IDs")
    meta = {"synthesis_mode": "validated_finding_selection", "validated": False}
    messages = [
        {"role": "system", "content": "You are AI-Su analyst. Select and order the most relevant supplied findings for the question. Return JSON only with decision,answer,evidence_refs,unsupported_claims. evidence_refs must be 1 to 5 unique exact finding IDs. Include a comparison and a quality limitation when relevant. Do not rewrite facts; answer must be an empty string."},
        {"role": "user", "content": json.dumps({"question": question, "findings": findings}, ensure_ascii=False, separators=(",", ":"))},
    ]
    try:
        raw, service = _invoke(messages, adapter_mode="synthesis", max_new_tokens=192)
        payload = _extract_json(raw)
        refs = payload.get("evidence_refs")
        valid = (isinstance(refs, list) and 1 <= len(refs) <= 5
                 and all(isinstance(item, str) and item in by_id for item in refs)
                 and len(set(refs)) == len(refs))
        meta.update(raw_output=raw, service=service, validated=valid,
                    validated_refs=refs if valid else [], selected_findings=[by_id[item] for item in refs] if valid else [])
        return ("\n".join("- " + by_id[item]["statement"] for item in refs) if valid else None), meta
    except Exception as exc:
        meta["error"] = type(exc).__name__
        return None, meta


def synthesize_from_facts(question: str, task_results: list[dict[str, Any]],
                          decision: str) -> tuple[str | None, dict[str, Any]]:
    """Ask AI-Su for a concise answer lead; deterministic facts remain canonical.

    The adapter's trained four-key envelope is retained.  A bounded validator
    rejects alias violations, generic no-evidence text in the presence of
    facts, and numerical claims not present in the normalized bundle.
    """
    aliases: dict[str, dict[str, Any]] = {}
    for index, result in enumerate(task_results[:8], 1):
        aliases[f"E{index}"] = {
            "semantic_type": result.get("semantic_type"),
            "row_count": result.get("row_count"),
            "coverage": result.get("coverage"),
            "units": result.get("units"),
            "facts": list(result.get("facts") or [])[:5],
            "limitations": result.get("limitations"),
        }
    prompt = {
        "question": question,
        "authoritative_status": decision,
        "facts": aliases,
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You are AI-Su analyst. Answer the user's question naturally from supplied facts only. "
                "Return one JSON object with keys decision, answer, evidence_refs, unsupported_claims. "
                "Do not mention backend, evidence pipeline, requirement states, SQL, IDs or tools. "
                "Never infer complete coverage from service status. Preserve the exact meaning of field labels."
            ),
        },
        {
            "role": "user",
            "content": (
                json.dumps(prompt, ensure_ascii=False, default=str, separators=(",", ":")) +
                "\nUse relevant E aliases. Put unavailable conclusions in unsupported_claims, but answer all supported parts first."
            ),
        },
    ]
    river_statistics = any(item.get("semantic_type") == "RIVER_WATER_STATISTICS" for item in task_results)
    if river_statistics:
        messages[0]["content"] += (
            " Write at most three concise sentences in Russian, then close the JSON object. "
            "Do not enumerate every station. Discuss only supplied observations and complete-year comparisons. "
            "The average_value is a mean of available daily observations, not a full-year mean when calendar_coverage_fraction<1. "
            "State partial periods explicitly; never extrapolate an annual mean or volume. "
            "Do not infer trends from different stations or incomplete years. Include evidence_refs."
        )
    try:
        raw, service = _invoke(messages, adapter_mode="synthesis", max_new_tokens=512 if river_statistics else 192)
        payload = _extract_json(raw)
        answer = str(payload.get("answer") or "").strip()
        refs = [str(item) for item in (payload.get("evidence_refs") or [])]
        invalid_refs = [item for item in refs if item not in aliases]
        fact_count = sum(int(item.get("row_count") or 0) for item in task_results)
        forbidden_empty = bool(re.search(r"no (?:source-backed )?evidence|данн\w* недостаточно|нет данных", answer, re.I))
        unsupported_completeness = bool(re.search(r"полн\w* покрыт|complete coverage|все данные (?:есть|доступны)", answer, re.I))
        known_numbers = set(re.findall(r"(?<!\w)-?\d+(?:[.,]\d+)?", json.dumps(prompt, ensure_ascii=False, default=str)))
        answer_numbers = set(re.findall(r"(?<!\w)-?\d+(?:[.,]\d+)?", answer))
        unknown_numbers = sorted(answer_numbers - known_numbers)
        semantic_types = {str(item.get("semantic_type") or "") for item in task_results}
        asks_impact = bool(re.search(r"влиян|импакт|воздейств|caus|impact|effect", question, re.I))
        analytical_alignment = True
        if river_statistics:
            incomplete = any(float(f.get("calendar_coverage_fraction", 1) or 0) < 1
                             for task in task_results for f in task.get("facts", []))
            if incomplete and re.search(r"среднегод|annual average|annual mean", answer, re.I):
                analytical_alignment = False
        if "HPP_HYDROLOGY_ANALYTICS" in semantic_types and not asks_impact:
            analytical_alignment = bool(re.search(r"корреляц|pearson|сопостав|association", answer, re.I))
        if "UNIT_SUMMARY" in semantic_types:
            analytical_alignment = analytical_alignment and bool(
                re.search(r"выработ|generation", answer, re.I)
                and re.search(r"расход|discharge", answer, re.I)
            )
        valid = (bool(answer) and not invalid_refs and not (fact_count > 0 and forbidden_empty)
                 and not unknown_numbers and not unsupported_completeness and analytical_alignment)
        return (answer if valid else None), {
            "raw_output": raw,
            "service": service,
            "validated": valid,
            "validated_refs": refs,
            "invalid_refs": invalid_refs,
            "unknown_numbers": unknown_numbers,
            "unsupported_completeness": unsupported_completeness,
            "analytical_alignment": analytical_alignment,
            "unsupported_claims": payload.get("unsupported_claims") or [],
        }
    except Exception as exc:
        return None, {"validated": False, "error": type(exc).__name__}
