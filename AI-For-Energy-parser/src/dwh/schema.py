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
"""
