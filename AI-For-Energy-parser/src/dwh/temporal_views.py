from __future__ import annotations

from src.dwh.config import DWHConfig
from src.dwh.db import connect


def refresh_temporal_views(config: DWHConfig | None = None) -> dict[str, int]:
    """Refresh application-facing rolling views without changing general history."""
    config = config or DWHConfig.from_env()
    with connect(config) as conn, conn.cursor() as cur:
        cur.execute(
            """
            CREATE OR REPLACE VIEW vw_hydropost_observations AS
            SELECT
                s.post_code,
                e.canonical_name AS station_name,
                s.water_object_name,
                COALESCE(NULLIF(s.metadata->>'scope', ''), s.basin) AS basin,
                s.latitude,
                s.longitude,
                p.parameter_name,
                f.observation_date,
                f.value_numeric,
                f.value_text,
                f.unit,
                f.domain,
                f.canonical_metadata,
                s.station_entity_id AS entity_id,
                s.basin AS basin_code
            FROM fact_observation f
            JOIN dim_entity e ON e.entity_id = f.entity_id
            JOIN dim_hydrological_station s ON s.station_entity_id = f.entity_id
            JOIN dim_parameter p ON p.parameter_id = f.parameter_id
            WHERE f.domain = 'hydrology'
              AND f.observation_date >= make_date(EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER - 2, 1, 1)
              AND f.observation_date <= make_date(EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER, 12, 31)
            """
        )
        cur.execute(
            """
            CREATE OR REPLACE VIEW vw_hydro_scope_observations AS
            SELECT o.*
            FROM fact_observation o
            JOIN bridge_hydro_scope_entity s ON s.entity_id = o.entity_id
            WHERE o.observation_date IS NULL
               OR (
                    o.observation_date >= make_date(EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER - 2, 1, 1)
                AND o.observation_date <= make_date(EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER, 12, 31)
               )
            """
        )
        cur.execute(
            """
            CREATE OR REPLACE VIEW vw_kz_reference_hydrography AS
            WITH active_features AS (
                SELECT *
                FROM dim_hydro_reference_feature
                WHERE is_active = TRUE
                  AND publication_status = 'VALIDATED'
            )
            SELECT
                r.reference_feature_id,
                r.source_feature_id,
                r.feature_type,
                r.feature_name,
                r.geometry_json,
                r.geometry_crs,
                r.publication_id,
                r.source_asset_id,
                r.source_checksum,
                r.source_version,
                r.valid_from,
                r.valid_to,
                r.identity_status,
                COALESCE(
                    array_agg(DISTINCT b.basin_id)
                        FILTER (WHERE b.basin_id IS NOT NULL),
                    ARRAY[]::TEXT[]
                ) AS basin_ids,
                COALESCE(
                    array_agg(DISTINCT e.entity_id)
                        FILTER (WHERE e.entity_id IS NOT NULL),
                    ARRAY[]::TEXT[]
                ) AS canonical_entity_ids
            FROM active_features r
            LEFT JOIN bridge_hydro_feature_basin b
              ON b.reference_feature_id = r.reference_feature_id
            LEFT JOIN bridge_hydro_feature_entity e
              ON e.reference_feature_id = r.reference_feature_id
            GROUP BY
                r.reference_feature_id, r.source_feature_id, r.feature_type,
                r.feature_name, r.geometry_json, r.geometry_crs,
                r.publication_id, r.source_asset_id, r.source_checksum,
                r.source_version, r.valid_from, r.valid_to, r.identity_status
            """
        )
        cur.execute(
            """
            CREATE OR REPLACE VIEW vw_kz_hydro_entity_coverage AS
            SELECT
                e.entity_id,
                e.canonical_name,
                e.entity_type,
                COUNT(DISTINCT link.reference_feature_id) AS reference_feature_count,
                COALESCE(
                    array_agg(DISTINCT basin.basin_id)
                        FILTER (WHERE basin.basin_id IS NOT NULL),
                    ARRAY[]::TEXT[]
                ) AS basin_ids,
                COUNT(DISTINCT observation.canonical_fact_id) AS observation_count
            FROM dim_entity e
            JOIN bridge_hydro_feature_entity link
              ON link.entity_id = e.entity_id
            JOIN dim_hydro_reference_feature feature
              ON feature.reference_feature_id = link.reference_feature_id
             AND feature.is_active = TRUE
             AND feature.publication_status = 'VALIDATED'
            LEFT JOIN bridge_hydro_feature_basin basin
              ON basin.reference_feature_id = feature.reference_feature_id
            LEFT JOIN fact_observation observation
              ON observation.entity_id = e.entity_id
            GROUP BY e.entity_id, e.canonical_name, e.entity_type
            """
        )
        cur.execute("SELECT COUNT(*) FROM fact_observation")
        general = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM vw_hydropost_observations")
        hydropost = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM vw_hydro_scope_observations")
        scoped = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM vw_kz_reference_hydrography")
        reference_features = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM vw_kz_hydro_entity_coverage")
        linked_entities = int(cur.fetchone()[0])
        # connect() deliberately does not auto-commit. Persist the replaced
        # application views; otherwise closing the connection rolls DDL back.
        conn.commit()
    return {
        "general_observations": general,
        "application_hydropost_observations": hydropost,
        "application_scope_observations": scoped,
        "kazakhstan_reference_features": reference_features,
        "kazakhstan_linked_hydro_entities": linked_entities,
    }


def main() -> None:
    for key, value in refresh_temporal_views().items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
