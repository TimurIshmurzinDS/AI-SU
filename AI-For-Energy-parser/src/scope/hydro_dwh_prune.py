from __future__ import annotations

from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.scope.hydro_scope_cleanup import (
    cleanup_scope,
)


def prune_dwh_to_scope(
    visible_entity_ids: list[str] | set[str] | None = None,
    config: DWHConfig | None = None,
) -> dict:
    """
    Prune only the dedicated energy/geospatial projection tables.

    Raw Bronze, canonical stores and generic fact_observation are not destroyed.
    A scope membership table is created for strict basin-facing SQL/API views.
    """
    config = config or DWHConfig.from_env()

    if visible_entity_ids is None:
        result = cleanup_scope(apply=False)
        visible_entity_ids = result[
            "visible_entity_ids"
        ]

    visible = set(
        visible_entity_ids
    )

    with connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS bridge_hydro_scope_entity (
                    entity_id TEXT PRIMARY KEY
                        REFERENCES dim_entity(entity_id)
                        ON DELETE CASCADE,
                    scope_name TEXT NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )

            cur.execute(
                "TRUNCATE TABLE bridge_hydro_scope_entity"
            )

            for entity_id in sorted(visible):
                cur.execute(
                    """
                    INSERT INTO bridge_hydro_scope_entity (
                        entity_id,
                        scope_name,
                        updated_at
                    )
                    SELECT
                        %s,
                        'Ili-Balkhash Basin — Kazakhstan',
                        NOW()
                    WHERE EXISTS (
                        SELECT 1
                        FROM dim_entity
                        WHERE entity_id = %s
                    )
                    ON CONFLICT (entity_id)
                    DO UPDATE SET
                        scope_name = EXCLUDED.scope_name,
                        updated_at = NOW()
                    """,
                    (
                        entity_id,
                        entity_id,
                    ),
                )

            # Remove stale broad energy relations first.
            cur.execute(
                """
                DELETE FROM bridge_energy_relation
                WHERE subject_entity_id NOT IN (
                    SELECT entity_id
                    FROM bridge_hydro_scope_entity
                )
                OR object_entity_id NOT IN (
                    SELECT entity_id
                    FROM bridge_hydro_scope_entity
                )
                """
            )
            relations_deleted = cur.rowcount

            # Units are kept only when their parent HPP is in scope.
            cur.execute(
                """
                DELETE FROM dim_energy_unit
                WHERE facility_entity_id NOT IN (
                    SELECT entity_id
                    FROM bridge_hydro_scope_entity
                )
                """
            )
            units_deleted = cur.rowcount

            # Facilities are now strictly basin HPPs.
            cur.execute(
                """
                DELETE FROM dim_energy_facility
                WHERE entity_id NOT IN (
                    SELECT entity_id
                    FROM bridge_hydro_scope_entity
                )
                """
            )
            facilities_deleted = cur.rowcount

            cur.execute(
                """
                CREATE OR REPLACE VIEW vw_hydro_scope_entities AS
                SELECT
                    e.*,
                    s.scope_name
                FROM dim_entity e
                JOIN bridge_hydro_scope_entity s
                  ON s.entity_id = e.entity_id
                """
            )

            cur.execute(
                """
                CREATE OR REPLACE VIEW vw_hydro_scope_map_points AS
                SELECT p.*
                FROM vw_energy_map_points p
                JOIN bridge_hydro_scope_entity s
                  ON s.entity_id = p.facility_entity_id
                """
            )

            cur.execute(
                """
                CREATE OR REPLACE VIEW vw_hydro_scope_station_map AS
                SELECT station.*
                FROM vw_hydrological_station_map station
                JOIN bridge_hydro_scope_entity scope
                  ON scope.entity_id = station.station_entity_id
                """
            )

            # fact_observation uses entity_id in the project DWH schema.
            cur.execute(
                """
                SELECT 1
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = 'fact_observation'
                  AND column_name = 'entity_id'
                """
            )
            has_observation_entity_id = (
                cur.fetchone()
                is not None
            )

            if has_observation_entity_id:
                cur.execute(
                    """
                    CREATE OR REPLACE VIEW vw_hydro_scope_observations AS
                    SELECT o.*
                    FROM fact_observation o
                    JOIN bridge_hydro_scope_entity s
                      ON s.entity_id = o.entity_id
                    WHERE o.observation_date IS NULL
                       OR (
                            o.observation_date >= make_date(EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER - 2, 1, 1)
                        AND o.observation_date <= make_date(EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER, 12, 31)
                       )
                    """
                )

            cur.execute(
                """
                SELECT COUNT(*)
                FROM bridge_hydro_scope_entity
                """
            )
            scope_entities = int(
                cur.fetchone()[0]
            )

            cur.execute(
                """
                SELECT COUNT(*)
                FROM dim_energy_facility
                """
            )
            facilities = int(
                cur.fetchone()[0]
            )

            cur.execute(
                """
                SELECT COUNT(*)
                FROM dim_energy_unit
                """
            )
            units = int(
                cur.fetchone()[0]
            )

            cur.execute(
                """
                SELECT COUNT(*)
                FROM bridge_energy_relation
                """
            )
            relations = int(
                cur.fetchone()[0]
            )

        conn.commit()

    return {
        "scope_entities":
            scope_entities,
        "facilities_deleted":
            facilities_deleted,
        "units_deleted":
            units_deleted,
        "relations_deleted":
            relations_deleted,
        "energy_facilities":
            facilities,
        "energy_units":
            units,
        "energy_relations":
            relations,
        "scope_observation_view":
            has_observation_entity_id,
    }


def main() -> None:
    result = prune_dwh_to_scope()

    print(
        "Ili-Balkhash Kazakhstan DWH scope"
    )

    for key, value in result.items():
        print(
            f"{key}: {value}"
        )


if __name__ == "__main__":
    main()
