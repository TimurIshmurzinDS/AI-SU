from __future__ import annotations

import json
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from src.canonical.entity_registry import (
    EntityRegistry,
)
from src.semantics.store import SemanticStore
from src.scope.hydro_scope import (
    HYDRO_ENTITY_TYPES,
    TARGET_FULL_REGIONS,
    TARGET_JAMBYL_DISTRICTS,
    TARGET_PARTIAL_REGION,
    entity_is_in_geographic_scope,
    is_target_region_name,
)


BROAD_POWER_TYPES = {
    "solar_power_plant",
    "wind_power_plant",
    "coal_power_plant",
    "oil_gas_power_plant",
    "nuclear_power_plant",
}

DIRECT_HPP_PREDICATES = {
    "LOCATED_IN",
    "LOCATED_AT",
    "LOCATED_ON",
    "USES_RESERVOIR",
    "OWNED_BY",
    "OPERATED_BY",
}

HYDROLOGICAL_MEMBERSHIP_PREDICATES = {
    "FLOWS_INTO",
    "TRIBUTARY_OF",
    "DRAINS_TO",
    "LOCATED_ON",
    "USES_RESERVOIR",
    "OBSERVES",
}

CURATED_SCOPE_SOURCES = {
    "ili-balkhash-hydrography-v14.5q",
    "hydroposts-ibb",
    # The importer has already applied its deterministic Almaty/Jetisu plus
    # selected Jambyl-district filter before creating these entities.
    "kz-renewable-registry-hydro",
}

WATER_EXPANSION_PREDICATES = {
    "LOCATED_IN",
    "LOCATED_ON",
    "HAS_OBSERVATION_SUMMARY",
}

SUMMARY_EXPANSION_PREDICATES = {
    "FOR_PARAMETER",
}


def _is_datainfoparse_entity(entity) -> bool:
    metadata = entity.metadata or {}
    source_name = str(
        metadata.get("source_name")
        or ""
    ).casefold()
    origin = str(
        metadata.get("semantic_origin")
        or ""
    ).casefold()

    return (
        source_name.startswith(
            "datainfoparse-"
        )
        or origin.startswith(
            "datainfoparse_"
        )
    )


def _has_explicit_scope_evidence(entity) -> bool:
    """Return true only for deterministic, source-backed basin membership."""

    metadata = entity.metadata or {}
    source_values = {
        str(metadata.get("source_name") or "").casefold(),
        str(metadata.get("source_type") or "").casefold(),
    }
    explicit_scope = " ".join(
        str(metadata.get(key) or "")
        for key in ("scope", "source_bundle")
    ).casefold()

    scope_status = str(metadata.get("scope_status") or "").upper()
    if scope_status == "OUT_OF_SCOPE" or metadata.get("reference_layer_only"):
        return False

    return bool(
        source_values & CURATED_SCOPE_SOURCES
        or "ili-balkhash" in explicit_scope
        or "hydroposts_ibb" in explicit_scope
    )


def _relation_index(relations):
    outgoing = defaultdict(list)
    incoming = defaultdict(list)

    for relation in relations:
        outgoing[
            relation.subject_entity_id
        ].append(relation)
        incoming[
            relation.object_entity_id
        ].append(relation)

    return outgoing, incoming


def _region_names_by_entity(
    entities: dict,
    relations: list,
) -> dict[str, set[str]]:
    output = defaultdict(set)

    for relation in relations:
        if relation.predicate != "LOCATED_IN":
            continue

        target = entities.get(
            relation.object_entity_id
        )

        if (
            target is not None
            and target.entity_type == "region"
        ):
            output[
                relation.subject_entity_id
            ].add(
                target.canonical_name
            )

    return output


def compute_visible_entity_ids(
    entities: dict,
    relations: list,
) -> set[str]:
    """
    Compute the human Ili-Balkhash Kazakhstan subgraph.

    Important: this is NOT a generic BFS. Country and shared organizations are
    deliberately not used as bridges, otherwise Kazakhstan -> all regions and
    Samruk-Energo -> all HPPs would re-expand the graph outside the basin.
    """
    outgoing, incoming = _relation_index(
        relations
    )
    region_names = _region_names_by_entity(
        entities,
        relations,
    )

    visible: set[str] = set()

    # Country node is a terminal parent, never an expansion bridge.
    for entity_id, entity in entities.items():
        if (
            entity.entity_type == "country"
            and entity.canonical_name.casefold()
            in {
                "kazakhstan",
                "қазақстан",
                "казахстан",
            }
        ):
            visible.add(entity_id)

    # Curated hydrography and the IBB hydropost bundle explicitly identify
    # their records as belonging to this working domain.  Administrative
    # region membership by itself is deliberately not accepted as evidence.
    for entity_id, entity in entities.items():
        if _has_explicit_scope_evidence(entity):
            visible.add(entity_id)

    explicit_water_ids = {
        entity_id
        for entity_id in visible
        if entities[entity_id].entity_type
        in {
            "river",
            "lake",
            "reservoir",
            "hydrological_station",
        }
    }

    target_hpps = {
        entity_id
        for entity_id, entity in entities.items()
        if entity.entity_type == "hydropower_plant"
        and _has_explicit_scope_evidence(entity)
    }

    for entity_id, entity in entities.items():
        if entity.entity_type != "hydropower_plant":
            continue

        has_topology_evidence = any(
            relation.predicate
            in HYDROLOGICAL_MEMBERSHIP_PREDICATES
            and relation.object_entity_id
            in explicit_water_ids
            for relation in outgoing.get(entity_id, [])
        )

        if has_topology_evidence:
            target_hpps.add(entity_id)
            visible.add(entity_id)

    # Direct semantic neighborhood of target HPPs only.
    for hpp_id in sorted(target_hpps):
        for relation in outgoing.get(
            hpp_id,
            [],
        ):
            if relation.predicate not in DIRECT_HPP_PREDICATES:
                continue

            target = entities.get(
                relation.object_entity_id
            )

            if target is None:
                continue

            if target.entity_type not in {
                "river",
                "lake",
                "reservoir",
                "settlement",
                "region",
                "country",
                "organization",
            }:
                continue

            # Never bring an unrelated region through a stale relation.
            if (
                target.entity_type == "region"
                and not is_target_region_name(
                    target.canonical_name
                )
            ):
                continue

            visible.add(target.entity_id)

    # If a scoped HPP/station/water object points into Jambyl, expose the Jambyl
    # region node itself. We do not expose Jambyl merely because it exists.
    has_scoped_jambyl = False

    for entity_id in list(visible):
        if TARGET_PARTIAL_REGION in region_names.get(
            entity_id,
            set(),
        ):
            has_scoped_jambyl = True
            break

    if has_scoped_jambyl:
        for entity_id, entity in entities.items():
            if (
                entity.entity_type == "region"
                and entity.canonical_name
                == TARGET_PARTIAL_REGION
            ):
                visible.add(entity_id)

    # Expand water topology and summaries without crossing arbitrary shared
    # organizations/country nodes.
    changed = True

    while changed:
        changed = False

        for entity_id in list(visible):
            entity = entities.get(entity_id)

            if entity is None:
                continue

            if entity.entity_type in {
                "river",
                "lake",
                "reservoir",
                "hydrological_station",
                "settlement",
            }:
                allowed = (
                    WATER_EXPANSION_PREDICATES
                    | {"OBSERVES"}
                )
            elif entity.entity_type == "observation_summary":
                allowed = SUMMARY_EXPANSION_PREDICATES
            else:
                allowed = set()

            for relation in outgoing.get(
                entity_id,
                [],
            ):
                if relation.predicate not in allowed:
                    continue

                target = entities.get(
                    relation.object_entity_id
                )

                if target is None:
                    continue

                if (
                    target.entity_type == "region"
                    and not is_target_region_name(
                        target.canonical_name
                    )
                ):
                    continue

                if target.entity_id not in visible:
                    visible.add(target.entity_id)
                    changed = True

            # Incoming station -> OBSERVES -> visible waterbody.
            if entity.entity_type in {
                "river",
                "lake",
                "reservoir",
            }:
                for relation in incoming.get(
                    entity_id,
                    [],
                ):
                    if relation.predicate != "OBSERVES":
                        continue

                    station = entities.get(
                        relation.subject_entity_id
                    )

                    if (
                        station is None
                        or station.entity_type
                        != "hydrological_station"
                    ):
                        continue

                    if _has_explicit_scope_evidence(station):
                        if station.entity_id not in visible:
                            visible.add(
                                station.entity_id
                            )
                            changed = True

    # Observation summaries hanging from visible water bodies.
    for entity_id in list(visible):
        entity = entities.get(entity_id)

        if (
            entity is None
            or entity.entity_type not in {
                "river",
                "lake",
                "reservoir",
                "hydrological_station",
            }
        ):
            continue

        for relation in outgoing.get(
            entity_id,
            [],
        ):
            if relation.predicate != "HAS_OBSERVATION_SUMMARY":
                continue

            summary = entities.get(
                relation.object_entity_id
            )

            if (
                summary is not None
                and summary.entity_type
                == "observation_summary"
            ):
                visible.add(summary.entity_id)

                for subrel in outgoing.get(
                    summary.entity_id,
                    [],
                ):
                    if subrel.predicate == "FOR_PARAMETER":
                        parameter = entities.get(
                            subrel.object_entity_id
                        )
                        if (
                            parameter is not None
                            and parameter.entity_type
                            == "parameter"
                        ):
                            visible.add(
                                parameter.entity_id
                            )

    # Reference catalog features may be reached through canonical match or
    # topology relations.  They remain useful canonical/GIS evidence, but the
    # application bridge is an evidence-facing projection and must never
    # absorb entities explicitly marked as reference-only.
    return {
        entity_id
        for entity_id in visible
        if not (entities[entity_id].metadata or {}).get("reference_layer_only")
    }


def _backup_scope_state(
    backup_root: str | Path | None = None,
) -> Path:
    parser_root = Path(__file__).resolve().parents[2]
    workspace_root = parser_root.parent
    timestamp = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%SZ"
    )
    destination = Path(backup_root) if backup_root else (
        workspace_root
        / ".cleanup-backups"
        / f"{timestamp}-ile-balkhash-scope"
    )
    destination.mkdir(parents=True, exist_ok=False)

    sources = {
        "entities.jsonl": parser_root / "storage/canonical/entities.jsonl",
        "relations.jsonl": parser_root / "storage/canonical/semantic/relations.jsonl",
        "assertions.jsonl": parser_root / "storage/canonical/semantic/assertions.jsonl",
        "semantic-manifest.json": parser_root / "storage/canonical/semantic/manifest.json",
        "graph-export-manifest.json": parser_root / "storage/graph/export/manifest.json",
    }
    copied: list[str] = []
    for target_name, source in sources.items():
        if not source.exists():
            continue
        shutil.copy2(source, destination / target_name)
        copied.append(target_name)

    (destination / "backup-manifest.json").write_text(
        json.dumps(
            {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "purpose": "Ile-Balkhash canonical scope cleanup",
                "files": copied,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return destination


def reviewed_connected_entity_ids() -> set[str]:
    """Read verified membership before changing registry visibility.

    Failure to read the database is fatal: an outage must never hide reviewed
    entities. The import is local because the legacy prune module uses this
    cleanup module to compute its original Kazakhstan membership.
    """
    from src.dwh.db import connect
    from src.scope.hydro_dwh_prune import protected_projection_ids

    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        return protected_projection_ids(cursor, set())


def cleanup_scope(
    *,
    apply: bool = False,
    backup_root: str | Path | None = None,
) -> dict:
    registry = EntityRegistry()
    store = SemanticStore()

    entities = {
        entity.entity_id: entity
        for entity in registry.all()
    }

    relations = store.load_relations()
    assertions = store.load_assertions()

    legacy_visible = compute_visible_entity_ids(
        entities,
        relations,
    )
    reviewed_visible = reviewed_connected_entity_ids() & set(entities)
    visible = legacy_visible | reviewed_visible

    remove_ids = set()

    for entity_id, entity in entities.items():
        if entity_id in visible:
            continue
        if entity.entity_type in (
            HYDRO_ENTITY_TYPES
            | BROAD_POWER_TYPES
            | {"energy_unit"}
        ):
            remove_ids.add(entity_id)

    # Canonical relations and assertions are provenance-bearing history.  They
    # stay intact; application-facing graph projection is controlled by the
    # reversible human_graph_hidden marker on each endpoint.
    kept_relations = relations
    kept_assertions = assertions

    backup_path = None
    if apply:
        backup_path = _backup_scope_state(backup_root)
        for entity_id, entity in registry.entities.items():
            if entity_id in visible:
                entity.metadata.pop("human_graph_hidden", None)
                entity.metadata["scope_status"] = "IN_SCOPE"
            else:
                entity.metadata["human_graph_hidden"] = True
                entity.metadata["scope_status"] = "OUT_OF_SCOPE"
        registry._rebuild_lookup()
        registry.save()

    visible_after = {
        entity_id
        for entity_id
        in visible
        if entity_id not in remove_ids
    }

    before_types = Counter(
        entity.entity_type for entity in entities.values()
    )
    after_types = Counter(
        entity.entity_type
        for entity_id, entity in entities.items()
        if entity_id not in remove_ids
    )
    removed_types = before_types - after_types
    result = {
        "legacy_visible_entity_ids": sorted(legacy_visible),
        "reviewed_connected_visible_entities": len(reviewed_visible),
        "visible_entity_ids":
            sorted(visible_after),
        "visible_entities":
            len(visible_after),
        "mode": "APPLY" if apply else "DRY_RUN",
        "backup_path": str(backup_path) if backup_path else None,
        "entities_before": len(entities),
        "entities_after": len(entities),
        "removed_entities":
            0,
        "excluded_entities":
            len(remove_ids),
        "relations_before":
            len(relations),
        "relations_after":
            len(kept_relations),
        "assertions_before":
            len(assertions),
        "assertions_after":
            len(kept_assertions),
        "entity_types_before": dict(sorted(before_types.items())),
        "entity_types_after": dict(sorted(before_types.items())),
        "entity_types_excluded": dict(sorted(removed_types.items())),
        "removed_examples": sorted(
            entities[entity_id].canonical_name
            for entity_id in remove_ids
        )[:100],
    }
    if backup_path:
        (backup_path / "cleanup-report.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return result


if __name__ == "__main__":
    result = cleanup_scope()
    for key, value in result.items():
        if key == "visible_entity_ids":
            continue
        print(f"{key}: {value}")
