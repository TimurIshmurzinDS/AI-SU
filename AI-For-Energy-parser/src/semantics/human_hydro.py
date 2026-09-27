from __future__ import annotations

import re
from collections.abc import Iterable

from src.canonical.relations import CanonicalRelation
from src.semantics.ids import relation_id
from src.semantics.predicates import (
    LOCATED_IN,
    USES_RESERVOIR,
)


SPACE_RE = re.compile(r"\s+")
LEADING_GARBAGE_RE = re.compile(
    r"^(?:[\d\W_]+|[A-Za-zА-Яа-яӘәҒғҚқҢңӨөҰұҮүҺһІі]{1,2}\s+)"
)

FOREIGN_MARKERS = (
    "россия",
    "ресей",
    "узбекистан",
    "өзбекстан",
    "таджикистан",
    "тәжікстан",
    "кыргызстан",
    "қырғызстан",
    "китай",
    "қытай",
    "europe",
    "global hydropower",
)

NON_HUMAN_ENTITY_TYPES = {
    "dataset",
    # GEM unit rows are technical children of a canonical facility and carry
    # source IDs in their names.  Keep them in Canonical/DWH, but do not draw
    # them as duplicate HPP instances in the human knowledge graph.
    "energy_unit",
    "global_hydropower_sector",
}

HPP_RESERVOIR_ALIASES = {
    "Бухтарминский ГЭК": {
        "Бухтарминское водохранилище",
        "Бұқтырма су қоймасы",
    },
    "Шульбинская ГЭС": {
        "Шульбинское водохранилище",
        "Шүлбі су қоймасы",
    },
}


def normalize_name(value: str | None) -> str:
    return SPACE_RE.sub(
        " ",
        str(value or "").strip(),
    ).casefold()


def _all_names(entity) -> set[str]:
    values = {
        normalize_name(
            getattr(entity, "canonical_name", "")
        )
    }
    for alias in getattr(entity, "aliases", []) or []:
        values.add(
            normalize_name(alias)
        )
    return {
        value
        for value in values
        if value
    }


def _has_foreign_marker(entity) -> bool:
    haystack = " | ".join(
        sorted(_all_names(entity))
    )
    return any(
        marker in haystack
        for marker in FOREIGN_MARKERS
    )


def _looks_like_ocr_garbage(name: str) -> bool:
    text = SPACE_RE.sub(
        " ",
        str(name or "").strip(),
    )

    if not text:
        return True

    if text[0].islower():
        return True

    if LEADING_GARBAGE_RE.match(text):
        return True

    lowered = text.casefold()

    bad_fragments = (
        "сохраняется превышение",
        "өткен тәулікте",
    )

    return any(
        fragment in lowered
        for fragment in bad_fragments
    )


def is_human_semantic_entity(entity) -> bool:
    metadata = (
        getattr(entity, "metadata", {})
        or {}
    )

    if metadata.get("human_graph_hidden"):
        return False

    entity_type = str(
        getattr(entity, "entity_type", "")
        or ""
    ).strip()

    if entity_type in NON_HUMAN_ENTITY_TYPES:
        return False

    is_registry_station = (
        entity_type == "hydrological_station"
        and metadata.get("post_code") is not None
        and str(metadata.get("source_type") or metadata.get("source_name") or "").casefold()
        in {"curated_hydropost_registry", "hydroposts-ibb"}
    )

    if _has_foreign_marker(entity):
        return False

    name = str(
        getattr(entity, "canonical_name", "")
        or ""
    ).strip()

    if _looks_like_ocr_garbage(name) and not is_registry_station:
        return False

    if (
        entity_type == "hydrological_station"
        and " - " not in name
    ):
        metadata = (
            getattr(entity, "metadata", {})
            or {}
        )
        if (
            metadata.get("semantic_origin")
            != "decomposed_from_station_name"
            and not is_registry_station
        ):
            return False

    return True


def build_hpp_reservoir_relations(
    *,
    entities: Iterable,
    relations: dict[str, CanonicalRelation],
) -> int:
    entities = list(entities)

    by_type: dict[str, list] = {}
    for entity in entities:
        by_type.setdefault(
            str(
                getattr(
                    entity,
                    "entity_type",
                    "",
                )
            ),
            [],
        ).append(entity)

    reservoirs = by_type.get(
        "reservoir",
        [],
    )

    created = 0

    for plant in by_type.get(
        "hydropower_plant",
        [],
    ):
        wanted = HPP_RESERVOIR_ALIASES.get(
            str(
                getattr(
                    plant,
                    "canonical_name",
                    "",
                )
            )
        )

        if not wanted:
            continue

        wanted_normalized = {
            normalize_name(value)
            for value in wanted
        }

        matches = [
            reservoir
            for reservoir in reservoirs
            if (
                _all_names(reservoir)
                & wanted_normalized
            )
            and is_human_semantic_entity(
                reservoir
            )
        ]

        matches.sort(
            key=lambda entity: (
                -len(
                    getattr(
                        entity,
                        "aliases",
                        [],
                    )
                    or []
                ),
                str(
                    getattr(
                        entity,
                        "canonical_name",
                        "",
                    )
                ),
            )
        )

        if not matches:
            continue

        reservoir = matches[0]

        rid = relation_id(
            subject_entity_id=plant.entity_id,
            predicate=USES_RESERVOIR,
            object_entity_id=reservoir.entity_id,
        )

        if rid in relations:
            continue

        relations[rid] = CanonicalRelation(
            relation_id=rid,
            subject_entity_id=plant.entity_id,
            predicate=USES_RESERVOIR,
            object_entity_id=reservoir.entity_id,
            status="ACTIVE",
            metadata={
                "semantic_family":
                    "human_hydropower_topology",
                "semantic_origin":
                    "canonical_name_alias_match",
                "evidence_policy":
                    "existing_canonical_names_and_aliases_only",
            },
        )
        created += 1

    return created


KNOWN_OCR_NAME_VARIANTS = {
    "каншагайское водохранилище",
    "капшагайекое водохранилище",
}


def select_human_semantic_entity_ids(
    entities: Iterable,
) -> set[str]:
    entities = list(entities)

    eligible = []
    for entity in entities:
        metadata = getattr(entity, "metadata", {}) or {}
        official_water_object = (
            getattr(entity, "entity_type", None) in {"river", "lake", "reservoir"}
            and metadata.get("scope_status") == "IN_SCOPE"
            and metadata.get("semantic_origin") == "hydropost_registry_water_object"
            and metadata.get("water_object_code") is not None
        )
        if is_human_semantic_entity(entity) or official_water_object:
            eligible.append(entity)

    alias_owners: dict[tuple[str, str], object] = {}

    for entity in eligible:
        entity_type = str(
            getattr(entity, "entity_type", "")
            or ""
        )

        aliases = (
            getattr(entity, "aliases", [])
            or []
        )

        if not aliases:
            continue

        for alias in aliases:
            key = (
                entity_type,
                normalize_name(alias),
            )

            current = alias_owners.get(key)

            if current is None:
                alias_owners[key] = entity
                continue

            current_aliases = (
                getattr(
                    current,
                    "aliases",
                    [],
                )
                or []
            )

            if len(aliases) > len(current_aliases):
                alias_owners[key] = entity

    selected: set[str] = set()

    for entity in eligible:
        entity_id = str(
            getattr(entity, "entity_id", "")
            or ""
        )

        entity_type = str(
            getattr(entity, "entity_type", "")
            or ""
        )

        canonical_name = normalize_name(
            getattr(
                entity,
                "canonical_name",
                "",
            )
        )

        # A hydrological post code is an authoritative source identity.
        # Multiple official lake/river posts legitimately share the same
        # water-object alias and must not be collapsed by display-name dedup.
        metadata = getattr(entity, "metadata", {}) or {}
        if entity_type == "hydrological_station" and metadata.get("post_code") is not None:
            if entity_id:
                selected.add(entity_id)
            continue

        # An official basin hydropost registry water-object code is an
        # authoritative identity, just like a station post code.  Do not hide
        # such application objects merely because another reference source
        # contributes the same display alias.
        if (
            entity_type in {"river", "lake", "reservoir"}
            and metadata.get("scope_status") == "IN_SCOPE"
            and metadata.get("semantic_origin") == "hydropost_registry_water_object"
            and metadata.get("water_object_code") is not None
        ):
            if entity_id:
                selected.add(entity_id)
            continue

        if (
            entity_type == "reservoir"
            and canonical_name
            in KNOWN_OCR_NAME_VARIANTS
        ):
            continue

        owner = alias_owners.get(
            (
                entity_type,
                canonical_name,
            )
        )

        if (
            owner is not None
            and getattr(
                owner,
                "entity_id",
                None,
            )
            != entity_id
        ):
            continue

        if entity_id:
            selected.add(entity_id)

    return selected


def _location_type_and_name(
    region: str | None,
) -> tuple[str, str] | None:
    value = SPACE_RE.sub(
        " ",
        str(region or "").strip(),
    )

    if not value:
        return None

    if value.casefold() == "unknown":
        return None

    if value.casefold() == "kazakhstan":
        return (
            "country",
            "Kazakhstan",
        )

    return (
        "region",
        value,
    )


def build_location_relations(
    *,
    registry,
    relations: dict[str, CanonicalRelation],
) -> int:
    created_relations = 0

    subjects = list(
        registry.all()
    )

    for subject in subjects:
        if not is_human_semantic_entity(subject):
            continue

        location_spec = _location_type_and_name(
            getattr(
                subject,
                "region",
                None,
            )
        )

        if location_spec is None:
            continue

        location_type, location_name = location_spec

        metadata = (
            getattr(
                subject,
                "metadata",
                {},
            )
            or {}
        )

        source_name = str(
            metadata.get("source_name")
            or "canonical-region"
        ).strip()

        source_url = str(
            metadata.get("source_url")
            or ""
        ).strip()

        synthetic_asset_id = (
            "semantic-region:"
            + (
                source_url
                or source_name
                or "canonical"
            )
        )

        location, _ = registry.get_or_create(
            raw_name=location_name,
            entity_type=location_type,
            region=None,
            asset_id=synthetic_asset_id,
            source_name=source_name,
            evidence_ids=[],
            metadata_updates={
                "semantic_origin":
                    "canonical_entity_region",
                "source_backed":
                    True,
            },
        )

        if (
            location_type == "country"
            and location_name.casefold()
            == "kazakhstan"
        ):
            for country_alias in (
                "Казахстан",
                "Қазақстан",
            ):
                if (
                    country_alias
                    != location.canonical_name
                    and country_alias
                    not in location.aliases
                ):
                    location.aliases.append(
                        country_alias
                    )

        rid = relation_id(
            subject_entity_id=subject.entity_id,
            predicate=LOCATED_IN,
            object_entity_id=location.entity_id,
        )

        if rid in relations:
            continue

        relations[rid] = CanonicalRelation(
            relation_id=rid,
            subject_entity_id=subject.entity_id,
            predicate=LOCATED_IN,
            object_entity_id=location.entity_id,
            status="ACTIVE",
            metadata={
                "semantic_family":
                    "human_geographic_context",
                "semantic_origin":
                    "canonical_entity_region",
                "source_backed":
                    True,
            },
        )

        created_relations += 1

    return created_relations
