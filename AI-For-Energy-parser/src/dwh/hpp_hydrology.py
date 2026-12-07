"""Evidence-preserving HPP ↔ hydrology analytical layer.

The bridge is deliberately narrower than a spatial-nearest-neighbour join: an
HPP and a station are linked only when both have active, source-backed
``LOCATED_ON`` relations to the same canonical river.
"""
from __future__ import annotations

SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS bridge_hpp_hydrology_station (
        link_id TEXT PRIMARY KEY,
        hpp_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id) ON DELETE CASCADE,
        station_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id) ON DELETE CASCADE,
        river_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id) ON DELETE CASCADE,
        station_role TEXT NOT NULL,
        derivation_method TEXT NOT NULL,
        evidence JSONB NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (hpp_entity_id, station_entity_id, river_entity_id),
        CHECK (station_role IN (
            'UPSTREAM', 'DOWNSTREAM', 'RESERVOIR_GAUGE',
            'RELATED_SAME_RIVER', 'UNKNOWN_RELATIVE_POSITION'
        )),
        CHECK (derivation_method = 'SHARED_SOURCE_BACKED_CANONICAL_RIVER')
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_hpp_hydrology_hpp
      ON bridge_hpp_hydrology_station(hpp_entity_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_hpp_hydrology_station
      ON bridge_hpp_hydrology_station(station_entity_id)
    """,
    """
    CREATE OR REPLACE VIEW vw_hpp_hydrology_closure AS
    SELECT
        f.entity_id AS hpp_entity_id,
        e.canonical_name AS hpp_name,
        COUNT(DISTINCT b.station_entity_id) AS related_station_count,
        COUNT(DISTINCT b.river_entity_id) AS confirmed_river_count,
        COUNT(DISTINCT b.station_entity_id) FILTER (
          WHERE EXISTS (
            SELECT 1 FROM fact_observation o
            WHERE o.entity_id=b.station_entity_id
              AND o.observation_date >= DATE '2024-01-01'
          )
        ) AS stations_with_2024_plus_observations,
        MIN(o.observation_date) FILTER (WHERE o.observation_date >= DATE '2024-01-01')
          AS hydrology_period_start,
        MAX(o.observation_date) AS hydrology_period_end,
        EXISTS (
          SELECT 1 FROM fact_hydropower_generation_quarterly g
          WHERE g.station_entity_id=f.entity_id AND g.year >= 2024
        ) AS has_quarterly_generation_2024_plus,
        EXISTS (
          SELECT 1 FROM fact_hydropower_generation_annual g
          WHERE g.station_entity_id=f.entity_id AND g.year >= 2024
        ) AS has_annual_generation_2024_plus,
        CASE
          WHEN NOT EXISTS (
            SELECT 1 FROM bridge_energy_relation r
            JOIN dim_entity re ON re.entity_id=r.object_entity_id
            WHERE r.subject_entity_id=f.entity_id
              AND r.predicate='LOCATED_ON'
              AND r.relation_status='ACTIVE'
              AND re.entity_type='river'
          ) THEN 'NO_SOURCE_BACKED_HPP_RIVER_RELATION'
          WHEN COUNT(DISTINCT b.station_entity_id)=0
            THEN 'NO_STATION_ON_CONFIRMED_CANONICAL_RIVER'
          WHEN COUNT(DISTINCT b.station_entity_id) FILTER (
            WHERE EXISTS (
              SELECT 1 FROM fact_observation x
              WHERE x.entity_id=b.station_entity_id
                AND x.observation_date >= DATE '2024-01-01'
            )
          )=0 THEN 'NO_2024_PLUS_HYDROLOGY_ON_CONFIRMED_RIVER'
          ELSE NULL
        END AS hydrology_link_blocker
    FROM dim_energy_facility f
    JOIN dim_entity e ON e.entity_id=f.entity_id
    LEFT JOIN bridge_hpp_hydrology_station b ON b.hpp_entity_id=f.entity_id
    LEFT JOIN fact_observation o ON o.entity_id=b.station_entity_id
    WHERE f.facility_type='hydropower_plant'
    GROUP BY f.entity_id, e.canonical_name
    """,
    """
    CREATE OR REPLACE VIEW vw_hpp_hydrology_daily AS
    SELECT
        b.hpp_entity_id,
        he.canonical_name AS hpp_name,
        b.river_entity_id,
        re.canonical_name AS river_name,
        b.station_entity_id,
        se.canonical_name AS station_name,
        b.station_role,
        o.observation_date,
        p.parameter_id,
        p.parameter_name,
        o.value_numeric,
        o.value_text,
        COALESCE(o.unit, p.canonical_unit) AS unit,
        o.canonical_fact_id,
        provenance.asset_ids,
        provenance.evidence_ids,
        'DAILY_OBSERVATION'::TEXT AS hydrology_temporal_resolution,
        'GENERATION_NOT_DOWNSCALED_TO_DAILY'::TEXT AS generation_resolution_note
    FROM bridge_hpp_hydrology_station b
    JOIN dim_entity he ON he.entity_id=b.hpp_entity_id
    JOIN dim_entity re ON re.entity_id=b.river_entity_id
    JOIN dim_entity se ON se.entity_id=b.station_entity_id
    JOIN fact_observation o ON o.entity_id=b.station_entity_id
    JOIN dim_parameter p ON p.parameter_id=o.parameter_id
    LEFT JOIN LATERAL (
      SELECT ARRAY_AGG(DISTINCT fp.asset_id ORDER BY fp.asset_id) AS asset_ids,
             ARRAY_AGG(DISTINCT fp.evidence_id ORDER BY fp.evidence_id) AS evidence_ids
      FROM fact_provenance fp WHERE fp.canonical_fact_id=o.canonical_fact_id
    ) provenance ON TRUE
    WHERE o.observation_date >= DATE '2024-01-01'
    """,
    """
    CREATE OR REPLACE VIEW vw_hpp_hydrology_monthly AS
    WITH aggregates AS (
      SELECT hpp_entity_id, hpp_name, river_entity_id, river_name,
             station_entity_id, station_name, station_role,
             DATE_TRUNC('month', observation_date)::DATE AS month_start,
             parameter_id, parameter_name, unit,
             COUNT(*) FILTER (WHERE value_numeric IS NOT NULL) AS numeric_observation_count,
             COUNT(DISTINCT observation_date) FILTER (WHERE value_numeric IS NOT NULL)
               AS observed_day_count,
             CASE WHEN COUNT(*) FILTER (WHERE value_numeric IS NOT NULL)
                       = COUNT(DISTINCT observation_date) FILTER (WHERE value_numeric IS NOT NULL)
                  THEN AVG(value_numeric) ELSE NULL END AS raw_value_mean,
             MIN(value_numeric) AS raw_value_min,
             MAX(value_numeric) AS raw_value_max
      FROM vw_hpp_hydrology_daily
      GROUP BY hpp_entity_id, hpp_name, river_entity_id, river_name,
               station_entity_id, station_name, station_role,
               DATE_TRUNC('month', observation_date), parameter_id, parameter_name, unit
    )
    SELECT a.*,
           EXTRACT(DAY FROM (a.month_start + INTERVAL '1 month - 1 day'))::INTEGER
             AS calendar_day_count,
           ROUND((a.observed_day_count::NUMERIC /
             EXTRACT(DAY FROM (a.month_start + INTERVAL '1 month - 1 day')))::NUMERIC, 4)
             AS coverage_ratio,
           a.numeric_observation_count = a.observed_day_count AND (a.observed_day_count::NUMERIC /
             EXTRACT(DAY FROM (a.month_start + INTERVAL '1 month - 1 day'))) >= 0.75
             AS meets_coverage_threshold,
           CASE WHEN (a.observed_day_count::NUMERIC /
             EXTRACT(DAY FROM (a.month_start + INTERVAL '1 month - 1 day'))) >= 0.75
             THEN a.raw_value_mean ELSE NULL END AS validated_value_mean,
           0.75::NUMERIC AS coverage_threshold,
           CASE WHEN a.numeric_observation_count > a.observed_day_count
             THEN 'OVERLAPPING_SOURCE_FACTS_NOT_AGGREGATED'
             ELSE 'GENERATION_NOT_DOWNSCALED_TO_MONTHLY' END::TEXT AS generation_resolution_note
    FROM aggregates a
    """,
    """
    CREATE OR REPLACE VIEW vw_hpp_hydrology_quarterly AS
    WITH hydro AS (
      SELECT hpp_entity_id, hpp_name, river_entity_id, river_name,
             station_entity_id, station_name, station_role,
             DATE_TRUNC('quarter', observation_date)::DATE AS quarter_start,
             parameter_id, parameter_name, unit,
             COUNT(*) FILTER (WHERE value_numeric IS NOT NULL) AS numeric_observation_count,
             COUNT(DISTINCT observation_date) FILTER (WHERE value_numeric IS NOT NULL)
               AS observed_day_count,
             CASE WHEN COUNT(*) FILTER (WHERE value_numeric IS NOT NULL)
                       = COUNT(DISTINCT observation_date) FILTER (WHERE value_numeric IS NOT NULL)
                  THEN AVG(value_numeric) ELSE NULL END AS raw_hydrology_value_mean,
             MIN(value_numeric) AS raw_hydrology_value_min,
             MAX(value_numeric) AS raw_hydrology_value_max
      FROM vw_hpp_hydrology_daily
      GROUP BY hpp_entity_id, hpp_name, river_entity_id, river_name,
               station_entity_id, station_name, station_role,
               DATE_TRUNC('quarter', observation_date), parameter_id, parameter_name, unit
    ), generation AS (
      SELECT station_entity_id AS hpp_entity_id,
             MAKE_DATE(year, ((quarter - 1) * 3) + 1, 1) AS quarter_start,
             generation_unit,
             unit_status,
             SUM(generation_value) AS generation_value,
             ARRAY_AGG(DISTINCT source_name ORDER BY source_name) AS generation_sources
      FROM fact_hydropower_generation_quarterly
      WHERE year >= 2024 AND generation_value IS NOT NULL
      GROUP BY station_entity_id, year, quarter, generation_unit, unit_status
    )
    SELECT h.*,
           (h.quarter_start + INTERVAL '3 months')::DATE - h.quarter_start
             AS calendar_day_count,
           ROUND((h.observed_day_count::NUMERIC /
             ((h.quarter_start + INTERVAL '3 months')::DATE - h.quarter_start))::NUMERIC, 4)
             AS coverage_ratio,
           h.numeric_observation_count = h.observed_day_count AND (h.observed_day_count::NUMERIC /
             ((h.quarter_start + INTERVAL '3 months')::DATE - h.quarter_start)) >= 0.75
             AS meets_coverage_threshold,
           CASE WHEN (h.observed_day_count::NUMERIC /
             ((h.quarter_start + INTERVAL '3 months')::DATE - h.quarter_start)) >= 0.75
             THEN h.raw_hydrology_value_mean ELSE NULL END AS validated_hydrology_value_mean,
           0.75::NUMERIC AS coverage_threshold,
           g.generation_value,
           g.generation_unit,
           g.unit_status AS generation_unit_status,
           g.generation_sources,
           CASE WHEN h.numeric_observation_count > h.observed_day_count
             THEN 'OVERLAPPING_SOURCE_FACTS_NOT_AGGREGATED'
             ELSE 'QUARTERLY_EXACT_PERIOD_JOIN' END::TEXT AS generation_join_semantics
    FROM hydro h
    LEFT JOIN generation g
      ON g.hpp_entity_id=h.hpp_entity_id AND g.quarter_start=h.quarter_start
    """,
    """
    CREATE OR REPLACE VIEW vw_hpp_hydrology_quarterly_features AS
    SELECT current.*,
           previous.validated_hydrology_value_mean AS hydrology_lag_1q,
           previous.generation_value AS generation_lag_1q,
           CASE WHEN previous.quarter_start IS NULL THEN FALSE ELSE TRUE END
             AS exact_previous_quarter_available,
           'LAG_IS_EXACT_PREVIOUS_QUARTER_NOT_NEAREST_AVAILABLE'::TEXT AS lag_semantics
    FROM vw_hpp_hydrology_quarterly current
    LEFT JOIN vw_hpp_hydrology_quarterly previous
      ON previous.hpp_entity_id=current.hpp_entity_id
     AND previous.station_entity_id=current.station_entity_id
     AND previous.parameter_id=current.parameter_id
     AND previous.unit IS NOT DISTINCT FROM current.unit
     AND previous.generation_unit IS NOT DISTINCT FROM current.generation_unit
     AND previous.quarter_start=(current.quarter_start - INTERVAL '3 months')::DATE
    """,
    """
    CREATE OR REPLACE VIEW vw_hpp_hydrology_quarterly_association AS
    SELECT hpp_entity_id, hpp_name, station_entity_id, station_name,
           parameter_id, parameter_name, unit, generation_unit,
           COUNT(*) FILTER (
             WHERE meets_coverage_threshold AND generation_value IS NOT NULL
           ) AS paired_quarter_count,
           CORR(validated_hydrology_value_mean, generation_value) FILTER (
             WHERE meets_coverage_threshold AND generation_value IS NOT NULL
           ) AS pearson_correlation,
           MIN(quarter_start) FILTER (
             WHERE meets_coverage_threshold AND generation_value IS NOT NULL
           ) AS period_start,
           MAX(quarter_start) FILTER (
             WHERE meets_coverage_threshold AND generation_value IS NOT NULL
           ) AS period_end,
           'STATISTICAL_ASSOCIATION_NOT_CAUSAL'::TEXT AS interpretation
    FROM vw_hpp_hydrology_quarterly
    GROUP BY hpp_entity_id, hpp_name, station_entity_id, station_name,
             parameter_id, parameter_name, unit, generation_unit
    """,
    """
    CREATE OR REPLACE VIEW vw_hpp_hydrology_source_overlap AS
    SELECT daily.hpp_entity_id,daily.station_entity_id,daily.parameter_id,daily.unit,
           daily.observation_date,
           COUNT(DISTINCT daily.canonical_fact_id) AS numeric_fact_count,
           COUNT(DISTINCT COALESCE(observation.canonical_metadata->>'source_name',
                                  provenance.source_id)) AS identified_source_count,
           ARRAY_AGG(DISTINCT daily.canonical_fact_id) AS canonical_fact_ids,
           'SOURCE_CONFLICT_REQUIRES_EXPLICIT_SERIES_SELECTION'::TEXT AS resolution_status
    FROM vw_hpp_hydrology_daily daily
    JOIN fact_observation observation ON observation.canonical_fact_id=daily.canonical_fact_id
    LEFT JOIN fact_provenance provenance ON provenance.canonical_fact_id=daily.canonical_fact_id
    WHERE daily.value_numeric IS NOT NULL
    GROUP BY daily.hpp_entity_id,daily.station_entity_id,daily.parameter_id,daily.unit,daily.observation_date
    HAVING COUNT(DISTINCT daily.canonical_fact_id)>1
    """,
]


def ensure_schema(connection) -> None:
    """Create/replace the idempotent bridge and analytical view contract."""
    from sqlalchemy import text

    for statement in SCHEMA_STATEMENTS:
        connection.execute(text(statement))
