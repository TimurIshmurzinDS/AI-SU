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

MIGRATION_SQL = MIGRATION_SQL + SATELLITE_PRODUCT_SCHEMA_SQL


WEATHER_ML_SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS dim_weather_ml_station (
    station_id TEXT PRIMARY KEY,
    wmo_id TEXT,
    station_name TEXT NOT NULL,
    region_ru TEXT NOT NULL,
    macro_region TEXT NOT NULL,
    source_network TEXT NOT NULL,
    in_balkhash_alakol_basin BOOLEAN NOT NULL DEFAULT FALSE,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    elevation_m DOUBLE PRECISION,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_weather_ml_station_region
    ON dim_weather_ml_station(region_ru, macro_region);

CREATE TABLE IF NOT EXISTS fact_weather_ml_daily_observation (
    station_id TEXT NOT NULL REFERENCES dim_weather_ml_station(station_id) ON DELETE CASCADE,
    obs_date DATE NOT NULL,
    tavg_c DOUBLE PRECISION,
    tmin_c DOUBLE PRECISION,
    tmax_c DOUBLE PRECISION,
    prcp_mm DOUBLE PRECISION,
    wspd_ms DOUBLE PRECISION,
    pres_hpa DOUBLE PRECISION,
    rhum_evening_pct DOUBLE PRECISION,
    dwpt_evening_c DOUBLE PRECISION,
    wmo_coco_evening INTEGER,
    PRIMARY KEY (station_id, obs_date)
);

CREATE INDEX IF NOT EXISTS idx_weather_ml_obs_date
    ON fact_weather_ml_daily_observation(obs_date DESC);

CREATE TABLE IF NOT EXISTS fact_weather_ml_forecast_daily (
    run_id TEXT NOT NULL,
    model_version TEXT NOT NULL,
    station_id TEXT NOT NULL REFERENCES dim_weather_ml_station(station_id) ON DELETE CASCADE,
    base_date DATE NOT NULL,
    valid_date_24h DATE NOT NULL,
    tavg_24h_c DOUBLE PRECISION,
    tavg_48h_c DOUBLE PRECISION,
    tavg_72h_c DOUBLE PRECISION,
    tmin_24h_c DOUBLE PRECISION,
    tmax_24h_c DOUBLE PRECISION,
    wspd_24h_ms DOUBLE PRECISION,
    pres_24h_hpa DOUBLE PRECISION,
    rhum_24h_pct DOUBLE PRECISION,
    dwpt_24h_c DOUBLE PRECISION,
    prcp_24h_mm DOUBLE PRECISION,
    precip_phase_24h TEXT,
    p_dry DOUBLE PRECISION,
    p_rain DOUBLE PRECISION,
    p_sleet DOUBLE PRECISION,
    p_snow DOUBLE PRECISION,
    sky_state_24h TEXT,
    p_sky_clear DOUBLE PRECISION,
    p_sky_cloudy DOUBLE PRECISION,
    p_sky_wet_fog DOUBLE PRECISION,
    p_frost DOUBLE PRECISION,
    p_precip_01mm DOUBLE PRECISION,
    p_heavy_precip_5mm DOUBLE PRECISION,
    p_strong_wind_10ms DOUBLE PRECISION,
    p_heat_30c DOUBLE PRECISION,
    p_heat_35c DOUBLE PRECISION,
    p_cold_m20c DOUBLE PRECISION,
    p_cold_m25c DOUBLE PRECISION,
    p_fog DOUBLE PRECISION,
    p_icing DOUBLE PRECISION,
    p_blizzard DOUBLE PRECISION,
    p_gale_15ms DOUBLE PRECISION,
    alert_count INTEGER NOT NULL DEFAULT 0,
    active_alerts JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (run_id, station_id)
);

CREATE INDEX IF NOT EXISTS idx_weather_ml_forecast_valid_date
    ON fact_weather_ml_forecast_daily(valid_date_24h DESC, station_id);

CREATE TABLE IF NOT EXISTS fact_weather_ml_benchmark_metric (
    metric_key TEXT PRIMARY KEY,
    model_version TEXT NOT NULL,
    benchmark_suite TEXT NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE OR REPLACE VIEW vw_latest_weather_ml_forecasts AS
WITH latest_run AS (
    SELECT run_id
    FROM fact_weather_ml_forecast_daily
    ORDER BY valid_date_24h DESC, updated_at DESC
    LIMIT 1
)
SELECT
    f.run_id,
    f.model_version,
    s.station_id,
    s.station_name,
    s.region_ru,
    s.macro_region,
    s.source_network,
    s.in_balkhash_alakol_basin,
    s.latitude,
    s.longitude,
    s.elevation_m,
    f.base_date,
    f.valid_date_24h,
    f.tavg_24h_c,
    f.tavg_48h_c,
    f.tavg_72h_c,
    f.tmin_24h_c,
    f.tmax_24h_c,
    f.wspd_24h_ms,
    f.pres_24h_hpa,
    f.rhum_24h_pct,
    f.dwpt_24h_c,
    f.prcp_24h_mm,
    f.precip_phase_24h,
    f.p_rain,
    f.p_sleet,
    f.p_snow,
    f.sky_state_24h,
    f.p_frost,
    f.p_precip_01mm,
    f.p_heavy_precip_5mm,
    f.p_strong_wind_10ms,
    f.p_heat_30c,
    f.p_cold_m20c,
    f.p_fog,
    f.p_icing,
    f.p_blizzard,
    f.p_gale_15ms,
    f.alert_count,
    f.active_alerts
FROM fact_weather_ml_forecast_daily f
JOIN latest_run lr ON lr.run_id = f.run_id
JOIN dim_weather_ml_station s ON s.station_id = f.station_id;

CREATE OR REPLACE VIEW vw_weather_ml_active_alerts AS
SELECT
    station_id,
    station_name,
    region_ru,
    macro_region,
    valid_date_24h,
    tavg_24h_c,
    precip_phase_24h,
    alert_count,
    active_alerts
FROM vw_latest_weather_ml_forecasts
WHERE alert_count > 0
ORDER BY alert_count DESC, region_ru, station_name;
"""

SCHEMA_SQL = SCHEMA_SQL + WEATHER_ML_SCHEMA_SQL
MIGRATION_SQL = MIGRATION_SQL + WEATHER_ML_SCHEMA_SQL


# ==============================================================================
# HYDROPOWER POTENTIAL ENGINE v3 (4-TIER NESTED ASSESSMENT & LIVE FORECAST)
# ==============================================================================
HYDROPOWER_POTENTIAL_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fact_hydropower_potential_assessment (
    assessment_id BIGSERIAL PRIMARY KEY,
    run_timestamp_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    plant_id VARCHAR(128) NOT NULL,
    slug VARCHAR(64) NOT NULL,
    name_ru TEXT NOT NULL,
    river_name VARCHAR(128),
    status VARCHAR(32) NOT NULL,
    turbine_type VARCHAR(32) NOT NULL,
    intake_type VARCHAR(32) NOT NULL,
    installed_capacity_mw DOUBLE PRECISION NOT NULL,
    gross_head_m DOUBLE PRECISION NOT NULL,
    env_flow_fraction DOUBLE PRECISION NOT NULL DEFAULT 0.20,
    climate_delta_t_c DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    climate_precip_pct DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    tier1_gross_gwh DOUBLE PRECISION NOT NULL,
    tier2_technical_gwh DOUBLE PRECISION NOT NULL,
    tier3_lcoe_usd_kwh DOUBLE PRECISION,
    tier3_capex_mln_usd DOUBLE PRECISION,
    tier3_economically_viable BOOLEAN,
    tier4_sustainable_gwh DOUBLE PRECISION NOT NULL,
    firm_power_p90_mw DOUBLE PRECISION NOT NULL,
    capacity_factor_pct DOUBLE PRECISION NOT NULL,
    avoided_co2_kt_yr DOUBLE PRECISION NOT NULL,
    observed_mean_gwh DOUBLE PRECISION,
    validation_error_pct DOUBLE PRECISION,
    payload_json JSONB NOT NULL,
    UNIQUE (plant_id, env_flow_fraction, climate_delta_t_c, climate_precip_pct)
);

CREATE TABLE IF NOT EXISTS fact_hydropower_forecast_daily (
    forecast_id BIGSERIAL PRIMARY KEY,
    weather_run_id VARCHAR(128) NOT NULL,
    plant_id VARCHAR(128) NOT NULL,
    valid_date_24h DATE NOT NULL,
    lead_hours INTEGER NOT NULL,
    station_tavg_c DOUBLE PRECISION,
    catchment_tavg_c DOUBLE PRECISION,
    snowmelt_mm_day DOUBLE PRECISION,
    rain_runoff_mm_day DOUBLE PRECISION,
    evaporation_mm_day DOUBLE PRECISION,
    forecast_inflow_m3_s DOUBLE PRECISION NOT NULL,
    turbine_flow_m3_s DOUBLE PRECISION NOT NULL,
    active_units INTEGER,
    forecast_power_mw DOUBLE PRECISION NOT NULL,
    power_ci_low_mw DOUBLE PRECISION,
    power_ci_high_mw DOUBLE PRECISION,
    forecast_daily_energy_mwh DOUBLE PRECISION NOT NULL,
    delta_vs_seasonal_pct DOUBLE PRECISION,
    dispatch_regime_ru TEXT,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (weather_run_id, plant_id, lead_hours)
);

CREATE OR REPLACE VIEW vw_latest_hydropower_potential AS
SELECT DISTINCT ON (plant_id)
    plant_id,
    slug,
    name_ru,
    river_name,
    status,
    turbine_type,
    intake_type,
    installed_capacity_mw,
    gross_head_m,
    tier1_gross_gwh,
    tier2_technical_gwh,
    tier3_lcoe_usd_kwh,
    tier3_economically_viable,
    tier4_sustainable_gwh,
    firm_power_p90_mw,
    capacity_factor_pct,
    avoided_co2_kt_yr,
    observed_mean_gwh,
    validation_error_pct,
    run_timestamp_utc
FROM fact_hydropower_potential_assessment
WHERE climate_delta_t_c = 0.0 AND climate_precip_pct = 0.0
ORDER BY plant_id, run_timestamp_utc DESC;
"""

SCHEMA_SQL = SCHEMA_SQL + HYDROPOWER_POTENTIAL_SCHEMA_SQL
MIGRATION_SQL = MIGRATION_SQL + HYDROPOWER_POTENTIAL_SCHEMA_SQL


# ==============================================================================
# WATER-ENERGY OPTIMIZATION MARTS, DATA QUALITY AUDIT & COMPOSITE INDEXES
# ==============================================================================
HYDROPOWER_OPTIMIZATION_AND_DWH_UPGRADE_SQL = """
CREATE TABLE IF NOT EXISTS fact_reservoir_optimization_run (
    opt_run_id BIGSERIAL PRIMARY KEY,
    run_timestamp_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    plant_id VARCHAR(128) NOT NULL,
    slug VARCHAR(64) NOT NULL,
    water_priority_lambda DOUBLE PRECISION NOT NULL,
    strict_zero_extra_evap BOOLEAN NOT NULL DEFAULT FALSE,
    env_flow_fraction DOUBLE PRECISION NOT NULL DEFAULT 0.20,
    climate_delta_t_c DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    climate_precip_pct DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    baseline_annual_gwh DOUBLE PRECISION NOT NULL,
    optimized_annual_gwh DOUBLE PRECISION NOT NULL,
    energy_gain_gwh DOUBLE PRECISION NOT NULL,
    energy_gain_pct DOUBLE PRECISION NOT NULL,
    head_gain_m DOUBLE PRECISION,
    evap_saved_mcm_yr DOUBLE PRECISION NOT NULL,
    storage_change_mcm DOUBLE PRECISION NOT NULL,
    specific_water_baseline_m3_kwh DOUBLE PRECISION,
    specific_water_optimized_m3_kwh DOUBLE PRECISION,
    zero_net_storage_depletion BOOLEAN NOT NULL,
    ecological_flow_satisfied BOOLEAN NOT NULL,
    extra_avoided_co2_kt_yr DOUBLE PRECISION NOT NULL,
    payload_json JSONB NOT NULL,
    UNIQUE (plant_id, water_priority_lambda, strict_zero_extra_evap, env_flow_fraction, climate_delta_t_c, climate_precip_pct)
);

CREATE TABLE IF NOT EXISTS fact_reservoir_optimization_monthly (
    opt_month_id BIGSERIAL PRIMARY KEY,
    plant_id VARCHAR(128) NOT NULL,
    water_priority_lambda DOUBLE PRECISION NOT NULL,
    month_num INTEGER NOT NULL CHECK (month_num BETWEEN 1 AND 12),
    inflow_m3_s DOUBLE PRECISION NOT NULL,
    baseline_release_m3_s DOUBLE PRECISION NOT NULL,
    optimized_release_m3_s DOUBLE PRECISION NOT NULL,
    optimized_storage_end_mcm DOUBLE PRECISION NOT NULL,
    optimized_water_level_m DOUBLE PRECISION NOT NULL,
    optimized_evap_loss_mcm DOUBLE PRECISION NOT NULL,
    baseline_power_mw DOUBLE PRECISION NOT NULL,
    optimized_power_mw DOUBLE PRECISION NOT NULL,
    active_units INTEGER NOT NULL,
    updated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (plant_id, water_priority_lambda, month_num)
);

CREATE TABLE IF NOT EXISTS fact_basin_milp_portfolio (
    portfolio_id BIGSERIAL PRIMARY KEY,
    run_timestamp_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    budget_mln_usd DOUBLE PRECISION NOT NULL,
    max_lcoe_usd_kwh DOUBLE PRECISION NOT NULL,
    max_extra_evap_mcm_yr DOUBLE PRECISION NOT NULL,
    selected_count INTEGER NOT NULL,
    added_capacity_mw DOUBLE PRECISION NOT NULL,
    added_annual_energy_gwh DOUBLE PRECISION NOT NULL,
    total_capex_mln_usd DOUBLE PRECISION NOT NULL,
    portfolio_weighted_lcoe_usd_kwh DOUBLE PRECISION,
    extra_evap_mcm_yr DOUBLE PRECISION NOT NULL,
    added_avoided_co2_kt_yr DOUBLE PRECISION NOT NULL,
    selected_projects_json JSONB NOT NULL,
    UNIQUE (budget_mln_usd, max_lcoe_usd_kwh, max_extra_evap_mcm_yr)
);

CREATE TABLE IF NOT EXISTS fact_dwh_data_quality_audit (
    audit_id BIGSERIAL PRIMARY KEY,
    audited_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dataset_name VARCHAR(128) NOT NULL,
    layer_name VARCHAR(64) NOT NULL,
    record_count BIGINT NOT NULL,
    null_value_cells BIGINT NOT NULL DEFAULT 0,
    duplicate_key_count BIGINT NOT NULL DEFAULT 0,
    outlier_count BIGINT NOT NULL DEFAULT 0,
    completeness_pct DOUBLE PRECISION NOT NULL,
    quality_status VARCHAR(32) NOT NULL,
    issues_json JSONB NOT NULL DEFAULT '[]'::jsonb
);

CREATE OR REPLACE VIEW vw_water_energy_optimization_summary AS
SELECT DISTINCT ON (r.plant_id)
    r.plant_id,
    r.slug,
    r.water_priority_lambda,
    r.strict_zero_extra_evap,
    r.baseline_annual_gwh,
    r.optimized_annual_gwh,
    r.energy_gain_gwh,
    r.energy_gain_pct,
    r.evap_saved_mcm_yr,
    r.storage_change_mcm,
    r.specific_water_baseline_m3_kwh,
    r.specific_water_optimized_m3_kwh,
    r.zero_net_storage_depletion,
    r.ecological_flow_satisfied,
    r.extra_avoided_co2_kt_yr,
    r.run_timestamp_utc
FROM fact_reservoir_optimization_run r
ORDER BY r.plant_id, r.run_timestamp_utc DESC;

CREATE OR REPLACE VIEW vw_dwh_data_quality_latest AS
SELECT DISTINCT ON (dataset_name)
    dataset_name,
    layer_name,
    record_count,
    null_value_cells,
    duplicate_key_count,
    outlier_count,
    completeness_pct,
    quality_status,
    audited_at_utc
FROM fact_dwh_data_quality_audit
ORDER BY dataset_name, audited_at_utc DESC;

CREATE INDEX IF NOT EXISTS idx_hp_assess_plant_ts
    ON fact_hydropower_potential_assessment (plant_id, run_timestamp_utc DESC);
CREATE INDEX IF NOT EXISTS idx_hp_fcst_plant_date
    ON fact_hydropower_forecast_daily (plant_id, valid_date_24h DESC, lead_hours);
CREATE INDEX IF NOT EXISTS idx_res_opt_plant_lambda
    ON fact_reservoir_optimization_run (plant_id, water_priority_lambda, run_timestamp_utc DESC);
CREATE INDEX IF NOT EXISTS idx_dwh_dq_dataset_ts
    ON fact_dwh_data_quality_audit (dataset_name, audited_at_utc DESC);
"""

SCHEMA_SQL = SCHEMA_SQL + HYDROPOWER_OPTIMIZATION_AND_DWH_UPGRADE_SQL
MIGRATION_SQL = MIGRATION_SQL + HYDROPOWER_OPTIMIZATION_AND_DWH_UPGRADE_SQL


# ==============================================================================
# DWH STAR-SCHEMA MODERNIZATION: HPP PASSPORTS, BATHYMETRY, 25YR NORMALS & TWIN
# ==============================================================================
DWH_HYDROPOWER_MODERNIZATION_SQL = """
CREATE TABLE IF NOT EXISTS dim_hpp_engineering_passport (
    plant_id VARCHAR(128) PRIMARY KEY,
    slug VARCHAR(64) NOT NULL UNIQUE,
    operator_name TEXT NOT NULL,
    commissioning_year INTEGER,
    last_modernization_year INTEGER,
    turbine_model TEXT NOT NULL,
    num_units INTEGER NOT NULL,
    unit_rated_mw DOUBLE PRECISION NOT NULL,
    kegoc_dispatch_role TEXT,
    technical_availability DOUBLE PRECISION NOT NULL DEFAULT 0.95,
    sediment_erosion_factor DOUBLE PRECISION NOT NULL DEFAULT 0.985,
    hydropeaking_loss_factor DOUBLE PRECISION NOT NULL DEFAULT 0.99,
    safe_max_level_m_baltic DOUBLE PRECISION,
    min_operating_level_m_baltic DOUBLE PRECISION,
    irrigation_downstream_note TEXT,
    updated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS dim_reservoir_bathymetry_curve (
    curve_id BIGSERIAL PRIMARY KEY,
    plant_id VARCHAR(128) NOT NULL REFERENCES dim_hpp_engineering_passport(plant_id) ON DELETE CASCADE,
    level_m_baltic DOUBLE PRECISION NOT NULL,
    storage_mcm DOUBLE PRECISION NOT NULL,
    surface_area_km2 DOUBLE PRECISION NOT NULL,
    UNIQUE (plant_id, level_m_baltic)
);

CREATE TABLE IF NOT EXISTS fact_basin_climate_hydrology_normals (
    normal_id BIGSERIAL PRIMARY KEY,
    basin_code VARCHAR(64) NOT NULL DEFAULT 'ili_balkhash',
    elevation_belt VARCHAR(32) NOT NULL,
    month_num INTEGER NOT NULL CHECK (month_num BETWEEN 1 AND 12),
    period_label VARCHAR(32) NOT NULL DEFAULT '2000-2025',
    stations_used INTEGER NOT NULL,
    tavg_c DOUBLE PRECISION NOT NULL,
    tmin_c DOUBLE PRECISION,
    tmax_c DOUBLE PRECISION,
    prcp_mm DOUBLE PRECISION NOT NULL,
    wspd_ms DOUBLE PRECISION,
    dry_p10_runoff_mult DOUBLE PRECISION,
    median_p50_runoff_mult DOUBLE PRECISION,
    wet_p90_runoff_mult DOUBLE PRECISION,
    updated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (basin_code, elevation_belt, month_num, period_label)
);

CREATE OR REPLACE VIEW vw_hpp_full_digital_twin AS
SELECT
    p.plant_id,
    p.slug,
    a.name_ru,
    a.river_name,
    a.status,
    p.operator_name,
    p.commissioning_year,
    p.last_modernization_year,
    p.turbine_model,
    p.num_units,
    p.unit_rated_mw,
    a.installed_capacity_mw,
    a.gross_head_m,
    a.intake_type,
    p.technical_availability,
    p.sediment_erosion_factor,
    p.hydropeaking_loss_factor,
    p.safe_max_level_m_baltic,
    a.tier1_gross_gwh,
    a.tier2_technical_gwh,
    a.tier3_lcoe_usd_kwh,
    a.tier4_sustainable_gwh,
    ROUND((a.tier4_sustainable_gwh * p.technical_availability * p.sediment_erosion_factor * p.hydropeaking_loss_factor)::numeric, 2) AS asset_adjusted_gwh,
    a.firm_power_p90_mw,
    a.capacity_factor_pct,
    a.avoided_co2_kt_yr,
    a.observed_mean_gwh,
    a.validation_error_pct,
    o.optimized_annual_gwh,
    o.energy_gain_gwh AS slsqp_energy_gain_gwh,
    o.evap_saved_mcm_yr,
    o.zero_net_storage_depletion,
    p.kegoc_dispatch_role,
    a.run_timestamp_utc
FROM dim_hpp_engineering_passport p
LEFT JOIN vw_latest_hydropower_potential a ON a.plant_id = p.plant_id
LEFT JOIN vw_water_energy_optimization_summary o ON o.plant_id = p.plant_id
ORDER BY a.installed_capacity_mw DESC NULLS LAST;

CREATE INDEX IF NOT EXISTS idx_bathymetry_plant_level
    ON dim_reservoir_bathymetry_curve (plant_id, level_m_baltic);
CREATE INDEX IF NOT EXISTS idx_climate_normals_belt_month
    ON fact_basin_climate_hydrology_normals (basin_code, elevation_belt, month_num);
"""

SCHEMA_SQL = SCHEMA_SQL + DWH_HYDROPOWER_MODERNIZATION_SQL
MIGRATION_SQL = MIGRATION_SQL + DWH_HYDROPOWER_MODERNIZATION_SQL
