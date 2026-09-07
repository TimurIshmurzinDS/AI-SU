from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from src.canonical.relations import CanonicalRelation
from src.semantics.human_hydro import (
    select_human_semantic_entity_ids,
)
from src.semantics.ids import relation_id
from src.semantics.predicates import (
    FOR_PARAMETER,
    HAS_OBSERVATION_SUMMARY,
)


PARAMETER_LABELS = {
    "normal_level": "Нормальный подпорный уровень",
    "normal_volume": "Нормальный объём",
    "actual_level": "Фактический уровень",
    "actual_volume": "Фактический объём",
    "inflow": "Приток",
    "release": "Сброс",
    "water_level": "Уровень воды",
    "water_level_change": "Изменение уровня воды",
    "discharge": "Расход воды",
    "hydropower_generation": "Выработка гидроэнергии",
    "installed_generation_capacity": "Установленная мощность",
    "available_generation_capacity": "Располагаемая мощность",
}


def _parameter_label(
    parameter: str,
) -> str:
    return PARAMETER_LABELS.get(
        parameter,
        parameter.replace("_", " ").strip(),
    )


def _load_unique_facts(
    root: Path,
) -> list[dict]:
    rows = []
    seen = set()

    if not root.exists():
        return rows

    for path in sorted(
        root.glob(
            "*/canonical_facts.jsonl"
        )
    ):
        for raw_line in path.read_text(
            encoding="utf-8",
        ).splitlines():
            raw_line = raw_line.strip()

            if not raw_line:
                continue

            try:
                row = json.loads(
                    raw_line
                )
            except json.JSONDecodeError:
                continue

            identity = (
                row.get("canonical_fact_id")
                or row.get("fact_key")
            )

            if not identity:
                identity = (
                    str(row.get("entity_id")),
                    str(row.get("domain")),
                    str(row.get("parameter")),
                    str(row.get("observation_date")),
                    str(row.get("value")),
                    str(row.get("unit")),
                )

            if identity in seen:
                continue

            seen.add(identity)
            rows.append(row)

    return rows


def build_observation_summaries(
    *,
    registry,
    relations: dict[str, CanonicalRelation],
    canonical_assets_root: str | Path = (
        "storage/canonical/assets"
    ),
) -> dict:
    human_ids = (
        select_human_semantic_entity_ids(
            registry.all()
        )
    )

    entities = {
        entity.entity_id: entity
        for entity in registry.all()
    }

    groups = defaultdict(
        lambda: {
            "count": 0,
            "dates": [],
            "units": Counter(),
        }
    )

    for row in _load_unique_facts(
        Path(canonical_assets_root)
    ):
        entity_id = str(
            row.get("entity_id")
            or ""
        ).strip()

        if entity_id not in human_ids:
            continue

        domain = str(
            row.get("domain")
            or ""
        ).strip()

        parameter = str(
            row.get("parameter")
            or ""
        ).strip()

        if not parameter:
            continue

        key = (
            entity_id,
            domain,
            parameter,
        )

        group = groups[key]
        group["count"] += 1

        observed = str(
            row.get("observation_date")
            or ""
        ).strip()

        if observed:
            group["dates"].append(
                observed
            )

        unit = str(
            row.get("unit")
            or ""
        ).strip()

        if unit:
            group["units"][unit] += 1

    summary_entities_created = 0
    parameter_entities_created = 0
    relations_created = 0

    for (
        entity_id,
        domain,
        parameter,
    ), group in sorted(
        groups.items()
    ):
        subject = entities.get(
            entity_id
        )

        if subject is None:
            continue

        label = _parameter_label(
            parameter
        )

        parameter_entity, created = (
            registry.get_or_create(
                raw_name=label,
                identity_name=label,
                entity_type="parameter",
                region=None,
                asset_id=(
                    "semantic-summary:"
                    + domain
                    + ":"
                    + parameter
                ),
                source_name=(
                    "canonical-facts"
                ),
                evidence_ids=[],
                metadata_updates={
                    "semantic_origin":
                        "canonical_fact_summary",
                    "parameter_code":
                        parameter,
                    "domain":
                        domain,
                },
            )
        )

        if created:
            parameter_entities_created += 1

        if (
            parameter
            not in parameter_entity.aliases
            and parameter
            != parameter_entity.canonical_name
        ):
            parameter_entity.aliases.append(
                parameter
            )

        dates = sorted(
            set(
                group["dates"]
            )
        )

        unit = ""
        if group["units"]:
            unit = (
                group["units"]
                .most_common(1)[0][0]
            )

        summary_name = (
            f"{label} — "
            f"{subject.canonical_name}"
        )

        summary_entity, created = (
            registry.get_or_create(
                raw_name=summary_name,
                identity_name=summary_name,
                entity_type=(
                    "observation_summary"
                ),
                region=None,
                asset_id=(
                    "semantic-summary:"
                    + entity_id
                    + ":"
                    + domain
                    + ":"
                    + parameter
                ),
                source_name=(
                    "canonical-facts"
                ),
                evidence_ids=[],
                metadata_updates={
                    "semantic_origin":
                        "canonical_fact_summary",
                    "summary_for_entity_id":
                        entity_id,
                    "domain":
                        domain,
                    "parameter_code":
                        parameter,
                    "unit":
                        unit,
                    "observation_count":
                        int(group["count"]),
                    "first_observation_date":
                        (
                            dates[0]
                            if dates
                            else None
                        ),
                    "last_observation_date":
                        (
                            dates[-1]
                            if dates
                            else None
                        ),
                },
            )
        )

        if created:
            summary_entities_created += 1

        rid = relation_id(
            subject_entity_id=entity_id,
            predicate=HAS_OBSERVATION_SUMMARY,
            object_entity_id=(
                summary_entity.entity_id
            ),
        )

        if rid not in relations:
            relations[rid] = CanonicalRelation(
                relation_id=rid,
                subject_entity_id=entity_id,
                predicate=(
                    HAS_OBSERVATION_SUMMARY
                ),
                object_entity_id=(
                    summary_entity.entity_id
                ),
                status="ACTIVE",
                metadata={
                    "semantic_family":
                        "observation_summary",
                    "semantic_origin":
                        "canonical_fact_summary",
                },
            )
            relations_created += 1

        rid = relation_id(
            subject_entity_id=(
                summary_entity.entity_id
            ),
            predicate=FOR_PARAMETER,
            object_entity_id=(
                parameter_entity.entity_id
            ),
        )

        if rid not in relations:
            relations[rid] = CanonicalRelation(
                relation_id=rid,
                subject_entity_id=(
                    summary_entity.entity_id
                ),
                predicate=FOR_PARAMETER,
                object_entity_id=(
                    parameter_entity.entity_id
                ),
                status="ACTIVE",
                metadata={
                    "semantic_family":
                        "observation_summary",
                    "semantic_origin":
                        "canonical_fact_summary",
                },
            )
            relations_created += 1

    return {
        "summary_groups":
            len(groups),
        "summary_entities_created":
            summary_entities_created,
        "parameter_entities_created":
            parameter_entities_created,
        "summary_relations_created":
            relations_created,
    }
