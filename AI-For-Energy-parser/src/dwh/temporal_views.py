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
        cur.execute("SELECT COUNT(*) FROM fact_observation")
        general = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM vw_hydropost_observations")
        hydropost = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM vw_hydro_scope_observations")
        scoped = int(cur.fetchone()[0])
        # connect() deliberately does not auto-commit. Persist the replaced
        # application views; otherwise closing the connection rolls DDL back.
        conn.commit()
    return {
        "general_observations": general,
        "application_hydropost_observations": hydropost,
        "application_scope_observations": scoped,
    }


def main() -> None:
    for key, value in refresh_temporal_views().items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
