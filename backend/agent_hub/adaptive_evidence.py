from __future__ import annotations

import hashlib
import re
from datetime import date
from dataclasses import asdict, dataclass, field
from enum import Enum
from statistics import mean
from typing import Any, Iterable, Protocol


class EvidenceType(str, Enum):
    ENTITY = "ENTITY"
    RELATION = "RELATION"
    TOPOLOGY = "TOPOLOGY"
    NUMERIC = "NUMERIC"
    TEMPORAL = "TEMPORAL"
    SPATIAL = "SPATIAL"
    DOCUMENT = "DOCUMENT"
    PROVENANCE = "PROVENANCE"
    EARTH_OBSERVATION = "EARTH_OBSERVATION"


class EpistemicType(str, Enum):
    DIRECT = "DIRECT"
    COMPUTED = "COMPUTED"
    INFERRED = "INFERRED"
    INTERPRETED = "INTERPRETED"


class StoreType(str, Enum):
    GRAPH = "graph"
    DWH = "dwh"
    GIS = "gis"
    DOCUMENT = "document"
    SOURCE_CATALOG = "source_catalog"
    COMPUTE = "compute"
    EO = "eo"


class RequirementStatus(str, Enum):
    SATISFIED = "SATISFIED"
    PARTIAL = "PARTIAL"
    MISSING = "MISSING"
    CONFLICTING = "CONFLICTING"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class DecisionState(str, Enum):
    ANSWER = "ANSWER"
    PARTIAL = "PARTIAL"
    RETRIEVE_MORE = "RETRIEVE_MORE"
    ABSTAIN = "ABSTAIN"


class StepStatus(str, Enum):
    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"


class SupportStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    CONFLICTING = "CONFLICTING"


class ConflictType(str, Enum):
    VALUE_CONFLICT = "VALUE_CONFLICT"
    UNIT_CONFLICT = "UNIT_CONFLICT"
    TEMPORAL_CONFLICT = "TEMPORAL_CONFLICT"
    ENTITY_CONFLICT = "ENTITY_CONFLICT"
    RELATION_CONFLICT = "RELATION_CONFLICT"


class ConflictResolution(str, Enum):
    UNRESOLVED = "UNRESOLVED"
    RESOLVED_BY_SOURCE_PRIORITY = "RESOLVED_BY_SOURCE_PRIORITY"
    RESOLVED_BY_TEMPORAL_VALIDITY = "RESOLVED_BY_TEMPORAL_VALIDITY"


@dataclass(frozen=True)
class EntityMention:
    mention: str
    canonical_id: str | None = None
    entity_type: str | None = None


@dataclass(frozen=True)
class TimeRange:
    start: str | None = None
    end: str | None = None


@dataclass(frozen=True)
class EvidenceRequirement:
    id: str
    type: EvidenceType
    target: str | None = None
    mandatory: bool = True
    depends_on: tuple[str, ...] = ()
    parameter: str | None = None
    period: TimeRange | None = None


@dataclass
class EvidenceItem:
    evidence_id: str
    requirement_id: str
    store: StoreType
    evidence_type: EvidenceType
    epistemic_type: EpistemicType
    canonical_entity_id: str | None = None
    value: Any = None
    unit: str | None = None
    time_range: TimeRange | None = None
    source_id: str | None = None
    source_record_id: str | None = None
    retrieval_step_id: str | None = None
    confidence: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    requirement_ids: tuple[str, ...] = ()
    supported_evidence_types: tuple[EvidenceType, ...] = ()
    observed_at: str | None = None
    valid_from: str | None = None
    valid_to: str | None = None
    source_published_at: str | None = None
    retrieved_at: str | None = None


@dataclass(frozen=True)
class ClaimEvidenceLink:
    claim_id: str
    text: str
    evidence_ids: tuple[str, ...]
    epistemic_type: EpistemicType
    support_status: SupportStatus = SupportStatus.UNSUPPORTED
    computation_id: str | None = None
    relation_path_id: str | None = None


@dataclass(frozen=True)
class ComputationRecord:
    computation_id: str
    operation: str
    input_evidence_ids: tuple[str, ...]
    parameters: dict[str, Any]
    output_value: float | int
    unit: str | None
    time_scope: TimeRange | None
    implementation: str = "adaptive_evidence.aggregate/v1"
    deterministic: bool = True


@dataclass(frozen=True)
class EvidenceConflict:
    conflict_id: str
    requirement_id: str
    evidence_ids: tuple[str, ...]
    conflict_type: ConflictType
    resolution_status: ConflictResolution = ConflictResolution.UNRESOLVED


@dataclass(frozen=True)
class DataQualityProfile:
    source_id: str
    row_count: int
    entity_count: int | None
    min_date: str | None
    max_date: str | None
    distinct_months: tuple[str, ...]
    missing_value_ratio: float | None
    known_unit_ratio: float | None
    provenance_coverage: float | None
    duplicate_count: int | None


@dataclass
class RetrievalStep:
    id: str
    store: StoreType
    goal: str
    requirement_ids: tuple[str, ...]
    inputs: dict[str, Any] = field(default_factory=dict)
    depends_on: tuple[str, ...] = ()
    expected_evidence: tuple[EvidenceType, ...] = ()
    status: StepStatus = StepStatus.PENDING
    latency_ms: int = 0
    records_retrieved: int = 0
    evidence_count: int = 0
    store_calls: int = 0
    call_count: int = 0
    output_bindings: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass
class RetrievalPlan:
    plan_id: str
    steps: list[RetrievalStep]
    max_steps: int = 8
    max_sql_calls: int = 4
    max_sparql_calls: int = 3
    max_document_searches: int = 2
    timeout_ms: int = 30_000
    visited_signatures: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RequirementCoverage:
    requirement_id: str
    evidence_type: EvidenceType
    status: RequirementStatus
    evidence_ids: tuple[str, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class EvidenceCoverage:
    requirements: tuple[RequirementCoverage, ...]
    decision: DecisionState
    missing_mandatory: tuple[str, ...] = ()


def _serialise(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if hasattr(value, "__dataclass_fields__"):
        return {key: _serialise(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {key: _serialise(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_serialise(item) for item in value]
    return value


def as_json(value: Any) -> Any:
    return _serialise(value)


class EvidenceRequirementAnalyzer:
    """Schema-safe deterministic layer after (optional) LLM interpretation."""

    OOD_MARKERS = (
        "bitcoin", "биткоин", "ethereum", "эфириум", "stock price",
        "курс акций", "погода на марсе", "football", "футбол",
    )

    @classmethod
    def is_out_of_domain(cls, question: str) -> bool:
        text = str(question or "").casefold()
        return any(marker in text for marker in cls.OOD_MARKERS)

    @staticmethod
    def _period(question: str, demand: dict[str, Any]) -> TimeRange | None:
        supplied = demand.get("time_constraints") or {}
        if isinstance(supplied, dict) and (supplied.get("start") or supplied.get("end")):
            return TimeRange(supplied.get("start"), supplied.get("end"))
        dates = re.findall(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b", question)
        if dates:
            return TimeRange(min(dates), max(dates))
        match = re.search(r"\b(19|20)\d{2}\b", question)
        if match:
            year = match.group(0)
            months = {"январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма[йяею]": 5,
                      "июн": 6, "июл": 7, "август": 8, "сентябр": 9, "октябр": 10,
                      "ноябр": 11, "декабр": 12}
            found = [number for marker, number in months.items() if re.search(marker, question.casefold())]
            if found:
                return TimeRange(f"{year}-{min(found):02d}-01", f"{year}-{max(found):02d}-28")
            return TimeRange(f"{year}-01-01", f"{year}-12-31")
        return None

    def analyze(
        self,
        question: str,
        demand: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        demand = demand if isinstance(demand, dict) else {}
        entities = [
            EntityMention(str(value).strip())
            for value in (demand.get("entities") or [])
            if str(value).strip()
        ]
        text = " ".join(
            [question]
            + [str(value) for value in (demand.get("metrics") or [])]
            + [str(value) for value in (demand.get("analysis_tasks") or [])]
        ).casefold()
        requirements: list[EvidenceRequirement] = []

        def add(kind: EvidenceType, **kwargs: Any) -> str:
            identifier = f"r{len(requirements) + 1}"
            requirements.append(EvidenceRequirement(identifier, kind, **kwargs))
            return identifier

        entity_id = add(EvidenceType.ENTITY, target=entities[0].mention) if entities else None
        relation_markers = ("располож", "на какой рек", "связ", "relation", "located", "ownership")
        topology_markers = (
            "выше по теч", "ниже по теч", "upstream", "downstream", "тополог",
            "приток", "впада", "речная сеть", "речной сети", "river network",
        )
        numeric_markers = ("выработ", "расход", "значен", "максим", "средн", "generation", "discharge", "value")
        spatial_markers = ("координат", "карте", "геометр", "spatial", "where is")
        document_markers = ("документ", "отчет", "источник текст", "document", "report")
        eo_intent = bool(demand.get("need_earth_observation")) or any(marker in text for marker in (
            "спутник", "sentinel", "copernicus", "снимок", "earth observation", "ndwi",
            "water extent", "водной поверхности",
        )) or ("площад" in text and any(marker in text for marker in ("водохранилищ", "озер", "озёр", "водоем", "водоём")))
        area_intent = eo_intent and any(marker in text for marker in ("площад", "extent", "area", "маск", "mask", "сравн", "измен"))

        relation_intent = any(marker in text for marker in relation_markers)
        topology_intent = any(marker in text for marker in topology_markers) or (
            ("речн" in text and "сет" in text)
            or ("водн" in text and "объект" in text and ("связ" in text or "рек" in text))
        )
        relation_id: str | None = None
        topology_id: str | None = None
        if relation_intent:
            relation_id = add(
                EvidenceType.RELATION,
                target="source-backed semantic relation",
                depends_on=(entity_id,) if entity_id else (),
            )
        if topology_intent:
            topology_id = add(
                EvidenceType.TOPOLOGY,
                target="hydrological network",
                depends_on=(relation_id,) if relation_id else ((entity_id,) if entity_id else ()),
            )
        gauge_intent = any(marker in text for marker in ("уровн", "водомер", "water level", "gauge"))
        if area_intent:
            add(EvidenceType.NUMERIC, parameter="surface_water_area",
                depends_on=(topology_id,) if topology_id else ())
        if any(marker in text for marker in numeric_markers) or bool(demand.get("need_dwh")) or gauge_intent:
            add(
                EvidenceType.NUMERIC,
                parameter=(demand.get("metrics") or ["water_level" if gauge_intent else None])[0],
                depends_on=(topology_id,) if topology_id else (),
            )
        period = self._period(question, demand)
        if period:
            add(EvidenceType.TEMPORAL, period=period)
        if any(marker in text for marker in spatial_markers) or eo_intent:
            add(EvidenceType.SPATIAL, depends_on=(entity_id,) if entity_id else ())
        if eo_intent:
            add(EvidenceType.EARTH_OBSERVATION, target="Sentinel-2 AOI observation", period=period,
                depends_on=(entity_id,) if entity_id else ())
        if any(marker in text for marker in document_markers):
            add(EvidenceType.DOCUMENT)
        if requirements:
            add(EvidenceType.PROVENANCE, target="source lineage")

        return {
            "entities": as_json(entities),
            "requirements": requirements,
            "out_of_domain": self.is_out_of_domain(question),
        }


@dataclass(frozen=True)
class StoreCapability:
    preferred: tuple[StoreType, ...]
    fallback: tuple[StoreType, ...] = ()


class StoreCapabilityRegistry:
    def __init__(self) -> None:
        self._capabilities = {
            EvidenceType.ENTITY: StoreCapability((StoreType.GRAPH,), (StoreType.DWH,)),
            EvidenceType.RELATION: StoreCapability((StoreType.GRAPH,)),
            EvidenceType.TOPOLOGY: StoreCapability((StoreType.GRAPH,)),
            EvidenceType.NUMERIC: StoreCapability((StoreType.DWH,)),
            EvidenceType.TEMPORAL: StoreCapability((StoreType.DWH,)),
            EvidenceType.SPATIAL: StoreCapability((StoreType.GRAPH, StoreType.GIS)),
            EvidenceType.DOCUMENT: StoreCapability((StoreType.DOCUMENT,)),
            EvidenceType.PROVENANCE: StoreCapability(
                (StoreType.DWH, StoreType.GRAPH), (StoreType.SOURCE_CATALOG,)
            ),
            EvidenceType.EARTH_OBSERVATION: StoreCapability((StoreType.EO,)),
        }

    def capability(self, evidence_type: EvidenceType) -> StoreCapability:
        return self._capabilities[evidence_type]

    def to_dict(self) -> dict[str, Any]:
        return {kind.value: as_json(value) for kind, value in self._capabilities.items()}


class DocumentRetrievalAdapter(Protocol):
    """Extension boundary; no vector infrastructure is implied by this API."""

    configured: bool

    def search(
        self,
        *,
        question: str,
        requirement: EvidenceRequirement,
        limit: int,
    ) -> list[EvidenceItem]: ...


class UnavailableDocumentRetriever:
    configured = False

    def search(
        self,
        *,
        question: str,
        requirement: EvidenceRequirement,
        limit: int,
    ) -> list[EvidenceItem]:
        return []


class AdaptiveCrossStorePlanner:
    def __init__(self, registry: StoreCapabilityRegistry | None = None) -> None:
        self.registry = registry or StoreCapabilityRegistry()

    def plan(self, question: str, requirements: Iterable[EvidenceRequirement]) -> RetrievalPlan:
        requirements = list(requirements)
        kinds = {item.type for item in requirements}
        need_graph = bool(kinds & {EvidenceType.RELATION, EvidenceType.TOPOLOGY, EvidenceType.SPATIAL, EvidenceType.EARTH_OBSERVATION})
        need_dwh = any(item.type == EvidenceType.NUMERIC and item.parameter != "surface_water_area"
                       for item in requirements) or (EvidenceType.TEMPORAL in kinds and EvidenceType.EARTH_OBSERVATION not in kinds)
        steps: list[RetrievalStep] = []

        if need_graph:
            graph_ids = tuple(
                item.id for item in requirements
                if item.type in {EvidenceType.ENTITY, EvidenceType.RELATION, EvidenceType.TOPOLOGY, EvidenceType.SPATIAL, EvidenceType.PROVENANCE}
            )
            steps.append(RetrievalStep(
                "step-graph", StoreType.GRAPH,
                "resolve canonical entities and source-backed graph relations",
                graph_ids,
                expected_evidence=tuple(item.type for item in requirements if item.id in graph_ids),
            ))
        if need_dwh:
            dwh_ids = tuple(
                item.id for item in requirements
                if item.type in {EvidenceType.ENTITY, EvidenceType.NUMERIC, EvidenceType.TEMPORAL, EvidenceType.PROVENANCE}
            )
            steps.append(RetrievalStep(
                "step-dwh", StoreType.DWH,
                "retrieve basin-scoped numeric and temporal facts",
                dwh_ids,
                inputs={"canonical_entity_ids": "$step-graph.canonical_entity_ids"} if need_graph else {},
                depends_on=("step-graph",) if need_graph else (),
                expected_evidence=tuple(item.type for item in requirements if item.id in dwh_ids),
            ))
        if EvidenceType.EARTH_OBSERVATION in kinds:
            eo_ids = tuple(item.id for item in requirements if item.type in {
                EvidenceType.ENTITY, EvidenceType.SPATIAL, EvidenceType.TEMPORAL,
                EvidenceType.EARTH_OBSERVATION, EvidenceType.PROVENANCE,
            })
            steps.append(RetrievalStep(
                "step-eo", StoreType.EO,
                "discover bounded scenes and compute only a canonical AOI window",
                eo_ids, inputs={"canonical_entity_ids": "$step-graph.canonical_entity_ids"},
                depends_on=("step-graph",),
                expected_evidence=(EvidenceType.EARTH_OBSERVATION,),
            ))
        if EvidenceType.DOCUMENT in kinds:
            doc_ids = tuple(item.id for item in requirements if item.type == EvidenceType.DOCUMENT)
            steps.append(RetrievalStep(
                "step-document", StoreType.DOCUMENT,
                "retrieve source documents through the optional document adapter",
                doc_ids, expected_evidence=(EvidenceType.DOCUMENT,),
            ))
        if not steps and requirements:
            entity_ids = tuple(item.id for item in requirements if item.type in {EvidenceType.ENTITY, EvidenceType.PROVENANCE})
            steps.append(RetrievalStep(
                "step-graph", StoreType.GRAPH, "resolve canonical entity", entity_ids,
                expected_evidence=tuple(item.type for item in requirements if item.id in entity_ids),
            ))
        digest = hashlib.sha256(question.encode("utf-8")).hexdigest()[:12]
        return RetrievalPlan(f"plan-{digest}", steps)


class EvidenceSufficiencyController:
    def evaluate(
        self,
        requirements: Iterable[EvidenceRequirement],
        items: Iterable[EvidenceItem],
        *,
        out_of_domain: bool = False,
        retrievable_missing: set[str] | None = None,
        conflicts: Iterable[EvidenceConflict] = (),
        missing_reasons: dict[str, str] | None = None,
    ) -> EvidenceCoverage:
        requirements = list(requirements)
        items = list(items)
        if out_of_domain:
            return EvidenceCoverage((), DecisionState.ABSTAIN, tuple(item.id for item in requirements if item.mandatory))
        coverage: list[RequirementCoverage] = []
        missing: list[str] = []
        retrievable_missing = retrievable_missing or set()
        missing_reasons = missing_reasons or {}
        unresolved = {conflict.requirement_id for conflict in conflicts if conflict.resolution_status == ConflictResolution.UNRESOLVED}
        for requirement in requirements:
            matched = [
                item for item in items
                if item.requirement_id == requirement.id or requirement.id in item.requirement_ids
            ]
            if requirement.id in unresolved:
                status = RequirementStatus.CONFLICTING
                reason = "unresolved source-backed evidence conflict"
            elif matched:
                status = RequirementStatus.PARTIAL if any(
                    requirement.id in item.metadata.get("partial_requirement_ids", ())
                    or (item.metadata.get("partial") and (item.requirement_id == requirement.id or requirement.id in item.requirement_ids))
                    for item in matched
                ) else RequirementStatus.SATISFIED
                reason = "source-backed evidence collected" if status == RequirementStatus.SATISFIED else next(
                    (str(item.metadata.get("partial_reason")) for item in matched if item.metadata.get("partial_reason")),
                    "evidence covers only part of the requested range",
                )
            else:
                status = RequirementStatus.MISSING
                reason = missing_reasons.get(requirement.id, "no source-backed evidence was retrieved")
                if requirement.mandatory:
                    missing.append(requirement.id)
            coverage.append(RequirementCoverage(
                requirement.id, requirement.type, status,
                tuple(item.evidence_id for item in matched), reason,
            ))
        if not missing and all(item.status == RequirementStatus.SATISFIED for item in coverage if item.requirement_id):
            decision = DecisionState.ANSWER
        elif any(item in retrievable_missing for item in missing):
            decision = DecisionState.RETRIEVE_MORE
        else:
            decision = DecisionState.PARTIAL
        return EvidenceCoverage(tuple(coverage), decision, tuple(missing))


def validate_claims(
    proposed: Iterable[dict[str, Any]],
    evidence_items: Iterable[EvidenceItem],
    computations: Iterable[ComputationRecord] = (),
    report_text: str | None = None,
    conflicts: Iterable[EvidenceConflict] = (),
) -> tuple[list[ClaimEvidenceLink], list[str]]:
    """Validate references, not semantic entailment; never trust model support labels."""
    known = {item.evidence_id for item in evidence_items}
    computation_map = {item.computation_id: item for item in computations}
    unresolved_conflict_ids = {
        evidence_id
        for conflict in conflicts if conflict.resolution_status == ConflictResolution.UNRESOLVED
        for evidence_id in conflict.evidence_ids
    }
    claims: list[ClaimEvidenceLink] = []
    errors: list[str] = []
    for index, raw in enumerate(proposed):
        if not isinstance(raw, dict) or not str(raw.get("text") or "").strip():
            errors.append(f"claim {index + 1}: missing text")
            continue
        if report_text is not None and str(raw["text"]).strip() not in report_text:
            errors.append(f"claim {index + 1}: text not found in final report")
            continue
        requested = raw.get("evidence_ids") or []
        if not isinstance(requested, list):
            requested = []
        valid = tuple(dict.fromkeys(str(value) for value in requested if str(value) in known))
        invalid = [str(value) for value in requested if str(value) not in known]
        if invalid:
            errors.append(f"claim {index + 1}: invalid evidence IDs {invalid}")
        try:
            epistemic = EpistemicType(str(raw.get("epistemic_type") or "INTERPRETED"))
        except ValueError:
            epistemic = EpistemicType.INTERPRETED
            errors.append(f"claim {index + 1}: invalid epistemic type")
        computation_id = str(raw.get("computation_id") or "") or None
        if computation_id and computation_id not in computation_map:
            errors.append(f"claim {index + 1}: invalid computation ID {computation_id}")
            computation_id = None
        if epistemic == EpistemicType.COMPUTED and computation_id:
            needed = set(computation_map[computation_id].input_evidence_ids)
            if not needed.issubset(valid):
                errors.append(f"claim {index + 1}: incomplete computation lineage")
                computation_id = None
        status = SupportStatus.PARTIALLY_SUPPORTED if valid else SupportStatus.UNSUPPORTED
        if epistemic == EpistemicType.COMPUTED and not computation_id:
            status = SupportStatus.UNSUPPORTED
        if set(valid) & unresolved_conflict_ids:
            status = SupportStatus.CONFLICTING
        claims.append(ClaimEvidenceLink(
            claim_id=f"claim-{index + 1}", text=str(raw["text"]).strip()[:1000],
            evidence_ids=valid, epistemic_type=epistemic, support_status=status,
            computation_id=computation_id,
            relation_path_id=str(raw.get("relation_path_id") or "") or None,
        ))
    return claims, errors


def compute_aggregate(
    operation: str, values: Iterable[tuple[EvidenceItem, float | int]],
    *, unit: str | None = None, time_scope: TimeRange | None = None,
) -> ComputationRecord:
    """Deterministic arithmetic over explicitly identified direct inputs."""
    inputs = list(values)
    if not inputs or any(item.epistemic_type != EpistemicType.DIRECT for item, _ in inputs):
        raise ValueError("aggregate requires direct numeric evidence")
    numbers = [float(value) for _, value in inputs]
    operation = operation.upper()
    operations = {
        "COUNT": lambda: len(numbers), "SUM": lambda: sum(numbers),
        "MIN": lambda: min(numbers), "MAX": lambda: max(numbers),
        "MEAN": lambda: mean(numbers),
    }
    if operation not in operations:
        raise ValueError("unsupported aggregation")
    evidence_ids = tuple(item.evidence_id for item, _ in inputs)
    digest = hashlib.sha256((operation + ":" + ",".join(evidence_ids) + ":" + ",".join(map(str, numbers))).encode()).hexdigest()[:12]
    return ComputationRecord(
        f"compute-{digest}", operation, evidence_ids, {"input_count": len(inputs)},
        operations[operation](), None if operation == "COUNT" else unit,
        time_scope,
    )


def detect_evidence_conflicts(
    requirements: Iterable[EvidenceRequirement], items: Iterable[EvidenceItem],
) -> list[EvidenceConflict]:
    """Only compare scalar facts with identical entity, parameter and overlapping validity."""
    requirements = list(requirements)
    items = list(items)
    result: list[EvidenceConflict] = []

    def assertions(item: EvidenceItem) -> list[dict[str, Any]]:
        if isinstance(item.value, dict):
            rows = [row for row in item.value.get("rows", []) if isinstance(row, dict)]
            collected = []
            for row in rows:
                value = next((row.get(key) for key in ("value_numeric", "generation_value", "value", "discharge") if isinstance(row.get(key), (str, int, float))), None)
                if value is None:
                    continue
                collected.append({
                    "entity": row.get("entity_id") or row.get("station_entity_id") or item.canonical_entity_id,
                    "parameter": row.get("parameter_name") or row.get("parameter") or item.metadata.get("parameter"),
                    "value": value,
                    "unit": row.get("unit") or row.get("generation_unit") or item.unit,
                    "observed_at": row.get("observation_date") or row.get("date") or item.observed_at,
                    "valid_from": row.get("valid_from") or item.valid_from,
                    "valid_to": row.get("valid_to") or item.valid_to,
                })
            return collected
        if not isinstance(item.value, (str, int, float)):
            return []
        return [{
            "entity": item.canonical_entity_id,
            "parameter": item.metadata.get("parameter"), "value": item.value,
            "unit": item.unit, "observed_at": item.observed_at,
            "valid_from": item.valid_from, "valid_to": item.valid_to,
        }]

    for requirement in requirements:
        if requirement.type not in {EvidenceType.NUMERIC, EvidenceType.RELATION, EvidenceType.ENTITY}:
            continue
        candidates = [item for item in items if requirement.id == item.requirement_id or requirement.id in item.requirement_ids]
        for left_index, left in enumerate(candidates):
            for right in candidates[left_index + 1:]:
                if left.evidence_id == right.evidence_id:
                    continue
                for a in assertions(left):
                    for b in assertions(right):
                        if not a["entity"] or a["entity"] != b["entity"]:
                            continue
                        if a["parameter"] != b["parameter"]:
                            continue
                        if a["observed_at"] and b["observed_at"] and str(a["observed_at"])[:10] != str(b["observed_at"])[:10]:
                            continue
                        if a["valid_to"] and b["valid_from"] and str(a["valid_to"]) < str(b["valid_from"]):
                            continue
                        if b["valid_to"] and a["valid_from"] and str(b["valid_to"]) < str(a["valid_from"]):
                            continue
                        kind = None
                        if a["unit"] and b["unit"] and a["unit"] != b["unit"]:
                            kind = ConflictType.UNIT_CONFLICT
                        elif a["value"] != b["value"]:
                            kind = {
                                EvidenceType.NUMERIC: ConflictType.VALUE_CONFLICT,
                                EvidenceType.RELATION: ConflictType.RELATION_CONFLICT,
                                EvidenceType.ENTITY: ConflictType.ENTITY_CONFLICT,
                            }[requirement.type]
                        if kind and not any(c.evidence_ids == (left.evidence_id, right.evidence_id) and c.requirement_id == requirement.id and c.conflict_type == kind for c in result):
                            result.append(EvidenceConflict(
                                f"conflict-{len(result) + 1}", requirement.id,
                                (left.evidence_id, right.evidence_id), kind,
                            ))
    return result


def quality_profiles_from_bundle(evidence: dict[str, Any]) -> list[DataQualityProfile]:
    profiles: list[DataQualityProfile] = []
    for record in (evidence.get("dwh") or {}).get("sql_results") or []:
        rows = [row for row in (record.get("result") or {}).get("rows", []) if isinstance(row, dict)]
        dates = [str(row.get("observation_date") or row.get("date"))[:10] for row in rows if row.get("observation_date") or row.get("date")]
        entities = {str(row.get("entity_id") or row.get("station_entity_id")) for row in rows if row.get("entity_id") or row.get("station_entity_id")}
        value_rows = [row for row in rows if any("value" in key.casefold() for key in row)]
        units = [row.get("unit") or row.get("generation_unit") for row in rows]
        fingerprints = [repr(sorted(row.items())) for row in rows]
        profiles.append(DataQualityProfile(
            source_id=str(record.get("name") or "dwh_query"), row_count=len(rows),
            entity_count=len(entities) if entities else None,
            min_date=min(dates) if dates else None, max_date=max(dates) if dates else None,
            distinct_months=tuple(sorted({item[:7] for item in dates})),
            missing_value_ratio=(sum(all(value is None for key, value in row.items() if "value" in key.casefold()) for row in value_rows) / len(value_rows)) if value_rows else None,
            known_unit_ratio=(sum(value not in (None, "") for value in units) / len(units)) if units else None,
            provenance_coverage=(sum(bool(row.get("source_id") or row.get("source_name") or row.get("source_row")) for row in rows) / len(rows)) if rows else None,
            duplicate_count=len(fingerprints) - len(set(fingerprints)),
        ))
    return profiles


def evidence_items_from_bundle(
    requirements: Iterable[EvidenceRequirement],
    evidence: dict[str, Any],
) -> list[EvidenceItem]:
    """Create one canonical payload per store result and bind only supported requirements."""
    requirements = list(requirements)
    result: list[EvidenceItem] = []
    by_type = {kind: [r for r in requirements if r.type == kind] for kind in EvidenceType}
    date_fields = ("observation_date", "date", "timestamp", "period_start", "observed_at")
    entity_fields = ("entity_id", "station_entity_id", "canonical_entity_id", "station_name", "entity_name", "facility_name")
    numeric_fields = ("value", "value_numeric", "generation_value", "discharge", "max_value", "avg_value", "total")
    topology_predicates = {
        "locatedon", "tributaryof", "flowsinto", "upstreamof", "downstreamof",
        "hasupstream", "hasdownstream", "observes", "onriver",
    }
    metadata_predicates = {"type", "label", "altlabel", "sourcesystem", "sourcerecordid", "sourcesheet"}

    def local_name(value: Any) -> str:
        return re.split(r"[/#]", str(value or ""))[-1].casefold()

    def parsed_dates(rows: list[dict[str, Any]]) -> list[date]:
        values: list[date] = []
        for row in rows:
            for key in date_fields:
                raw = row.get(key)
                if raw in (None, ""):
                    continue
                try:
                    values.append(date.fromisoformat(str(raw)[:10]))
                except ValueError:
                    pass
        return values

    def bind(
        store: StoreType,
        payload: dict[str, Any],
        source: str,
        step: str,
        supported: list[EvidenceRequirement],
        *,
        partial_ids: list[str] | None = None,
        item_time_range: TimeRange | None = None,
    ) -> None:
        if not supported:
            return
        ids = tuple(dict.fromkeys(r.id for r in supported))
        types = tuple(dict.fromkeys(r.type for r in supported))
        rows = [row for row in payload.get("rows", []) if isinstance(row, dict)]
        only = rows[0] if len(rows) == 1 else {}
        result.append(EvidenceItem(
            f"ev-{len(result) + 1}", ids[0], store, types[0], EpistemicType.DIRECT,
            value=payload, time_range=item_time_range, source_id=source,
            retrieval_step_id=step,
            metadata={"partial_requirement_ids": tuple(partial_ids or ())},
            requirement_ids=ids, supported_evidence_types=types,
            canonical_entity_id=str(only.get("entity_id") or only.get("station_entity_id")) if (only.get("entity_id") or only.get("station_entity_id")) else None,
            observed_at=str(only.get("observation_date")) if only.get("observation_date") else None,
            valid_from=str(only.get("valid_from")) if only.get("valid_from") else None,
            valid_to=str(only.get("valid_to")) if only.get("valid_to") else None,
            source_published_at=str(only.get("source_published_at")) if only.get("source_published_at") else None,
            retrieved_at=str(recorded_at) if (recorded_at := evidence.get("retrieved_at")) else None,
        ))

    for record in (evidence.get("dwh") or {}).get("sql_results") or []:
        payload = record.get("result") or {}
        rows = [row for row in payload.get("rows", []) if isinstance(row, dict)]
        if not rows:
            bind(StoreType.DWH, payload, record.get("name") or "dwh_query", "step-dwh", by_type[EvidenceType.PROVENANCE])
            continue
        supported: list[EvidenceRequirement] = []
        if any(any(row.get(key) not in (None, "") for key in entity_fields) for row in rows):
            supported.extend(by_type[EvidenceType.ENTITY])
        has_numeric = any(
            any(
                row.get(key) is not None
                for key in row
                if key in numeric_fields or any(token in key.casefold() for token in ("value", "generation", "discharge", "amount", "total", "maximum", "average"))
            )
            for row in rows
        )
        if has_numeric:
            supported.extend(by_type[EvidenceType.NUMERIC])
        dates = parsed_dates(rows)
        temporal = by_type[EvidenceType.TEMPORAL] if dates or any(row.get("quarter") is not None for row in rows) else []
        supported.extend(temporal)
        supported.extend(by_type[EvidenceType.PROVENANCE])
        partial_ids: list[str] = []
        observed_range = TimeRange(str(min(dates)), str(max(dates))) if dates else None
        quarters = {row.get("quarter") for row in rows if row.get("quarter") is not None}
        for requirement in temporal:
            period = requirement.period
            partial = False
            if period and dates:
                start = date.fromisoformat(period.start) if period.start else None
                end = date.fromisoformat(period.end) if period.end else None
                partial = bool((start and min(dates) > start) or (end and max(dates) < end))
            if period and period.start and period.end and period.start[:4] == period.end[:4] and quarters and len(quarters) < 4:
                partial = True
            if partial:
                partial_ids.append(requirement.id)
        bind(StoreType.DWH, payload, record.get("name") or "dwh_query", "step-dwh", supported,
             partial_ids=partial_ids, item_time_range=observed_range)

    graph = evidence.get("graph") or {}
    graph_results = (graph.get("search_results") or []) + (graph.get("neighborhoods") or []) + (graph.get("sparql_results") or [])
    for record in graph_results:
        payload = record.get("result") if isinstance(record, dict) and "result" in record else record
        if not isinstance(payload, dict):
            continue
        rows = [row for row in payload.get("rows", []) if isinstance(row, dict)]
        if not rows:
            continue
        predicates = {local_name(row.get("predicate")) for row in rows if row.get("predicate")}
        supported: list[EvidenceRequirement] = []
        if predicates & {"type", "label", "altlabel"} or any(row.get("subject") or row.get("object") for row in rows):
            supported.extend(by_type[EvidenceType.ENTITY])
        if predicates - metadata_predicates:
            supported.extend(by_type[EvidenceType.RELATION])
        if predicates & topology_predicates:
            supported.extend(by_type[EvidenceType.TOPOLOGY])
        if predicates & {"geometry", "latitude", "longitude", "coordinates", "wkt"}:
            supported.extend(by_type[EvidenceType.SPATIAL])
        supported.extend(by_type[EvidenceType.PROVENANCE])
        bind(StoreType.GRAPH, {"row_count": len(rows), "rows": rows},
             record.get("term") or record.get("iri") or record.get("name") or "graph_assertion",
             "step-graph", supported)
    return result


def apply_trace_metrics(plan: RetrievalPlan, evidence: dict[str, Any], items: list[EvidenceItem]) -> RetrievalPlan:
    dwh = evidence.get("dwh") or {}
    graph = evidence.get("graph") or {}
    metrics = evidence.get("retrieval_metrics") or {}
    plan.visited_signatures = list(metrics.get("visited_query_signatures") or [])
    for step in plan.steps:
        matched = [item for item in items if item.retrieval_step_id == step.id]
        step.evidence_count = len(matched)
        trace = [call for call in metrics.get("execution_trace", []) if call.get("store") == step.store.value]
        if trace:
            step.latency_ms = sum(int(call.get("latency_ms") or 0) for call in trace)
            step.records_retrieved = sum(int(call.get("records_retrieved") or 0) for call in trace)
            step.store_calls = step.call_count = len(trace)
            failures = [str(call.get("error")) for call in trace if call.get("error")]
            step.error = "; ".join(failures) or None
        if step.store == StoreType.DWH and not trace:
            records = dwh.get("sql_results") or []
            step.store_calls = len(records) + len(dwh.get("sql_failures") or [])
            step.records_retrieved = sum(int((item.get("result") or {}).get("row_count") or 0) for item in records)
            step.call_count = step.store_calls
        elif step.store == StoreType.GRAPH and not trace:
            records = (graph.get("search_results") or []) + (graph.get("neighborhoods") or []) + (graph.get("sparql_results") or [])
            step.store_calls = len(records)
            step.records_retrieved = sum(int(((item.get("result") or item) if isinstance(item, dict) else {}).get("row_count") or 0) for item in records)
            canonical_ids: list[str] = []
            for record in graph.get("search_results") or []:
                for row in (record.get("result") or {}).get("rows") or []:
                    for key in ("subject", "object"):
                        value = row.get(key) if isinstance(row, dict) else None
                        if isinstance(value, str) and value.startswith(("http://", "https://")) and value not in canonical_ids:
                            canonical_ids.append(value)
            step.output_bindings["canonical_entity_ids"] = canonical_ids
            step.call_count = step.store_calls
        if step.store == StoreType.DOCUMENT:
            step.status = StepStatus.SKIPPED
            step.error = "document adapter is not configured"
        elif step.store_calls and step.evidence_count:
            step.status = StepStatus.COMPLETED
        elif step.store_calls:
            step.status = StepStatus.FAILED
        else:
            step.status = StepStatus.SKIPPED
    return plan
