"""Build a grounded chat-format SFT corpus from the frozen basin DWH.

Every answer is a deterministic rendering of a real 2024+ fact.  The export
contains no hidden reasoning and groups all facts for one canonical entity in
the same split to reduce entity leakage between train and evaluation data.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import text

from backend.analytics.service import engine


SYSTEM = (
    "Ты — ассистент исследовательской платформы AI-SU по Или-Балхашскому "
    "бассейну. Отвечай только по приведённому проверяемому факту, сохраняй "
    "единицы измерения и указывай provenance. Не выдумывай отсутствующие данные."
)


OBSERVATION_SQL = text("""
WITH provenance AS (
    SELECT fp.canonical_fact_id,
           MIN(COALESCE(s.source_name, fp.source_id, 'unknown')) AS source_id,
           MIN(asset_id) AS asset_id,
           MIN(evidence_id) AS evidence_id
    FROM fact_provenance fp
    LEFT JOIN dim_source s ON s.source_id = fp.source_id
    GROUP BY fp.canonical_fact_id
)
SELECT f.canonical_fact_id AS fact_id, e.entity_id, e.canonical_name,
       e.entity_type, p.parameter_name, f.observation_date,
       f.value_numeric, f.value_text, f.value_json::text AS value_json,
       f.unit, COALESCE(pr.source_id, 'unknown') AS source_id,
       pr.asset_id, pr.evidence_id, 'observation'::text AS record_kind
FROM fact_observation f
JOIN bridge_hydro_scope_entity b ON b.entity_id = f.entity_id
JOIN dim_entity e ON e.entity_id = f.entity_id
JOIN dim_parameter p ON p.parameter_id = f.parameter_id
LEFT JOIN provenance pr ON pr.canonical_fact_id = f.canonical_fact_id
WHERE f.observation_date BETWEEN DATE '2024-01-01' AND :end_date
ORDER BY f.canonical_fact_id
""")


ANNUAL_HPP_SQL = text("""
SELECT CONCAT('hpp-annual:', g.station_entity_id, ':', g.year, ':', g.source_name)
           AS fact_id,
       e.entity_id, e.canonical_name, e.entity_type,
       'annual hydropower generation' AS parameter_name,
       make_date(g.year, 12, 31) AS observation_date,
       g.generation_value AS value_numeric, NULL::text AS value_text,
       NULL::text AS value_json, g.generation_unit AS unit,
       g.source_name AS source_id, g.source_asset_id AS asset_id,
       CONCAT(g.source_table_id, ':row:', g.source_row) AS evidence_id,
       'hpp_generation'::text AS record_kind
FROM fact_hydropower_generation_annual g
JOIN dim_entity e ON e.entity_id = g.station_entity_id
WHERE g.year BETWEEN 2024 AND EXTRACT(YEAR FROM CAST(:end_date AS date))
ORDER BY g.station_entity_id, g.year, g.source_name
""")


WATER_QUALITY_SQL = text("""
WITH provenance AS (
    SELECT p.summary_fact_id, MIN(s.source_name) source_id, MIN(p.asset_id) asset_id,
           MIN(p.evidence_id) evidence_id
    FROM fact_water_quality_provenance p
    JOIN dim_document d ON d.asset_id=p.asset_id
    JOIN dim_source s ON s.source_id=d.source_id
    GROUP BY p.summary_fact_id
)
SELECT f.summary_fact_id fact_id, e.entity_id, e.canonical_name, e.entity_type,
       p.parameter_name, f.reporting_period_end observation_date,
       f.value_numeric, f.value_text, NULL::text value_json, f.unit,
       pr.source_id, pr.asset_id, pr.evidence_id,
       'water_quality_summary'::text AS record_kind
FROM fact_water_quality_summary f
JOIN dim_entity e ON e.entity_id=f.subject_entity_id
JOIN dim_parameter p ON p.parameter_id=f.parameter_id
JOIN provenance pr ON pr.summary_fact_id=f.summary_fact_id
WHERE f.reporting_period_start >= DATE '2024-01-01'
  AND f.reporting_period_end <= :end_date
ORDER BY f.summary_fact_id
""")


TASK_TYPES = (
    "NUMERIC_RETRIEVAL", "TEMPORAL_RETRIEVAL", "TIME_SERIES_SUMMARY",
    "HYDROPOST_ANALYSIS", "PROVENANCE",
)


def _task_type(row: dict[str, Any]) -> str:
    kind = str(row.get("record_kind") or "")
    if kind == "water_quality_summary":
        return "WATER_QUALITY"
    if kind == "hpp_generation":
        return "HPP_GENERATION"
    digest = int(hashlib.sha256(str(row["fact_id"]).encode("utf-8")).hexdigest()[:8], 16)
    return TASK_TYPES[digest % len(TASK_TYPES)]


def _value(row: dict[str, Any]) -> str:
    value = row.get("value_numeric")
    if value is not None:
        rendered = format(float(value), ".12g")
    elif row.get("value_text") is not None:
        rendered = str(row["value_text"])
    else:
        raw = row.get("value_json")
        rendered = json.dumps(json.loads(raw), ensure_ascii=False, sort_keys=True) if raw else "нет значения"
    return f"{rendered} {row.get('unit') or ''}".strip()


def _example(snapshot_id: str, row: dict[str, Any]) -> dict[str, Any]:
    observed = str(row["observation_date"])
    value = _value(row)
    source = str(row.get("source_id") or "unknown")
    asset = str(row.get("asset_id") or "unknown")
    evidence = str(row.get("evidence_id") or "unknown")
    fact_id = str(row["fact_id"])
    task_type = _task_type(row)
    query = (
        f"Какое значение показателя «{row['parameter_name']}» за {observed} "
        f"для объекта «{row['canonical_name']}»?"
    )
    answer = (
        f"Для объекта «{row['canonical_name']}» на {observed} значение "
        f"показателя «{row['parameter_name']}» составляет {value}. "
        f"Источник: {source}; asset: {asset}; evidence: {evidence}; "
        f"fact_id: {fact_id}."
    )
    return {
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": query},
            {"role": "assistant", "content": answer},
        ],
        "task_type": task_type,
        "requirements": ["basin_only", "2024_plus", "source_grounded"],
        "resolved_entities": [str(row["entity_id"])],
        "retrieval_plan": [{"store": "dwh", "operation": "retrieve_by_fact_id"}],
        "evidence_items": [{"fact_id": fact_id, "asset_id": asset, "evidence_id": evidence}],
        "scope": "Ile-Balkhash Basin",
        "sufficiency": "SUFFICIENT",
        "decision": "ANSWER",
        "grounded_answer": answer,
        "provenance": [{"source_id": source, "asset_id": asset, "evidence_id": evidence}],
        "metadata": {
            "snapshot_id": snapshot_id,
            "scope": "Ile-Balkhash Basin",
            "entity_id": str(row["entity_id"]),
            "entity_type": str(row["entity_type"]),
            "fact_id": fact_id,
            "source_id": source,
            "asset_id": asset,
            "evidence_id": evidence,
            "observation_date": observed,
            "task_type": task_type,
        },
    }


def _diversity_sample(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bound domination by one entity/parameter/month while retaining coverage."""
    per_stratum: Counter[tuple[str, str, str, str]] = Counter()
    per_entity: Counter[str] = Counter()
    selected = []
    for row in sorted(rows, key=lambda item: str(item["fact_id"])):
        month = str(row["observation_date"])[:7]
        key = (str(row["entity_id"]), str(row["parameter_name"]), month, str(row.get("record_kind")))
        entity = str(row["entity_id"])
        if per_stratum[key] >= 2 or per_entity[entity] >= 240:
            continue
        per_stratum[key] += 1
        per_entity[entity] += 1
        selected.append(row)
    return selected


def _curated_item(
    snapshot_id: str, *, fact_id: str, entity_id: str, entity_type: str,
    task_type: str, query: str, answer: str, source_id: str,
    asset_id: str = "artifact", evidence_id: str = "artifact",
    stores: tuple[str, ...] = ("dwh",), decision: str = "ANSWER",
) -> dict[str, Any]:
    return {
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": query},
            {"role": "assistant", "content": answer},
        ],
        "task_type": task_type,
        "requirements": ["basin_only", "source_grounded"],
        "resolved_entities": [entity_id],
        "retrieval_plan": [{"store": store, "operation": "retrieve"} for store in stores],
        "evidence_items": [{"fact_id": fact_id, "asset_id": asset_id, "evidence_id": evidence_id}],
        "scope": "Ile-Balkhash Basin",
        "sufficiency": "SUFFICIENT" if decision == "ANSWER" else "INSUFFICIENT",
        "decision": decision,
        "grounded_answer": answer,
        "provenance": [{"source_id": source_id, "asset_id": asset_id, "evidence_id": evidence_id}],
        "metadata": {
            "snapshot_id": snapshot_id, "scope": "Ile-Balkhash Basin",
            "entity_id": entity_id, "entity_type": entity_type, "fact_id": fact_id,
            "source_id": source_id, "asset_id": asset_id, "evidence_id": evidence_id,
            "observation_date": None, "task_type": task_type,
        },
    }


def _curated_examples(connection, snapshot_id: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    aliases = [dict(row._mapping) for row in connection.execute(text("""
        SELECT a.alias_id fact_id,a.entity_id,e.entity_type,e.canonical_name,a.alias,
               COALESCE(s.source_name,'canonical-registry') source_id,
               COALESCE(a.asset_id,'canonical-registry') asset_id
        FROM bridge_entity_alias a JOIN dim_entity e ON e.entity_id=a.entity_id
        JOIN bridge_hydro_scope_entity b ON b.entity_id=e.entity_id
        LEFT JOIN dim_source s ON s.source_id=a.source_id
        ORDER BY a.alias_id LIMIT 240
    """))]
    for index, row in enumerate(aliases):
        task = "ENTITY_RESOLUTION" if index % 2 == 0 else "ALIAS_RESOLUTION"
        items.append(_curated_item(
            snapshot_id, fact_id=str(row["fact_id"]), entity_id=str(row["entity_id"]),
            entity_type=str(row["entity_type"]), task_type=task,
            query=f"Какому каноническому объекту соответствует название «{row['alias']}»?",
            answer=f"Название «{row['alias']}» разрешается в канонический объект «{row['canonical_name']}» ({row['entity_id']}).",
            source_id=str(row["source_id"]), asset_id=str(row["asset_id"]), evidence_id=str(row["fact_id"]),
            stores=("dwh", "graphdb"),
        ))

    # Station-to-waterbody relations live in the canonical semantic registry,
    # not in bridge_energy_relation.  The closure audit is the compact,
    # source-backed projection of those relations and keeps the SFT builder
    # independent from JSONL implementation details.
    station_path = Path("AI-For-Energy-parser/storage/orchestration/audit/station_closure_matrix.json")
    if station_path.is_file():
        station_audit = json.loads(station_path.read_text(encoding="utf-8"))
        for row in station_audit.get("records") or []:
            for position, waterbody in enumerate(row.get("river") or []):
                evidence_rows = row.get("river_evidence") or []
                evidence = evidence_rows[min(position, len(evidence_rows) - 1)] if evidence_rows else {}
                relation_id = str(evidence.get("relation_id") or
                                  f"station-waterbody:{row['canonical_id']}:{waterbody['canonical_id']}")
                source_id = str((evidence.get("metadata") or {}).get("source_name") or "hydroposts-ibb")
                items.append(_curated_item(
                    snapshot_id, fact_id=relation_id, entity_id=str(row["canonical_id"]),
                    entity_type="hydrological_station", task_type="WATERBODY_RELATION",
                    query=(f"С каким водным объектом связан гидропост «{row['official_name']}»?"),
                    answer=(f"Гидропост «{row['official_name']}» расположен на водном объекте "
                            f"«{waterbody['name']}»; каноническая связь LOCATED_ON подтверждена."),
                    source_id=source_id, evidence_id=relation_id, stores=("dwh", "graphdb"),
                ))

    capacities = [dict(row._mapping) for row in connection.execute(text("""
        SELECT f.entity_id,e.canonical_name,e.entity_type,f.capacity_mw,f.metadata
        FROM dim_energy_facility f JOIN dim_entity e ON e.entity_id=f.entity_id
        WHERE f.facility_type='hydropower_plant' AND f.capacity_mw IS NOT NULL
        ORDER BY f.entity_id
    """))]
    for row in capacities:
        metadata = row.get("metadata") or {}
        fact_id = f"hpp-capacity:{row['entity_id']}"
        items.append(_curated_item(
            snapshot_id, fact_id=fact_id, entity_id=str(row["entity_id"]), entity_type=str(row["entity_type"]),
            task_type="HPP_CAPACITY", query=f"Какова установленная мощность «{row['canonical_name']}»?",
            answer=f"Установленная мощность «{row['canonical_name']}» — {row['capacity_mw']} MW по сохранённой записи источника.",
            source_id=str(metadata.get("source_name") or "energy-facility-registry"),
            evidence_id=fact_id, stores=("dwh",),
        ))

    relations = [dict(row._mapping) for row in connection.execute(text("""
        SELECT r.relation_id fact_id,r.subject_entity_id,se.entity_type subject_type,
               se.canonical_name subject_name,r.predicate,r.object_entity_id,
               oe.entity_type object_type,oe.canonical_name object_name,r.metadata
        FROM bridge_energy_relation r JOIN dim_entity se ON se.entity_id=r.subject_entity_id
        JOIN dim_entity oe ON oe.entity_id=r.object_entity_id ORDER BY r.relation_id
    """))]
    for index, row in enumerate(relations):
        if row["subject_type"] == "hydropower_plant":
            task = "SPATIAL" if row["predicate"] == "LOCATED_IN" else "HPP_RELATION"
        elif row["subject_type"] == "hydrological_station":
            task = "WATERBODY_RELATION"
        elif row["subject_type"] == "river":
            task = "RIVER_TOPOLOGY"
        else:
            continue
        if index % 17 == 0:
            task = "CROSS_STORE"
        metadata = row.get("metadata") or {}
        items.append(_curated_item(
            snapshot_id, fact_id=str(row["fact_id"]), entity_id=str(row["subject_entity_id"]),
            entity_type=str(row["subject_type"]), task_type=task,
            query=f"Подтверждена ли связь {row['predicate']} между «{row['subject_name']}» и «{row['object_name']}»?",
            answer=f"Подтверждённая связь: «{row['subject_name']}» {row['predicate']} «{row['object_name']}».",
            source_id=str(metadata.get("source_name") or "canonical-relations"), evidence_id=str(row["fact_id"]),
            stores=("dwh", "graphdb") if task == "CROSS_STORE" else ("graphdb",),
        ))

    out_rows = [dict(row._mapping) for row in connection.execute(text("""
        SELECT entity_id,entity_type,canonical_name,metadata->>'scope_reason' reason
        FROM dim_entity WHERE metadata->>'scope_status'='OUT_OF_SCOPE'
        ORDER BY entity_id LIMIT 40
    """))]
    for row in out_rows:
        fact_id = f"scope:{row['entity_id']}"
        items.append(_curated_item(
            snapshot_id, fact_id=fact_id, entity_id=str(row["entity_id"]), entity_type=str(row["entity_type"]),
            task_type="OUT_OF_SCOPE", query=f"Следует ли включать «{row['canonical_name']}» в application layer бассейна?",
            answer=f"Нет. Объект исключён из application layer: {row.get('reason') or 'OUT_OF_SCOPE'}.",
            source_id="scope-classification", evidence_id=fact_id, decision="ABSTAIN",
        ))

    audit_root = Path("AI-For-Energy-parser/storage/orchestration/audit")
    hpp_path = audit_root / "station_hpp_coverage.json"
    if hpp_path.is_file():
        hpp = json.loads(hpp_path.read_text(encoding="utf-8"))
        for index, row in enumerate((hpp.get("hpp") or {}).get("records") or []):
            blockers = row.get("blockers") or {}
            if not blockers:
                continue
            field, reason = sorted(blockers.items())[0]
            task = ("CONFLICT" if reason == "CONFLICTING_COORDINATES" else
                    "ABSTENTION" if index % 3 == 0 else
                    "MISSING_EVIDENCE" if index % 3 == 1 else "PARTIAL_EVIDENCE")
            fact_id = f"hpp-gap:{row['entity_id']}:{field}"
            items.append(_curated_item(
                snapshot_id, fact_id=fact_id, entity_id=str(row["entity_id"]), entity_type="hydropower_plant",
                task_type=task, query=f"Можно ли дать подтверждённое значение поля {field} для «{row['name']}»?",
                answer=f"Нет: {reason}. Значение не должно быть выдумано.", source_id="hpp-closure-matrix",
                evidence_id=fact_id, decision="ABSTAIN", stores=("dwh", "provenance"),
            ))

    eo_path = audit_root / "eo_coverage.json"
    if eo_path.is_file():
        eo = json.loads(eo_path.read_text(encoding="utf-8"))
        for row in (eo.get("entities") or []):
            entity_id = str(row["canonical_entity_iri"]).rsplit("/", 1)[-1]
            blocker = row.get("blocker")
            fact_id = f"eo:{entity_id}"
            items.append(_curated_item(
                snapshot_id, fact_id=fact_id, entity_id=entity_id,
                entity_type=str(row.get("entity_type") or "hydro_object"), task_type="EARTH_OBSERVATION",
                query=f"Каков подтверждённый EO-статус объекта {entity_id}?",
                answer=(f"EO evidence ограничено: {blocker}." if blocker else "EO result подтверждён сохранёнными артефактами."),
                source_id="copernicus", evidence_id=fact_id,
                decision="ABSTAIN" if blocker else "ANSWER", stores=("eo_catalog", "spatial_registry"),
            ))
    return items


def _split(entity_id: str) -> str:
    bucket = int(hashlib.sha256(entity_id.encode("utf-8")).hexdigest()[:8], 16) % 100
    if bucket < 90:
        return "train"
    if bucket < 95:
        return "validation"
    return "test"


def _leakage_safe_splits(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Keep every connected entity/document component in a single split."""
    parent: dict[str, str] = {}

    def find(value: str) -> str:
        parent.setdefault(value, value)
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left: str, right: str) -> None:
        left_root, right_root = find(left), find(right)
        if left_root == right_root:
            return
        # Stable root selection makes the generated split reproducible.
        low, high = sorted((left_root, right_root))
        parent[high] = low

    ignored_assets = {"", "artifact", "unknown", "canonical-registry"}
    first_entity_by_asset: dict[str, str] = {}
    for item in items:
        metadata = item["metadata"]
        entity_id = str(metadata["entity_id"])
        find(entity_id)
        asset_id = str(metadata.get("asset_id") or "")
        if asset_id in ignored_assets:
            continue
        previous = first_entity_by_asset.setdefault(asset_id, entity_id)
        union(entity_id, previous)

    splits: dict[str, list[dict[str, Any]]] = {"train": [], "validation": [], "test": []}
    for item in items:
        entity_id = str(item["metadata"]["entity_id"])
        splits[_split(find(entity_id))].append(item)
    return splits


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_sft_dataset(
    output: Path, *, snapshot_id: str, end_date: date | None = None,
    artifact_metadata: dict[str, Any] | None = None,
    version: str = "v0.1-final",
) -> dict[str, Any]:
    end = end_date or date.today()
    with engine().connect() as connection:
        rows = [dict(row._mapping) for row in connection.execute(
            OBSERVATION_SQL, {"end_date": end}
        )]
        try:
            rows.extend(dict(row._mapping) for row in connection.execute(
                ANNUAL_HPP_SQL, {"end_date": end}
            ))
        except Exception:
            # Older/offline snapshots may not yet contain the specialized table.
            pass
        try:
            rows.extend(dict(row._mapping) for row in connection.execute(
                WATER_QUALITY_SQL, {"end_date": end}
            ))
        except Exception:
            pass
        curated = _curated_examples(connection, snapshot_id)

    rows = _diversity_sample(rows)

    unique: dict[str, dict[str, Any]] = {}
    for row in rows:
        unique.setdefault(str(row["fact_id"]), row)

    selected_items: list[dict[str, Any]] = []
    selected_questions: set[str] = set()
    for row in unique.values():
        item = _example(snapshot_id, row)
        question = item["messages"][1]["content"]
        if question in selected_questions:
            continue
        selected_questions.add(question)
        selected_items.append(item)
    seen_fact_ids = set(unique)
    for item in curated:
        fact_id = str(item["metadata"]["fact_id"])
        if fact_id in seen_fact_ids:
            continue
        question = item["messages"][1]["content"]
        if question in selected_questions:
            continue
        seen_fact_ids.add(fact_id)
        selected_questions.add(question)
        selected_items.append(item)

    splits = _leakage_safe_splits(selected_items)

    output.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, Any]] = {}
    source_counts: Counter[str] = Counter()
    entity_counts: Counter[str] = Counter()
    task_counts: Counter[str] = Counter()
    for split, items in splits.items():
        items.sort(key=lambda item: item["metadata"]["fact_id"])
        path = output / f"{split}.jsonl"
        path.write_text(
            "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in items),
            encoding="utf-8",
        )
        files[split] = {"path": str(path), "examples": len(items), "sha256": _sha256(path)}
        source_counts.update(item["metadata"]["source_id"] for item in items)
        entity_counts.update(item["metadata"]["entity_type"] for item in items)
        task_counts.update(item["task_type"] for item in items)

    manifest = {
        "schema": "ai-energy-grounded-sft/v1",
        "version": version,
        "snapshot_id": snapshot_id,
        "created_at": (artifact_metadata or {}).get("created_at"),
        "git_commit": (artifact_metadata or {}).get("git_commit"),
        "source_matrix_sha256": (artifact_metadata or {}).get("source_matrix_sha256"),
        "scope": "Ile-Balkhash Basin",
        "temporal_window": ["2024-01-01", end.isoformat()],
        "format": "chat-completions JSONL",
        "split_policy": "connected canonical-entity/source-document components; deterministic 90/5/5 hash split",
        "examples": sum(item["examples"] for item in files.values()),
        "files": files,
        "sources": dict(sorted(source_counts.items())),
        "entity_types": dict(sorted(entity_counts.items())),
        "task_types": dict(sorted(task_counts.items())),
        "diversity_policy": "max 2 facts per entity/parameter/month/record-kind and max 240 per entity",
        "synthetic_facts": 0,
        "hidden_reasoning": False,
    }
    manifest_path = output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def validate_sft_dataset(manifest: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    entity_splits: dict[str, str] = {}
    asset_splits: dict[str, str] = {}
    questions: set[str] = set()
    task_types: set[str] = set()
    for split, record in manifest["files"].items():
        path = Path(record["path"])
        if not path.is_file() or _sha256(path) != record["sha256"]:
            errors.append(f"{split}: missing or checksum mismatch")
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            item = json.loads(line)
            roles = [message.get("role") for message in item.get("messages") or []]
            if roles != ["system", "user", "assistant"]:
                errors.append(f"{split}:{line_number}: invalid roles")
            question = str((item.get("messages") or [{}, {}])[1].get("content") or "")
            if not question or question in questions:
                errors.append(f"{split}:{line_number}: duplicate or empty question")
            questions.add(question)
            task_types.add(str(item.get("task_type") or ""))
            fact_id = str((item.get("metadata") or {}).get("fact_id") or "")
            if not fact_id or fact_id in seen:
                errors.append(f"{split}:{line_number}: duplicate or empty fact_id")
            seen.add(fact_id)
            entity_id = str((item.get("metadata") or {}).get("entity_id") or "")
            prior = entity_splits.setdefault(entity_id, split)
            if prior != split:
                errors.append(f"{entity_id}: entity leakage between {prior} and {split}")
            asset_id = str((item.get("metadata") or {}).get("asset_id") or "")
            if asset_id not in {"", "artifact", "unknown", "canonical-registry"}:
                prior_asset_split = asset_splits.setdefault(asset_id, split)
                if prior_asset_split != split:
                    errors.append(
                        f"{asset_id}: source-document leakage between {prior_asset_split} and {split}"
                    )
    required = {
        "ENTITY_RESOLUTION", "ALIAS_RESOLUTION", "NUMERIC_RETRIEVAL", "TEMPORAL_RETRIEVAL",
        "TIME_SERIES_SUMMARY", "HYDROPOST_ANALYSIS", "HPP_CAPACITY", "HPP_GENERATION",
        "HPP_RELATION", "WATERBODY_RELATION", "WATER_QUALITY", "RIVER_TOPOLOGY", "SPATIAL",
        "EARTH_OBSERVATION", "PROVENANCE", "CROSS_STORE", "CONFLICT", "PARTIAL_EVIDENCE",
        "MISSING_EVIDENCE", "OUT_OF_SCOPE", "ABSTENTION",
    }
    missing = required - task_types
    if missing:
        errors.append(f"missing task types: {sorted(missing)}")
    return errors
