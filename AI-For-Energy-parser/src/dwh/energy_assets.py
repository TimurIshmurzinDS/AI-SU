from __future__ import annotations

import argparse
import json
import uuid
from collections import defaultdict

from src.canonical.entity_registry import EntityRegistry
from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.ids import region_id
from src.semantics.store import SemanticStore


FACILITY_TYPES = {
    "hydropower_plant",
}

SUPPORTING_TYPES = {
    "energy_unit",
    "river",
    "lake",
    "reservoir",
    "region",
    "settlement",
    "organization",
    "country",
    "electricity_system",
}

ENERGY_ENTITY_TYPES = FACILITY_TYPES | SUPPORTING_TYPES

ENERGY_RELATION_PREDICATES = {
    "LOCATED_IN",
    "LOCATED_AT",
    "LOCATED_ON",
    "PART_OF",
    "OWNED_BY",
    "OPERATED_BY",
    "USES_RESERVOIR",
}

ALIAS_NAMESPACE = uuid.UUID(
    "abfa3331-142a-4b37-8f36-92a7679aa015"
)

SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS dim_energy_facility (
        entity_id TEXT PRIMARY KEY
            REFERENCES dim_entity(entity_id)
            ON DELETE CASCADE,
        facility_type TEXT NOT NULL,
        source_type TEXT,
        gem_location_id TEXT UNIQUE,
        capacity_mw DOUBLE PRECISION,
        facility_status TEXT,
        technology TEXT,
        fuel TEXT,
        latitude DOUBLE PRECISION,
        longitude DOUBLE PRECISION,
        coordinate_crs TEXT,
        coordinate_mode TEXT,
        coordinate_variants JSONB NOT NULL DEFAULT '[]'::jsonb,
        location_accuracy TEXT,
        wkt TEXT,
        map_ready BOOLEAN NOT NULL DEFAULT FALSE,
        city TEXT,
        local_area TEXT,
        major_area TEXT,
        wiki_url TEXT,
        unit_count INTEGER,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_dim_energy_facility_type
        ON dim_energy_facility(facility_type)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_dim_energy_facility_coordinates
        ON dim_energy_facility(latitude, longitude)
        WHERE latitude IS NOT NULL
          AND longitude IS NOT NULL
    """,
    """
    CREATE TABLE IF NOT EXISTS dim_energy_unit (
        entity_id TEXT PRIMARY KEY
            REFERENCES dim_entity(entity_id)
            ON DELETE CASCADE,
        facility_entity_id TEXT NOT NULL
            REFERENCES dim_energy_facility(entity_id)
            ON DELETE CASCADE,
        gem_location_id TEXT,
        gem_unit_id TEXT,
        capacity_mw DOUBLE PRECISION,
        unit_status TEXT,
        start_year INTEGER,
        retired_year INTEGER,
        technology TEXT,
        fuel TEXT,
        latitude DOUBLE PRECISION,
        longitude DOUBLE PRECISION,
        coordinate_crs TEXT,
        coordinate_mode TEXT,
        location_accuracy TEXT,
        wkt TEXT,
        map_ready BOOLEAN NOT NULL DEFAULT FALSE,
        wiki_url TEXT,
        source_record JSONB NOT NULL DEFAULT '{}'::jsonb,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_dim_energy_unit_gem_unit
        ON dim_energy_unit(gem_unit_id)
        WHERE gem_unit_id IS NOT NULL
          AND gem_unit_id <> ''
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_dim_energy_unit_facility
        ON dim_energy_unit(facility_entity_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_dim_energy_unit_coordinates
        ON dim_energy_unit(latitude, longitude)
        WHERE latitude IS NOT NULL
          AND longitude IS NOT NULL
    """,
    """
    CREATE TABLE IF NOT EXISTS bridge_energy_relation (
        relation_id TEXT PRIMARY KEY,
        subject_entity_id TEXT NOT NULL
            REFERENCES dim_entity(entity_id)
            ON DELETE CASCADE,
        predicate TEXT NOT NULL,
        object_entity_id TEXT NOT NULL
            REFERENCES dim_entity(entity_id)
            ON DELETE CASCADE,
        relation_status TEXT NOT NULL DEFAULT 'ACTIVE',
        share_percent DOUBLE PRECISION,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_bridge_energy_relation_subject
        ON bridge_energy_relation(subject_entity_id, predicate)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_bridge_energy_relation_object
        ON bridge_energy_relation(object_entity_id, predicate)
    """,
    """
    CREATE OR REPLACE VIEW vw_energy_map_points AS
    SELECT
        f.entity_id AS point_entity_id,
        f.entity_id AS facility_entity_id,
        'facility'::TEXT AS point_type,
        e.canonical_name AS point_name,
        e.canonical_name AS facility_name,
        f.facility_type,
        f.source_type,
        f.capacity_mw,
        f.facility_status AS status,
        f.latitude,
        f.longitude,
        f.coordinate_crs,
        f.location_accuracy,
        f.gem_location_id,
        NULL::TEXT AS gem_unit_id,
        r.region_name
    FROM dim_energy_facility f
    JOIN dim_entity e ON e.entity_id = f.entity_id
    LEFT JOIN dim_region r ON r.region_id = e.region_id
    WHERE f.latitude IS NOT NULL
      AND f.longitude IS NOT NULL

    UNION ALL

    SELECT
        u.entity_id AS point_entity_id,
        u.facility_entity_id,
        'unit'::TEXT AS point_type,
        ue.canonical_name AS point_name,
        fe.canonical_name AS facility_name,
        f.facility_type,
        f.source_type,
        u.capacity_mw,
        u.unit_status AS status,
        u.latitude,
        u.longitude,
        u.coordinate_crs,
        u.location_accuracy,
        u.gem_location_id,
        u.gem_unit_id,
        r.region_name
    FROM dim_energy_unit u
    JOIN dim_entity ue ON ue.entity_id = u.entity_id
    JOIN dim_energy_facility f ON f.entity_id = u.facility_entity_id
    JOIN dim_entity fe ON fe.entity_id = f.entity_id
    LEFT JOIN dim_region r ON r.region_id = ue.region_id
    WHERE u.latitude IS NOT NULL
      AND u.longitude IS NOT NULL
    """,
    """
    CREATE OR REPLACE VIEW vw_hydropower_topology AS
    SELECT
        f.entity_id AS facility_entity_id,
        e.canonical_name AS facility_name,
        f.capacity_mw,
        f.latitude,
        f.longitude,
        f.facility_status AS status,
        MAX(
            CASE
                WHEN rel.predicate = 'LOCATED_ON'
                THEN target.canonical_name
            END
        ) AS river_name,
        MAX(
            CASE
                WHEN rel.predicate = 'LOCATED_IN'
                 AND target.entity_type = 'region'
                THEN target.canonical_name
            END
        ) AS region_name,
        MAX(
            CASE
                WHEN rel.predicate = 'USES_RESERVOIR'
                THEN target.canonical_name
            END
        ) AS reservoir_name
    FROM dim_energy_facility f
    JOIN dim_entity e ON e.entity_id = f.entity_id
    LEFT JOIN bridge_energy_relation rel
      ON rel.subject_entity_id = f.entity_id
     AND rel.predicate IN ('LOCATED_ON','LOCATED_IN','USES_RESERVOIR')
    LEFT JOIN dim_entity target
      ON target.entity_id = rel.object_entity_id
    WHERE f.facility_type = 'hydropower_plant'
    GROUP BY
        f.entity_id,
        e.canonical_name,
        f.capacity_mw,
        f.latitude,
        f.longitude,
        f.facility_status
    """,
]


def _json(value) -> str:
    return json.dumps(
        value if value is not None else {},
        ensure_ascii=False,
        default=str,
        sort_keys=True,
    )


def _enum_value(value) -> str:
    if hasattr(value, "value"):
        return str(value.value)
    return str(value if value is not None else "")


def _float(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value):
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().casefold() in {
        "1", "true", "yes", "y"
    }


def _alias_id(entity_id: str, alias: str) -> str:
    identity = entity_id + "|" + alias.strip().casefold()
    return (
        "alias_"
        + uuid.uuid5(ALIAS_NAMESPACE, identity).hex
    )


def _assert_base_schema(cur) -> None:
    required = (
        "dim_region",
        "dim_entity",
        "bridge_entity_alias",
    )
    missing = []

    for table in required:
        cur.execute(
            "SELECT to_regclass(%s)",
            ("public." + table,),
        )
        if cur.fetchone()[0] is None:
            missing.append(table)

    if missing:
        raise RuntimeError(
            "Base DWH schema is missing: "
            + ", ".join(missing)
            + ". Run: python -m src.cli dwh-init"
        )


def _region_context(
    entities: dict,
    relations: list,
) -> dict[str, str]:
    region_entities = {
        entity_id: entity.canonical_name
        for entity_id, entity in entities.items()
        if entity.entity_type == "region"
    }
    candidates = defaultdict(list)

    for relation in relations:
        if relation.predicate != "LOCATED_IN":
            continue
        region_name = region_entities.get(
            relation.object_entity_id
        )
        if region_name:
            candidates[
                relation.subject_entity_id
            ].append(region_name)

    return {
        subject: sorted(set(names))[0]
        for subject, names in candidates.items()
        if names
    }


def _unit_facility_map(
    entities: dict,
    relations: list,
) -> dict[str, str]:
    output = {}

    for relation in relations:
        if relation.predicate != "PART_OF":
            continue

        subject = entities.get(
            relation.subject_entity_id
        )
        object_ = entities.get(
            relation.object_entity_id
        )

        if (
            subject is not None
            and object_ is not None
            and subject.entity_type == "energy_unit"
            and object_.entity_type in FACILITY_TYPES
        ):
            output[
                subject.entity_id
            ] = object_.entity_id

    return output


def _upsert_region(
    cur,
    name: str,
    metadata: dict | None = None,
) -> str | None:
    rid = region_id(name)
    if not rid:
        return None

    cur.execute(
        """
        INSERT INTO dim_region (
            region_id,
            region_name,
            country_code,
            metadata
        )
        VALUES (%s,%s,'KZ',%s::jsonb)
        ON CONFLICT (region_id)
        DO UPDATE SET
            region_name = EXCLUDED.region_name,
            country_code = EXCLUDED.country_code,
            metadata = EXCLUDED.metadata
        """,
        (
            rid,
            name,
            _json(metadata),
        ),
    )
    return rid


def sync_energy_assets(
    config: DWHConfig | None = None,
) -> dict:
    config = config or DWHConfig.from_env()
    registry = EntityRegistry()
    store = SemanticStore()

    all_entities = {
        entity.entity_id: entity
        for entity in registry.all()
    }
    relations = store.load_relations()

    selected = {
        entity_id: entity
        for entity_id, entity in all_entities.items()
        if entity.entity_type in ENERGY_ENTITY_TYPES
    }
    selected_ids = set(selected)

    location_regions = _region_context(
        all_entities,
        relations,
    )
    unit_facilities = _unit_facility_map(
        all_entities,
        relations,
    )

    stats = defaultdict(int)

    with connect(config) as conn:
        with conn.cursor() as cur:
            _assert_base_schema(cur)

            for statement in SCHEMA_STATEMENTS:
                cur.execute(statement)

            for entity in selected.values():
                if entity.entity_type == "region":
                    _upsert_region(
                        cur,
                        entity.canonical_name,
                        entity.metadata,
                    )
                    stats["regions"] += 1

            for entity in selected.values():
                region_name = (
                    location_regions.get(entity.entity_id)
                    or str(entity.region or "").strip()
                )
                if (
                    not region_name
                    or region_name.casefold()
                    in {"unknown", "kazakhstan"}
                ):
                    continue
                _upsert_region(
                    cur,
                    region_name,
                    {"projection": "datainfoparse_v14_5k"},
                )

            for entity in selected.values():
                region_name = (
                    location_regions.get(entity.entity_id)
                    or str(entity.region or "").strip()
                )
                entity_region_id = None

                if (
                    region_name
                    and region_name.casefold()
                    not in {"unknown", "kazakhstan"}
                ):
                    entity_region_id = region_id(region_name)

                normalized_name = (
                    getattr(entity, "normalized_name", None)
                    or entity.canonical_name.strip().casefold()
                )

                cur.execute(
                    """
                    INSERT INTO dim_entity (
                        entity_id,
                        entity_type,
                        canonical_name,
                        normalized_name,
                        region_id,
                        status,
                        metadata
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)
                    ON CONFLICT (entity_id)
                    DO UPDATE SET
                        entity_type = EXCLUDED.entity_type,
                        canonical_name = EXCLUDED.canonical_name,
                        normalized_name = EXCLUDED.normalized_name,
                        region_id = EXCLUDED.region_id,
                        status = EXCLUDED.status,
                        metadata = EXCLUDED.metadata
                    """,
                    (
                        entity.entity_id,
                        entity.entity_type,
                        entity.canonical_name,
                        normalized_name,
                        entity_region_id,
                        _enum_value(
                            getattr(entity, "status", "ACTIVE")
                        ) or "ACTIVE",
                        _json(entity.metadata),
                    ),
                )
                stats["entities"] += 1

                for alias in sorted(set(entity.aliases or [])):
                    alias = str(alias or "").strip()
                    if not alias:
                        continue

                    cur.execute(
                        """
                        INSERT INTO bridge_entity_alias (
                            alias_id,
                            entity_id,
                            alias,
                            normalized_alias,
                            source_id,
                            asset_id,
                            metadata
                        )
                        VALUES (%s,%s,%s,%s,NULL,NULL,%s::jsonb)
                        ON CONFLICT (alias_id)
                        DO UPDATE SET
                            alias = EXCLUDED.alias,
                            normalized_alias = EXCLUDED.normalized_alias,
                            metadata = EXCLUDED.metadata
                        """,
                        (
                            _alias_id(entity.entity_id, alias),
                            entity.entity_id,
                            alias,
                            alias.casefold(),
                            _json({
                                "projection": "datainfoparse_v14_5k"
                            }),
                        ),
                    )
                    stats["aliases"] += 1

            for entity in selected.values():
                if entity.entity_type not in FACILITY_TYPES:
                    continue

                metadata = entity.metadata or {}

                cur.execute(
                    """
                    INSERT INTO dim_energy_facility (
                        entity_id, facility_type, source_type,
                        gem_location_id, capacity_mw, facility_status,
                        technology, fuel, latitude, longitude,
                        coordinate_crs, coordinate_mode,
                        coordinate_variants, location_accuracy, wkt,
                        map_ready, city, local_area, major_area,
                        wiki_url, unit_count, metadata, updated_at
                    )
                    VALUES (
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                        %s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,
                        %s::jsonb,NOW()
                    )
                    ON CONFLICT (entity_id)
                    DO UPDATE SET
                        facility_type = EXCLUDED.facility_type,
                        source_type = EXCLUDED.source_type,
                        gem_location_id = EXCLUDED.gem_location_id,
                        capacity_mw = EXCLUDED.capacity_mw,
                        facility_status = EXCLUDED.facility_status,
                        technology = EXCLUDED.technology,
                        fuel = EXCLUDED.fuel,
                        latitude = EXCLUDED.latitude,
                        longitude = EXCLUDED.longitude,
                        coordinate_crs = EXCLUDED.coordinate_crs,
                        coordinate_mode = EXCLUDED.coordinate_mode,
                        coordinate_variants = EXCLUDED.coordinate_variants,
                        location_accuracy = EXCLUDED.location_accuracy,
                        wkt = EXCLUDED.wkt,
                        map_ready = EXCLUDED.map_ready,
                        city = EXCLUDED.city,
                        local_area = EXCLUDED.local_area,
                        major_area = EXCLUDED.major_area,
                        wiki_url = EXCLUDED.wiki_url,
                        unit_count = EXCLUDED.unit_count,
                        metadata = EXCLUDED.metadata,
                        updated_at = NOW()
                    """,
                    (
                        entity.entity_id,
                        entity.entity_type,
                        metadata.get("source_type"),
                        metadata.get("gem_location_id"),
                        _float(metadata.get("capacity_mw")),
                        metadata.get("status"),
                        metadata.get("technology"),
                        metadata.get("fuel"),
                        _float(metadata.get("latitude")),
                        _float(metadata.get("longitude")),
                        metadata.get("coordinate_crs"),
                        metadata.get("coordinate_mode"),
                        _json(
                            metadata.get("coordinate_variants") or []
                        ),
                        metadata.get("location_accuracy"),
                        metadata.get("wkt"),
                        _bool(metadata.get("map_ready")),
                        metadata.get("city"),
                        metadata.get("local_area"),
                        metadata.get("major_area"),
                        metadata.get("wiki_url"),
                        _int(metadata.get("unit_count")),
                        _json(metadata),
                    ),
                )
                stats["energy_facilities"] += 1

            for entity in selected.values():
                if entity.entity_type != "energy_unit":
                    continue

                facility_id = unit_facilities.get(entity.entity_id)
                if (
                    not facility_id
                    or facility_id not in selected_ids
                ):
                    stats["units_without_facility"] += 1
                    continue

                metadata = entity.metadata or {}

                cur.execute(
                    """
                    INSERT INTO dim_energy_unit (
                        entity_id, facility_entity_id,
                        gem_location_id, gem_unit_id,
                        capacity_mw, unit_status,
                        start_year, retired_year,
                        technology, fuel,
                        latitude, longitude,
                        coordinate_crs, coordinate_mode,
                        location_accuracy, wkt, map_ready, wiki_url,
                        source_record, metadata, updated_at
                    )
                    VALUES (
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                        %s,%s,%s,%s,%s,%s,%s,%s,
                        %s::jsonb,%s::jsonb,NOW()
                    )
                    ON CONFLICT (entity_id)
                    DO UPDATE SET
                        facility_entity_id = EXCLUDED.facility_entity_id,
                        gem_location_id = EXCLUDED.gem_location_id,
                        gem_unit_id = EXCLUDED.gem_unit_id,
                        capacity_mw = EXCLUDED.capacity_mw,
                        unit_status = EXCLUDED.unit_status,
                        start_year = EXCLUDED.start_year,
                        retired_year = EXCLUDED.retired_year,
                        technology = EXCLUDED.technology,
                        fuel = EXCLUDED.fuel,
                        latitude = EXCLUDED.latitude,
                        longitude = EXCLUDED.longitude,
                        coordinate_crs = EXCLUDED.coordinate_crs,
                        coordinate_mode = EXCLUDED.coordinate_mode,
                        location_accuracy = EXCLUDED.location_accuracy,
                        wkt = EXCLUDED.wkt,
                        map_ready = EXCLUDED.map_ready,
                        wiki_url = EXCLUDED.wiki_url,
                        source_record = EXCLUDED.source_record,
                        metadata = EXCLUDED.metadata,
                        updated_at = NOW()
                    """,
                    (
                        entity.entity_id,
                        facility_id,
                        metadata.get("gem_location_id"),
                        metadata.get("gem_unit_id"),
                        _float(metadata.get("capacity_mw")),
                        metadata.get("status"),
                        _int(metadata.get("start_year")),
                        _int(metadata.get("retired_year")),
                        metadata.get("technology"),
                        metadata.get("fuel"),
                        _float(metadata.get("latitude")),
                        _float(metadata.get("longitude")),
                        metadata.get("coordinate_crs"),
                        metadata.get("coordinate_mode"),
                        metadata.get("location_accuracy"),
                        metadata.get("wkt"),
                        _bool(metadata.get("map_ready")),
                        metadata.get("wiki_url"),
                        _json(metadata.get("source_record") or {}),
                        _json(metadata),
                    ),
                )
                stats["energy_units"] += 1

            for relation in relations:
                if relation.predicate not in ENERGY_RELATION_PREDICATES:
                    continue
                if (
                    relation.subject_entity_id not in selected_ids
                    or relation.object_entity_id not in selected_ids
                ):
                    continue

                metadata = relation.metadata or {}
                cur.execute(
                    """
                    INSERT INTO bridge_energy_relation (
                        relation_id,
                        subject_entity_id,
                        predicate,
                        object_entity_id,
                        relation_status,
                        share_percent,
                        metadata,
                        updated_at
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,NOW())
                    ON CONFLICT (relation_id)
                    DO UPDATE SET
                        subject_entity_id = EXCLUDED.subject_entity_id,
                        predicate = EXCLUDED.predicate,
                        object_entity_id = EXCLUDED.object_entity_id,
                        relation_status = EXCLUDED.relation_status,
                        share_percent = EXCLUDED.share_percent,
                        metadata = EXCLUDED.metadata,
                        updated_at = NOW()
                    """,
                    (
                        relation.relation_id,
                        relation.subject_entity_id,
                        relation.predicate,
                        relation.object_entity_id,
                        _enum_value(
                            getattr(relation, "status", "ACTIVE")
                        ) or "ACTIVE",
                        _float(metadata.get("share_percent")),
                        _json(metadata),
                    ),
                )
                stats["energy_relations"] += 1

        conn.commit()

    stats.update(energy_dwh_stats(config))
    return dict(stats)


def energy_dwh_stats(
    config: DWHConfig | None = None,
) -> dict:
    config = config or DWHConfig.from_env()
    queries = {
        "energy_facilities":
            "SELECT COUNT(*) FROM dim_energy_facility",
        "energy_units":
            "SELECT COUNT(*) FROM dim_energy_unit",
        "energy_relations":
            "SELECT COUNT(*) FROM bridge_energy_relation",
        "map_points":
            "SELECT COUNT(*) FROM vw_energy_map_points",
        "hydropower_topology_rows":
            "SELECT COUNT(*) FROM vw_hydropower_topology",
        "hydropower_with_river":
            """
            SELECT COUNT(*)
            FROM vw_hydropower_topology
            WHERE river_name IS NOT NULL
            """,
    }

    output = {}

    with connect(config) as conn:
        with conn.cursor() as cur:
            for key, query in queries.items():
                try:
                    cur.execute(query)
                    output[key] = int(cur.fetchone()[0])
                except Exception:
                    conn.rollback()
                    output[key] = None

    return output


def inspect_energy_map(
    limit: int = 30,
    config: DWHConfig | None = None,
) -> list[tuple]:
    config = config or DWHConfig.from_env()

    with connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    point_type,
                    point_name,
                    facility_name,
                    facility_type,
                    latitude,
                    longitude,
                    status,
                    region_name,
                    gem_location_id,
                    gem_unit_id
                FROM vw_energy_map_points
                ORDER BY
                    facility_type,
                    facility_name,
                    point_type,
                    point_name
                LIMIT %s
                """,
                (int(limit),),
            )
            return list(cur.fetchall())


def inspect_hydropower(
    config: DWHConfig | None = None,
) -> list[tuple]:
    config = config or DWHConfig.from_env()

    with connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    facility_name,
                    capacity_mw,
                    latitude,
                    longitude,
                    river_name,
                    reservoir_name,
                    region_name,
                    status
                FROM vw_hydropower_topology
                ORDER BY facility_name
                """
            )
            return list(cur.fetchall())


def _print_rows(
    headers: list[str],
    rows: list[tuple],
) -> None:
    print(" | ".join(headers))
    print(
        "-+-".join(
            "-" * len(header)
            for header in headers
        )
    )
    for row in rows:
        print(
            " | ".join(
                str(value) if value is not None else ""
                for value in row
            )
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "PostgreSQL energy/geospatial projection "
            "for DataInfoParse canonical data."
        )
    )
    sub = parser.add_subparsers(
        dest="command",
        required=True,
    )

    sub.add_parser("sync")
    sub.add_parser("stats")

    inspect_parser = sub.add_parser("inspect-map")
    inspect_parser.add_argument(
        "--limit",
        type=int,
        default=30,
    )

    sub.add_parser("inspect-hydropower")

    args = parser.parse_args()

    if args.command == "sync":
        result = sync_energy_assets()
        print("Energy DWH sync")
        for key, value in sorted(result.items()):
            print(f"{key}: {value}")
        return

    if args.command == "stats":
        result = energy_dwh_stats()
        print("Energy DWH stats")
        for key, value in sorted(result.items()):
            print(f"{key}: {value}")
        return

    if args.command == "inspect-map":
        _print_rows(
            [
                "point_type",
                "point_name",
                "facility_name",
                "facility_type",
                "lat",
                "lon",
                "status",
                "region",
                "gem_location",
                "gem_unit",
            ],
            inspect_energy_map(args.limit),
        )
        return

    if args.command == "inspect-hydropower":
        _print_rows(
            [
                "facility",
                "capacity_mw",
                "lat",
                "lon",
                "river",
                "reservoir",
                "region",
                "status",
            ],
            inspect_hydropower(),
        )


if __name__ == "__main__":
    main()
