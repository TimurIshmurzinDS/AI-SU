SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS dim_source (
    source_id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL UNIQUE,
    source_type TEXT,
    base_url TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS dim_region (
    region_id TEXT PRIMARY KEY,
    region_name TEXT NOT NULL,
    country_code TEXT DEFAULT 'KZ',
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(region_name, country_code)
);

CREATE TABLE IF NOT EXISTS dim_document (
    asset_id TEXT PRIMARY KEY,
    source_id TEXT REFERENCES dim_source(source_id),
    region_id TEXT REFERENCES dim_region(region_id),
    original_filename TEXT,
    source_url TEXT,
    publication_date DATE,
    detected_format TEXT,
    detected_mime_type TEXT,
    sha256 TEXT,
    bronze_path TEXT,
    retrieved_at TIMESTAMPTZ,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS dim_entity (
    entity_id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    canonical_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    region_id TEXT REFERENCES dim_region(region_id),
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_dim_entity_lookup
    ON dim_entity(entity_type, normalized_name, region_id);

CREATE TABLE IF NOT EXISTS bridge_entity_alias (
    alias_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id)
        ON DELETE CASCADE,
    alias TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    source_id TEXT REFERENCES dim_source(source_id),
    asset_id TEXT REFERENCES dim_document(asset_id),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_bridge_entity_alias_lookup
    ON bridge_entity_alias(entity_id, normalized_alias);

CREATE INDEX IF NOT EXISTS idx_bridge_entity_alias_asset
    ON bridge_entity_alias(asset_id);

CREATE TABLE IF NOT EXISTS dim_parameter (
    parameter_id TEXT PRIMARY KEY,
    domain TEXT NOT NULL,
    parameter_name TEXT NOT NULL,
    canonical_unit TEXT,
    value_type TEXT NOT NULL DEFAULT 'mixed',
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(domain, parameter_name)
);

CREATE TABLE IF NOT EXISTS fact_observation (
    canonical_fact_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id),
    parameter_id TEXT NOT NULL REFERENCES dim_parameter(parameter_id),
    region_id TEXT REFERENCES dim_region(region_id),

    observation_date DATE,

    value_numeric DOUBLE PRECISION,
    value_text TEXT,
    value_json JSONB,
    unit TEXT,

    domain TEXT NOT NULL,

    canonical_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CHECK (
        (
            CASE WHEN value_numeric IS NOT NULL THEN 1 ELSE 0 END
            + CASE WHEN value_text IS NOT NULL THEN 1 ELSE 0 END
            + CASE WHEN value_json IS NOT NULL THEN 1 ELSE 0 END
        ) <= 1
    )
);

CREATE INDEX IF NOT EXISTS idx_fact_observation_entity_date
    ON fact_observation(entity_id, observation_date);

CREATE INDEX IF NOT EXISTS idx_fact_observation_parameter_date
    ON fact_observation(parameter_id, observation_date);

CREATE INDEX IF NOT EXISTS idx_fact_observation_region_date
    ON fact_observation(region_id, observation_date);

CREATE TABLE IF NOT EXISTS fact_provenance (
    canonical_fact_id TEXT NOT NULL
        REFERENCES fact_observation(canonical_fact_id)
        ON DELETE CASCADE,
    asset_id TEXT NOT NULL
        REFERENCES dim_document(asset_id),
    source_id TEXT REFERENCES dim_source(source_id),
    evidence_id TEXT NOT NULL,
    validation_score DOUBLE PRECISION,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(canonical_fact_id, asset_id, evidence_id)
);

CREATE INDEX IF NOT EXISTS idx_fact_provenance_asset
    ON fact_provenance(asset_id);

CREATE TABLE IF NOT EXISTS dwh_load_log (
    load_id BIGSERIAL PRIMARY KEY,
    asset_id TEXT,
    source_name TEXT,
    status TEXT NOT NULL,
    canonical_fact_count INTEGER NOT NULL DEFAULT 0,
    loaded_fact_count INTEGER NOT NULL DEFAULT 0,
    loaded_entity_count INTEGER NOT NULL DEFAULT 0,
    message TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);
"""


# Migration from V10.0 where bridge_entity_alias used:
#
# PRIMARY KEY(entity_id, normalized_alias, asset_id)
#
# PostgreSQL makes every PK component NOT NULL, while our model deliberately
# allows asset_id=NULL for registry/global aliases.
MIGRATION_SQL = r"""
DO $$
DECLARE
    pk_name TEXT;
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name = 'bridge_entity_alias'
    ) THEN
        SELECT tc.constraint_name
        INTO pk_name
        FROM information_schema.table_constraints tc
        WHERE tc.table_schema = 'public'
          AND tc.table_name = 'bridge_entity_alias'
          AND tc.constraint_type = 'PRIMARY KEY'
        LIMIT 1;

        IF pk_name IS NOT NULL THEN
            EXECUTE format(
                'ALTER TABLE bridge_entity_alias DROP CONSTRAINT %I',
                pk_name
            );
        END IF;

        ALTER TABLE bridge_entity_alias
            ADD COLUMN IF NOT EXISTS alias_id TEXT;

        ALTER TABLE bridge_entity_alias
            ALTER COLUMN asset_id DROP NOT NULL;

        UPDATE bridge_entity_alias
        SET alias_id =
            'alias_' ||
            substr(
                md5(
                    entity_id || '|' ||
                    normalized_alias || '|' ||
                    COALESCE(asset_id, '')
                ),
                1,
                32
            )
        WHERE alias_id IS NULL;

        ALTER TABLE bridge_entity_alias
            ALTER COLUMN alias_id SET NOT NULL;

        IF NOT EXISTS (
            SELECT 1
            FROM information_schema.table_constraints
            WHERE table_schema = 'public'
              AND table_name = 'bridge_entity_alias'
              AND constraint_type = 'PRIMARY KEY'
        ) THEN
            ALTER TABLE bridge_entity_alias
                ADD CONSTRAINT bridge_entity_alias_pkey
                PRIMARY KEY(alias_id);
        END IF;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_bridge_entity_alias_lookup
    ON bridge_entity_alias(entity_id, normalized_alias);

CREATE INDEX IF NOT EXISTS idx_bridge_entity_alias_asset
    ON bridge_entity_alias(asset_id);

CREATE TABLE IF NOT EXISTS fact_water_quality_summary (
    summary_fact_id TEXT PRIMARY KEY,
    subject_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id),
    parameter_id TEXT NOT NULL REFERENCES dim_parameter(parameter_id),
    subject_granularity TEXT NOT NULL CHECK (subject_granularity = 'WATERBODY_REPORTING_PERIOD'),
    reporting_period_start DATE NOT NULL,
    reporting_period_end DATE NOT NULL,
    period_granularity TEXT NOT NULL CHECK (period_granularity IN ('MONTH','QUARTER')),
    sampling_date DATE,
    value_numeric DOUBLE PRECISION,
    value_text TEXT,
    unit TEXT,
    qualifier TEXT,
    quality_class INTEGER,
    scope_status TEXT NOT NULL CHECK (scope_status = 'BASIN_ENTITY_LINKED'),
    confidence DOUBLE PRECISION NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (reporting_period_end >= reporting_period_start),
    CHECK (sampling_date IS NULL),
    CHECK (quality_class IS NULL OR quality_class BETWEEN 1 AND 5)
);

CREATE INDEX IF NOT EXISTS idx_wq_summary_subject_period
    ON fact_water_quality_summary(subject_entity_id, reporting_period_start, reporting_period_end);
CREATE INDEX IF NOT EXISTS idx_wq_summary_parameter_period
    ON fact_water_quality_summary(parameter_id, reporting_period_start, reporting_period_end);

CREATE TABLE IF NOT EXISTS fact_water_quality_provenance (
    summary_fact_id TEXT NOT NULL REFERENCES fact_water_quality_summary(summary_fact_id) ON DELETE CASCADE,
    asset_id TEXT NOT NULL REFERENCES dim_document(asset_id),
    evidence_id TEXT NOT NULL,
    source_locator JSONB NOT NULL,
    validation_score DOUBLE PRECISION NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(summary_fact_id, asset_id, evidence_id)
);

CREATE INDEX IF NOT EXISTS idx_wq_provenance_asset
    ON fact_water_quality_provenance(asset_id);

-- EO V1: source catalog and derived measurements stay separate from ground
-- observations.  This migration is additive and is executed by dwh init, not
-- by request handlers.
CREATE TABLE IF NOT EXISTS eo_scene (
    scene_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    collection TEXT NOT NULL,
    acquisition_datetime TIMESTAMPTZ NOT NULL,
    spatial_extent JSONB NOT NULL,
    cloud_cover_scene_percent DOUBLE PRECISION,
    source_asset_id TEXT,
    source_url TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    registered_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS eo_processing_run (
    processing_run_id TEXT PRIMARY KEY,
    scene_id TEXT NOT NULL REFERENCES eo_scene(scene_id),
    canonical_entity_id TEXT NOT NULL,
    aoi_spatial_id TEXT NOT NULL,
    aoi_checksum TEXT NOT NULL,
    method_version TEXT NOT NULL,
    parameters_hash TEXT NOT NULL,
    quality_status TEXT NOT NULL,
    blocker_code TEXT,
    provenance JSONB NOT NULL DEFAULT '{}'::jsonb,
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS eo_source_asset (
    eo_asset_id TEXT PRIMARY KEY,
    scene_id TEXT NOT NULL REFERENCES eo_scene(scene_id) ON DELETE CASCADE,
    asset_key TEXT NOT NULL,
    media_type TEXT,
    band_names JSONB NOT NULL DEFAULT '[]'::jsonb,
    storage_uri TEXT,
    source_asset_id TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE(scene_id, asset_key)
);

CREATE TABLE IF NOT EXISTS eo_derived_artifact (
    derived_artifact_id TEXT PRIMARY KEY,
    processing_run_id TEXT NOT NULL REFERENCES eo_processing_run(processing_run_id),
    artifact_type TEXT NOT NULL,
    storage_uri TEXT,
    checksum_sha256 TEXT,
    provenance JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fact_eo_observation (
    observation_id TEXT PRIMARY KEY,
    canonical_entity_id TEXT NOT NULL,
    scene_id TEXT NOT NULL REFERENCES eo_scene(scene_id),
    acquisition_datetime TIMESTAMPTZ NOT NULL,
    aoi_spatial_id TEXT NOT NULL,
    aoi_checksum TEXT NOT NULL,
    metric TEXT NOT NULL,
    value DOUBLE PRECISION,
    unit TEXT NOT NULL,
    measurement_scope TEXT NOT NULL,
    scene_coverage_fraction DOUBLE PRECISION,
    valid_coverage_fraction DOUBLE PRECISION,
    quality_status TEXT NOT NULL,
    scientific_validation_status TEXT NOT NULL,
    source_asset_id TEXT,
    derived_artifact_id TEXT,
    processing_run_id TEXT NOT NULL REFERENCES eo_processing_run(processing_run_id),
    method_version TEXT NOT NULL,
    parameters_hash TEXT NOT NULL,
    definition TEXT NOT NULL,
    denominator TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(scene_id, canonical_entity_id, aoi_checksum, metric, method_version, parameters_hash)
);

CREATE INDEX IF NOT EXISTS idx_eo_observation_entity_time
    ON fact_eo_observation(canonical_entity_id, acquisition_datetime);
CREATE INDEX IF NOT EXISTS idx_eo_observation_metric_quality
    ON fact_eo_observation(metric, quality_status);

CREATE OR REPLACE VIEW vw_eo_water_observations AS
SELECT observation_id, canonical_entity_id, scene_id, acquisition_datetime,
       aoi_spatial_id, aoi_checksum, metric, value, unit,
       measurement_scope, scene_coverage_fraction, valid_coverage_fraction,
       quality_status, scientific_validation_status, source_asset_id,
       derived_artifact_id, processing_run_id, method_version, parameters_hash,
       definition, denominator, created_at
FROM fact_eo_observation
WHERE quality_status = 'USABLE'
  AND scientific_validation_status <> 'INVALIDATED_PROCESSING_PROFILE';

CREATE OR REPLACE VIEW vw_eo_water_observations_audit AS
SELECT observation_id, canonical_entity_id, scene_id, acquisition_datetime,
       aoi_spatial_id, aoi_checksum, metric, value, unit,
       measurement_scope, scene_coverage_fraction, valid_coverage_fraction,
       quality_status, scientific_validation_status, source_asset_id,
       derived_artifact_id, processing_run_id, method_version, parameters_hash,
       definition, denominator, created_at
FROM fact_eo_observation;

CREATE OR REPLACE VIEW vw_eo_entity_coverage AS
SELECT
    e.entity_id AS canonical_entity_id,
    e.canonical_name,
    e.entity_type,
    COUNT(DISTINCT o.scene_id) AS scene_count,
    COUNT(DISTINCT o.processing_run_id) AS processing_run_count,
    COUNT(o.observation_id) FILTER (
        WHERE o.quality_status = 'USABLE'
          AND o.scientific_validation_status <> 'INVALIDATED_PROCESSING_PROFILE'
    ) AS current_observation_count,
    COUNT(DISTINCT o.derived_artifact_id) FILTER (
        WHERE o.quality_status = 'USABLE'
          AND o.scientific_validation_status <> 'INVALIDATED_PROCESSING_PROFILE'
    ) AS current_artifact_count,
    MIN(o.acquisition_datetime) FILTER (WHERE o.quality_status = 'USABLE') AS first_acquisition_datetime,
    MAX(o.acquisition_datetime) FILTER (WHERE o.quality_status = 'USABLE') AS latest_acquisition_datetime
FROM dim_entity e
LEFT JOIN fact_eo_observation o
  ON o.canonical_entity_id = 'https://aiforenergy.kz/id/entity/' || e.entity_id
GROUP BY e.entity_id, e.canonical_name, e.entity_type;

CREATE OR REPLACE VIEW vw_eo_entity_timeline AS
SELECT
    regexp_replace(o.canonical_entity_id, '^.*/', '') AS canonical_entity_id,
    e.canonical_name,
    e.entity_type,
    o.acquisition_datetime,
    o.scene_id,
    o.metric,
    o.value,
    o.unit,
    o.quality_status,
    o.scientific_validation_status,
    o.aoi_spatial_id,
    o.source_asset_id,
    o.derived_artifact_id,
    a.storage_uri AS artifact_storage_uri,
    a.checksum_sha256 AS artifact_checksum_sha256,
    o.processing_run_id,
    o.method_version
FROM fact_eo_observation o
JOIN dim_entity e
  ON e.entity_id = regexp_replace(o.canonical_entity_id, '^.*/', '')
LEFT JOIN eo_derived_artifact a ON a.derived_artifact_id = o.derived_artifact_id
WHERE o.quality_status = 'USABLE'
  AND o.scientific_validation_status <> 'INVALIDATED_PROCESSING_PROFILE';
"""


# National hydrography is additive for both fresh and upgraded installations.
# Version IDs retain source lineage while stable basin/source IDs remain
# directly filterable by application queries.
HYDROGRAPHY_SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS dim_water_basin (
    basin_version_id TEXT PRIMARY KEY,
    basin_id TEXT NOT NULL,
    basin_name TEXT NOT NULL,
    aliases JSONB NOT NULL DEFAULT '[]'::jsonb,
    geometry_json JSONB NOT NULL,
    publication_id TEXT NOT NULL,
    source_asset_id TEXT NOT NULL,
    source_checksum TEXT NOT NULL,
    source_version TEXT NOT NULL,
    valid_from DATE,
    valid_to DATE,
    publication_status TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(source_asset_id, source_version, basin_id)
);

CREATE INDEX IF NOT EXISTS idx_water_basin_current
    ON dim_water_basin(basin_id, is_active, publication_status);
CREATE INDEX IF NOT EXISTS idx_water_basin_source
    ON dim_water_basin(source_asset_id, source_version);

CREATE TABLE IF NOT EXISTS dim_hydro_reference_feature (
    reference_feature_id TEXT PRIMARY KEY,
    source_feature_id TEXT NOT NULL,
    feature_type TEXT NOT NULL,
    feature_name TEXT,
    geometry_json JSONB NOT NULL,
    geometry_crs TEXT NOT NULL DEFAULT 'EPSG:4326',
    publication_id TEXT NOT NULL,
    source_asset_id TEXT NOT NULL,
    source_checksum TEXT NOT NULL,
    source_version TEXT NOT NULL,
    valid_from DATE,
    valid_to DATE,
    publication_status TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    identity_status TEXT NOT NULL,
    replaces_reference_feature_id TEXT
        REFERENCES dim_hydro_reference_feature(reference_feature_id),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(source_asset_id, source_version, source_feature_id)
);

CREATE INDEX IF NOT EXISTS idx_hydro_reference_type_source
    ON dim_hydro_reference_feature(feature_type, source_asset_id, source_feature_id);
CREATE INDEX IF NOT EXISTS idx_hydro_reference_current
    ON dim_hydro_reference_feature(is_active, publication_status);

CREATE TABLE IF NOT EXISTS bridge_hydro_feature_basin (
    reference_feature_id TEXT NOT NULL
        REFERENCES dim_hydro_reference_feature(reference_feature_id) ON DELETE CASCADE,
    basin_version_id TEXT NOT NULL
        REFERENCES dim_water_basin(basin_version_id),
    basin_id TEXT NOT NULL,
    overlap_ratio DOUBLE PRECISION NOT NULL,
    spatial_predicate TEXT NOT NULL,
    ambiguous BOOLEAN NOT NULL DEFAULT FALSE,
    evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(reference_feature_id, basin_version_id),
    CHECK (overlap_ratio >= 0 AND overlap_ratio <= 1)
);

CREATE INDEX IF NOT EXISTS idx_hydro_feature_basin
    ON bridge_hydro_feature_basin(basin_id, reference_feature_id);

CREATE TABLE IF NOT EXISTS bridge_hydro_feature_entity (
    reference_feature_id TEXT NOT NULL
        REFERENCES dim_hydro_reference_feature(reference_feature_id) ON DELETE CASCADE,
    entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id),
    relation TEXT NOT NULL,
    evidence_type TEXT NOT NULL,
    evidence_method TEXT NOT NULL,
    source_asset_id TEXT NOT NULL,
    source_checksum TEXT NOT NULL,
    valid_from DATE,
    valid_to DATE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(reference_feature_id, entity_id, relation)
);

CREATE INDEX IF NOT EXISTS idx_hydro_feature_entity
    ON bridge_hydro_feature_entity(entity_id, reference_feature_id);

CREATE TABLE IF NOT EXISTS fact_hydro_reach_edge (
    edge_id TEXT PRIMARY KEY,
    upstream_reference_feature_id TEXT NOT NULL
        REFERENCES dim_hydro_reference_feature(reference_feature_id),
    downstream_reference_feature_id TEXT NOT NULL
        REFERENCES dim_hydro_reference_feature(reference_feature_id),
    relation TEXT NOT NULL,
    evidence_type TEXT NOT NULL,
    evidence_method TEXT NOT NULL,
    source_asset_id TEXT NOT NULL,
    source_checksum TEXT NOT NULL,
    source_version TEXT NOT NULL,
    valid_from DATE,
    valid_to DATE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(upstream_reference_feature_id, downstream_reference_feature_id, relation)
);

CREATE INDEX IF NOT EXISTS idx_hydro_reach_upstream
    ON fact_hydro_reach_edge(upstream_reference_feature_id);
CREATE INDEX IF NOT EXISTS idx_hydro_reach_downstream
    ON fact_hydro_reach_edge(downstream_reference_feature_id);

CREATE OR REPLACE VIEW vw_kz_reference_hydrography AS
WITH active_features AS (
    SELECT *
    FROM dim_hydro_reference_feature
    WHERE is_active = TRUE
      AND publication_status = 'VALIDATED'
)
SELECT
    r.reference_feature_id, r.source_feature_id, r.feature_type,
    r.feature_name, r.geometry_json, r.geometry_crs, r.publication_id,
    r.source_asset_id, r.source_checksum, r.source_version,
    r.valid_from, r.valid_to, r.identity_status,
    COALESCE(
        array_agg(DISTINCT b.basin_id) FILTER (WHERE b.basin_id IS NOT NULL),
        ARRAY[]::TEXT[]
    ) AS basin_ids,
    COALESCE(
        array_agg(DISTINCT e.entity_id) FILTER (WHERE e.entity_id IS NOT NULL),
        ARRAY[]::TEXT[]
    ) AS canonical_entity_ids
FROM active_features r
LEFT JOIN bridge_hydro_feature_basin b
  ON b.reference_feature_id = r.reference_feature_id
LEFT JOIN bridge_hydro_feature_entity e
  ON e.reference_feature_id = r.reference_feature_id
GROUP BY
    r.reference_feature_id, r.source_feature_id, r.feature_type,
    r.feature_name, r.geometry_json, r.geometry_crs, r.publication_id,
    r.source_asset_id, r.source_checksum, r.source_version,
    r.valid_from, r.valid_to, r.identity_status;

CREATE OR REPLACE VIEW vw_kz_hydro_entity_coverage AS
SELECT
    e.entity_id, e.canonical_name, e.entity_type,
    COUNT(DISTINCT link.reference_feature_id) AS reference_feature_count,
    COALESCE(
        array_agg(DISTINCT basin.basin_id)
            FILTER (WHERE basin.basin_id IS NOT NULL),
        ARRAY[]::TEXT[]
    ) AS basin_ids,
    COUNT(DISTINCT observation.canonical_fact_id) AS observation_count
FROM dim_entity e
JOIN bridge_hydro_feature_entity link ON link.entity_id = e.entity_id
JOIN dim_hydro_reference_feature feature
  ON feature.reference_feature_id = link.reference_feature_id
 AND feature.is_active = TRUE
 AND feature.publication_status = 'VALIDATED'
LEFT JOIN bridge_hydro_feature_basin basin
  ON basin.reference_feature_id = feature.reference_feature_id
LEFT JOIN fact_observation observation ON observation.entity_id = e.entity_id
GROUP BY e.entity_id, e.canonical_name, e.entity_type;
"""

SCHEMA_SQL = SCHEMA_SQL + HYDROGRAPHY_SCHEMA_SQL
MIGRATION_SQL = MIGRATION_SQL + HYDROGRAPHY_SCHEMA_SQL


FORECAST_SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS dim_forecast_model (
    model_id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    provider TEXT NOT NULL,
    source_url TEXT NOT NULL,
    cycles_utc INTEGER[] NOT NULL,
    spatial_resolution_degrees DOUBLE PRECISION NOT NULL,
    licence TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS dim_forecast_variable (
    model_id TEXT NOT NULL REFERENCES dim_forecast_model(model_id),
    variable_id TEXT NOT NULL,
    label TEXT NOT NULL,
    kind TEXT NOT NULL,
    canonical_units TEXT NOT NULL,
    levels TEXT[] NOT NULL,
    accumulation BOOLEAN NOT NULL DEFAULT FALSE,
    explicit_lightning BOOLEAN NOT NULL DEFAULT FALSE,
    description TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(model_id, variable_id)
);

CREATE TABLE IF NOT EXISTS fact_forecast_run (
    run_id TEXT PRIMARY KEY,
    model_id TEXT NOT NULL REFERENCES dim_forecast_model(model_id),
    run_time TIMESTAMPTZ NOT NULL,
    discovered_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('discovered','partial','complete','failed','retired')),
    available_from TIMESTAMPTZ NOT NULL,
    available_to TIMESTAMPTZ NOT NULL,
    lead_hours INTEGER[] NOT NULL,
    variable_ids TEXT[] NOT NULL,
    gaps INTEGER[] NOT NULL DEFAULT ARRAY[]::INTEGER[],
    source_url TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(model_id, run_time)
);

CREATE INDEX IF NOT EXISTS idx_forecast_run_model_time
    ON fact_forecast_run(model_id, run_time DESC);
CREATE INDEX IF NOT EXISTS idx_forecast_run_status
    ON fact_forecast_run(model_id, status, run_time DESC);

CREATE TABLE IF NOT EXISTS fact_forecast_artifact (
    artifact_id TEXT PRIMARY KEY,
    asset_id TEXT NOT NULL,
    run_id TEXT NOT NULL REFERENCES fact_forecast_run(run_id) ON DELETE CASCADE,
    model_id TEXT NOT NULL,
    variable_id TEXT NOT NULL,
    level TEXT NOT NULL,
    valid_time TIMESTAMPTZ NOT NULL,
    artifact_uri TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    artifact_format TEXT NOT NULL,
    processing_profile TEXT NOT NULL,
    canonical_units TEXT NOT NULL,
    source_units TEXT NOT NULL,
    source_url TEXT NOT NULL,
    extent JSONB,
    statistics JSONB NOT NULL DEFAULT '{}'::jsonb,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY(model_id, variable_id)
        REFERENCES dim_forecast_variable(model_id, variable_id),
    UNIQUE(run_id, variable_id, level, valid_time, processing_profile)
);

CREATE INDEX IF NOT EXISTS idx_forecast_artifact_lookup
    ON fact_forecast_artifact(run_id, variable_id, level, valid_time);

CREATE OR REPLACE VIEW vw_forecast_run_capabilities AS
SELECT
    r.run_id, r.model_id, m.label AS model_label, m.provider,
    r.run_time, r.discovered_at, r.status, r.available_from, r.available_to,
    r.lead_hours, r.variable_ids, r.gaps, m.spatial_resolution_degrees,
    r.source_url, r.metadata,
    COUNT(a.artifact_id) AS artifact_count,
    MAX(a.updated_at) AS artifacts_updated_at
FROM fact_forecast_run r
JOIN dim_forecast_model m ON m.model_id = r.model_id
LEFT JOIN fact_forecast_artifact a ON a.run_id = r.run_id
GROUP BY r.run_id, m.label, m.provider, m.spatial_resolution_degrees;

CREATE OR REPLACE VIEW vw_latest_forecast_runs AS
WITH ranked AS (
    SELECT c.*,
           ROW_NUMBER() OVER (PARTITION BY model_id ORDER BY run_time DESC) AS latest_rank,
           ROW_NUMBER() OVER (PARTITION BY model_id, status ORDER BY run_time DESC) AS state_rank
    FROM vw_forecast_run_capabilities c
)
SELECT * FROM ranked
WHERE latest_rank = 1 OR (status = 'complete' AND state_rank = 1);
"""

SCHEMA_SQL = SCHEMA_SQL + FORECAST_SCHEMA_SQL
MIGRATION_SQL = MIGRATION_SQL + FORECAST_SCHEMA_SQL


SATELLITE_PRODUCT_SCHEMA_SQL = r"""
CREATE OR REPLACE VIEW vw_satellite_products AS
SELECT
    artifact.derived_artifact_id,
    artifact.artifact_type,
    artifact.storage_uri AS artifact_storage_uri,
    artifact.checksum_sha256 AS artifact_checksum_sha256,
    artifact.provenance AS artifact_provenance,
    run.processing_run_id,
    run.method_version,
    run.parameters_hash,
    run.quality_status,
    run.blocker_code,
    run.provenance AS run_provenance,
    run.canonical_entity_id,
    entity.entity_id,
    entity.canonical_name,
    entity.status AS entity_status,
    run.aoi_spatial_id,
    run.aoi_checksum,
    scene.scene_id,
    scene.provider,
    scene.collection,
    scene.acquisition_datetime,
    scene.spatial_extent,
    scene.cloud_cover_scene_percent,
    scene.source_asset_id,
    scene.source_url,
    observation.observation_id,
    observation.metric,
    observation.value,
    observation.unit,
    observation.measurement_scope,
    observation.scene_coverage_fraction,
    observation.valid_coverage_fraction,
    observation.scientific_validation_status,
    observation.definition,
    observation.denominator
FROM eo_derived_artifact artifact
JOIN eo_processing_run run
  ON run.processing_run_id = artifact.processing_run_id
JOIN eo_scene scene ON scene.scene_id = run.scene_id
LEFT JOIN fact_eo_observation observation
  ON observation.derived_artifact_id = artifact.derived_artifact_id
 AND observation.processing_run_id = run.processing_run_id
LEFT JOIN dim_entity entity
  ON entity.entity_id = regexp_replace(run.canonical_entity_id, '^.*/', '');
"""

SCHEMA_SQL = SCHEMA_SQL + SATELLITE_PRODUCT_SCHEMA_SQL
MIGRATION_SQL = MIGRATION_SQL + SATELLITE_PRODUCT_SCHEMA_SQL
