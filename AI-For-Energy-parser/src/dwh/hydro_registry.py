from __future__ import annotations

import json
import re

from src.dwh.config import DWHConfig
from src.dwh.db import connect


SOURCE_NAME = "kz-renewable-registry-hydro"


SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS dim_hydro_registry_contact (
        station_entity_id TEXT PRIMARY KEY
            REFERENCES dim_entity(entity_id)
            ON DELETE CASCADE,
        organization_entity_id TEXT
            REFERENCES dim_entity(entity_id)
            ON DELETE SET NULL,
        bin TEXT,
        phones JSONB NOT NULL DEFAULT '[]'::jsonb,
        phone_parse_warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
        emails JSONB NOT NULL DEFAULT '[]'::jsonb,
        administrative_address TEXT,
        postal_address TEXT,
        region_name TEXT,
        district_name TEXT,
        raw_contact_text TEXT,
        raw_email_text TEXT,
        source_name TEXT NOT NULL,
        source_sheet TEXT,
        source_row INTEGER,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    ALTER TABLE dim_hydro_registry_contact
    ADD COLUMN IF NOT EXISTS
        phone_parse_warnings JSONB
        NOT NULL DEFAULT '[]'::jsonb
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_hydro_registry_contact_bin
        ON dim_hydro_registry_contact(bin)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_hydro_registry_contact_org
        ON dim_hydro_registry_contact(organization_entity_id)
    """,
    """
    CREATE TABLE IF NOT EXISTS fact_hydropower_generation_quarterly (
        station_entity_id TEXT NOT NULL
            REFERENCES dim_entity(entity_id)
            ON DELETE CASCADE,
        year INTEGER NOT NULL,
        quarter INTEGER NOT NULL,
        generation_value DOUBLE PRECISION,
        generation_value_raw TEXT,
        generation_unit TEXT,
        unit_status TEXT NOT NULL DEFAULT 'UNSPECIFIED_IN_SOURCE',
        source_column TEXT,
        source_cell_type TEXT,
        source_name TEXT NOT NULL,
        source_sheet TEXT,
        source_row INTEGER,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (
            station_entity_id,
            year,
            quarter,
            source_name
        )
    )
    """,
    """
    ALTER TABLE fact_hydropower_generation_quarterly
    ADD COLUMN IF NOT EXISTS
        generation_value_raw TEXT
    """,
    """
    ALTER TABLE fact_hydropower_generation_quarterly
    ADD COLUMN IF NOT EXISTS
        generation_unit TEXT
    """,
    """
    ALTER TABLE fact_hydropower_generation_quarterly
    ADD COLUMN IF NOT EXISTS
        unit_status TEXT
        NOT NULL DEFAULT 'UNSPECIFIED_IN_SOURCE'
    """,
    """
    ALTER TABLE fact_hydropower_generation_quarterly
    ADD COLUMN IF NOT EXISTS
        source_column TEXT
    """,
    """
    ALTER TABLE fact_hydropower_generation_quarterly
    ADD COLUMN IF NOT EXISTS
        source_cell_type TEXT
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_hpp_generation_period
        ON fact_hydropower_generation_quarterly(
            year,
            quarter
        )
    """,
    """
    CREATE OR REPLACE VIEW vw_hydro_registry_directory AS
    SELECT
        e.canonical_name AS station_name,
        c.station_entity_id,
        c.bin,
        org.canonical_name AS organization_name,
        c.organization_entity_id,
        c.phones,
        c.phone_parse_warnings,
        c.emails,
        c.administrative_address,
        c.postal_address,
        c.region_name,
        c.district_name,
        f.capacity_mw,
        f.latitude,
        f.longitude,
        f.facility_status,
        c.source_row
    FROM dim_hydro_registry_contact c
    JOIN dim_entity e
      ON e.entity_id = c.station_entity_id
    LEFT JOIN dim_entity org
      ON org.entity_id = c.organization_entity_id
    LEFT JOIN dim_energy_facility f
      ON f.entity_id = c.station_entity_id
    """,
    """
    CREATE OR REPLACE VIEW vw_hydropower_generation_registry AS
    SELECT
        e.canonical_name AS station_name,
        g.station_entity_id,
        g.year,
        g.quarter,
        g.generation_value,
        g.generation_value_raw,
        g.generation_unit,
        g.unit_status,
        g.source_column,
        g.source_cell_type,
        g.source_row,
        g.source_name
    FROM fact_hydropower_generation_quarterly g
    JOIN dim_entity e
      ON e.entity_id = g.station_entity_id
    WHERE g.year BETWEEN EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER - 2
                     AND EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER
    """,

    """
    CREATE TABLE IF NOT EXISTS fact_hydropower_workforce (
        station_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id) ON DELETE CASCADE,
        female_jobs INTEGER,
        male_jobs INTEGER,
        total_jobs INTEGER,
        female_jobs_raw TEXT,
        male_jobs_raw TEXT,
        total_jobs_derivation TEXT,
        source_name TEXT NOT NULL,
        source_sheet TEXT,
        source_row INTEGER,
        quality_flags JSONB NOT NULL DEFAULT '[]'::jsonb,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (station_entity_id, source_name),
        CHECK (female_jobs IS NULL OR female_jobs >= 0),
        CHECK (male_jobs IS NULL OR male_jobs >= 0),
        CHECK (total_jobs IS NULL OR total_jobs >= 0)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_hpp_workforce_source
        ON fact_hydropower_workforce(source_name)
    """,
    """
    CREATE TABLE IF NOT EXISTS fact_hydropower_tariff (
        station_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id) ON DELETE CASCADE,
        tariff_value DOUBLE PRECISION,
        tariff_value_raw TEXT,
        tariff_unit TEXT,
        unit_status TEXT NOT NULL DEFAULT 'UNSPECIFIED_IN_SOURCE',
        source_column TEXT,
        source_name TEXT NOT NULL,
        source_sheet TEXT,
        source_row INTEGER,
        quality_flags JSONB NOT NULL DEFAULT '[]'::jsonb,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (station_entity_id, source_name)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_hpp_tariff_source
        ON fact_hydropower_tariff(source_name)
    """,
    """
    CREATE OR REPLACE VIEW vw_hydropower_workforce_registry AS
    SELECT e.canonical_name AS station_name,
           w.station_entity_id,
           w.female_jobs,
           w.male_jobs,
           w.total_jobs,
           w.total_jobs_derivation,
           w.quality_flags,
           w.source_row,
           w.source_name
    FROM fact_hydropower_workforce w
    JOIN dim_entity e ON e.entity_id = w.station_entity_id
    """,
    """
    CREATE OR REPLACE VIEW vw_hydropower_tariff_registry AS
    SELECT e.canonical_name AS station_name,
           t.station_entity_id,
           t.tariff_value,
           t.tariff_value_raw,
           t.tariff_unit,
           t.unit_status,
           t.quality_flags,
           t.source_row,
           t.source_name
    FROM fact_hydropower_tariff t
    JOIN dim_entity e ON e.entity_id = t.station_entity_id
    """,
]


def _json(value) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        default=str,
    )


def ensure_schema(
    config: DWHConfig | None = None,
) -> None:
    config = (
        config
        or DWHConfig.from_env()
    )

    with connect(config) as conn:
        with conn.cursor() as cur:
            # PostgreSQL CREATE OR REPLACE VIEW cannot change the
            # positional column names of an existing view. V14.5P.3
            # intentionally added station_entity_id and other columns,
            # so the old P/P.2 view must be dropped and recreated.
            #
            # These are projection-only views; dropping them does not
            # delete any underlying data.
            cur.execute(
                """
                DROP VIEW IF EXISTS
                    vw_hydro_registry_directory
                """
            )
            cur.execute(
                """
                DROP VIEW IF EXISTS
                    vw_hydropower_generation_registry
                """
            )

            for statement in SCHEMA:
                cur.execute(statement)

        conn.commit()

def _table_exists(
    cur,
    name: str,
) -> bool:
    cur.execute(
        "SELECT to_regclass(%s)",
        (f"public.{name}",),
    )
    return (
        cur.fetchone()[0]
        is not None
    )


def _delete_for_ids(
    cur,
    table: str,
    clause: str,
    ids: list[str],
) -> int:
    if not ids:
        return 0

    if not _table_exists(
        cur,
        table,
    ):
        return 0

    cur.execute(
        f"DELETE FROM {table} WHERE {clause}",
        (ids,),
    )

    return (
        cur.rowcount
        if cur.rowcount is not None
        else 0
    )


def _purge_hydro_registry_projection_v14_5r_base(
    config: DWHConfig | None = None,
) -> dict:
    """
    Remove the previous V14.5P/P.2 DWH projection using the contact
    table as the authoritative list of source-created station/org IDs.

    We intentionally do not delete dim_entity rows directly: stale orphan
    dimension rows are harmless, while deleting them could violate unknown
    dependencies in older repository revisions.
    """
    config = (
        config
        or DWHConfig.from_env()
    )

    ensure_schema(config)

    stats = {}

    with connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    station_entity_id,
                    organization_entity_id
                FROM dim_hydro_registry_contact
                WHERE source_name = %s
                """,
                (SOURCE_NAME,),
            )

            rows = cur.fetchall()

            station_ids = sorted({
                row[0]
                for row in rows
                if row[0]
            })

            organization_ids = sorted({
                row[1]
                for row in rows
                if row[1]
            })

            all_ids = sorted(
                set(
                    station_ids
                    + organization_ids
                )
            )

            cur.execute(
                """
                DELETE FROM fact_hydropower_generation_quarterly
                WHERE source_name = %s
                """,
                (SOURCE_NAME,),
            )
            stats["generation_deleted"] = (
                cur.rowcount or 0
            )

            cur.execute(
                """
                DELETE FROM dim_hydro_registry_contact
                WHERE source_name = %s
                """,
                (SOURCE_NAME,),
            )
            stats["contacts_deleted"] = (
                cur.rowcount or 0
            )

            if station_ids:
                if _table_exists(
                    cur,
                    "dim_energy_unit",
                ):
                    cur.execute(
                        """
                        DELETE FROM dim_energy_unit
                        WHERE entity_id = ANY(%s)
                           OR facility_entity_id = ANY(%s)
                        """,
                        (
                            station_ids,
                            station_ids,
                        ),
                    )
                    stats[
                        "energy_units_deleted"
                    ] = (
                        cur.rowcount or 0
                    )

                if _table_exists(
                    cur,
                    "dim_energy_facility",
                ):
                    cur.execute(
                        """
                        DELETE FROM dim_energy_facility
                        WHERE entity_id = ANY(%s)
                        """,
                        (station_ids,),
                    )
                    stats[
                        "energy_facilities_deleted"
                    ] = (
                        cur.rowcount or 0
                    )

            if all_ids:
                if _table_exists(
                    cur,
                    "bridge_energy_relation",
                ):
                    cur.execute(
                        """
                        DELETE FROM bridge_energy_relation
                        WHERE subject_entity_id = ANY(%s)
                           OR object_entity_id = ANY(%s)
                        """,
                        (
                            all_ids,
                            all_ids,
                        ),
                    )
                    stats[
                        "energy_relations_deleted"
                    ] = (
                        cur.rowcount or 0
                    )

                if _table_exists(
                    cur,
                    "bridge_hydro_scope_entity",
                ):
                    cur.execute(
                        """
                        DELETE FROM bridge_hydro_scope_entity
                        WHERE entity_id = ANY(%s)
                        """,
                        (all_ids,),
                    )
                    stats[
                        "scope_bridge_deleted"
                    ] = (
                        cur.rowcount or 0
                    )

            stats[
                "station_ids"
            ] = len(station_ids)
            stats[
                "organization_ids"
            ] = len(
                organization_ids
            )

        conn.commit()

    return stats


def purge_hydro_registry_projection(config: DWHConfig | None = None) -> dict:
    config = config or DWHConfig.from_env()
    stats = _purge_hydro_registry_projection_v14_5r_base(config)
    ensure_schema(config)
    with connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM fact_hydropower_workforce WHERE source_name = %s", (SOURCE_NAME,))
            stats["workforce_deleted"] = cur.rowcount or 0
            cur.execute("DELETE FROM fact_hydropower_tariff WHERE source_name = %s", (SOURCE_NAME,))
            stats["tariff_deleted"] = cur.rowcount or 0
        conn.commit()
    return stats

def _sync_hydro_registry_v14_5r_base(
    records: list[dict],
    config: DWHConfig | None = None,
) -> dict:
    config = (
        config
        or DWHConfig.from_env()
    )

    ensure_schema(config)

    contacts = 0
    generation = 0

    with connect(config) as conn:
        with conn.cursor() as cur:
            for record in records:
                raw = record.get(
                    "raw_row"
                ) or {}

                cur.execute(
                    """
                    INSERT INTO dim_hydro_registry_contact (
                        station_entity_id,
                        organization_entity_id,
                        bin,
                        phones,
                        phone_parse_warnings,
                        emails,
                        administrative_address,
                        postal_address,
                        region_name,
                        district_name,
                        raw_contact_text,
                        raw_email_text,
                        source_name,
                        source_sheet,
                        source_row,
                        metadata,
                        updated_at
                    )
                    VALUES (
                        %s,%s,%s,
                        %s::jsonb,%s::jsonb,%s::jsonb,
                        %s,%s,%s,%s,%s,%s,
                        %s,'ВИЭ+',%s,
                        %s::jsonb,
                        NOW()
                    )
                    ON CONFLICT (station_entity_id)
                    DO UPDATE SET
                        organization_entity_id =
                            EXCLUDED.organization_entity_id,
                        bin =
                            EXCLUDED.bin,
                        phones =
                            EXCLUDED.phones,
                        phone_parse_warnings =
                            EXCLUDED.phone_parse_warnings,
                        emails =
                            EXCLUDED.emails,
                        administrative_address =
                            EXCLUDED.administrative_address,
                        postal_address =
                            EXCLUDED.postal_address,
                        region_name =
                            EXCLUDED.region_name,
                        district_name =
                            EXCLUDED.district_name,
                        raw_contact_text =
                            EXCLUDED.raw_contact_text,
                        raw_email_text =
                            EXCLUDED.raw_email_text,
                        source_row =
                            EXCLUDED.source_row,
                        metadata =
                            EXCLUDED.metadata,
                        updated_at =
                            NOW()
                    """,
                    (
                        record[
                            "station_entity_id"
                        ],
                        record[
                            "organization_entity_id"
                        ],
                        record.get(
                            "bin"
                        ),
                        _json(
                            record.get(
                                "phones"
                            )
                            or []
                        ),
                        _json(
                            record.get(
                                "phone_parse_warnings"
                            )
                            or []
                        ),
                        _json(
                            record.get(
                                "emails"
                            )
                            or []
                        ),
                        record.get(
                            "administrative_address"
                        ),
                        None,
                        record.get(
                            "region"
                        ),
                        record.get(
                            "district"
                        ),
                        raw.get(
                            "Контакты"
                        ),
                        raw.get(
                            "Email"
                        ),
                        SOURCE_NAME,
                        record.get(
                            "source_row"
                        ),
                        _json({
                            "station_name_quality":
                                record.get(
                                    "station_name_quality"
                                ),
                            "coordinate_quality":
                                record.get(
                                    "coordinate_quality"
                                ),
                        }),
                    ),
                )

                contacts += 1

                generation_cells = (
                    record.get(
                        "generation_cells"
                    )
                    or []
                )

                for cell in generation_cells:
                    if (
                        cell.get(
                            "generation_value"
                        )
                        is None
                    ):
                        continue

                    cur.execute(
                        """
                        INSERT INTO fact_hydropower_generation_quarterly (
                            station_entity_id,
                            year,
                            quarter,
                            generation_value,
                            generation_value_raw,
                            generation_unit,
                            unit_status,
                            source_column,
                            source_cell_type,
                            source_name,
                            source_sheet,
                            source_row,
                            metadata,
                            updated_at
                        )
                        VALUES (
                            %s,%s,%s,%s,%s,%s,%s,%s,%s,
                            %s,'ВИЭ+',%s,
                            %s::jsonb,
                            NOW()
                        )
                        ON CONFLICT (
                            station_entity_id,
                            year,
                            quarter,
                            source_name
                        )
                        DO UPDATE SET
                            generation_value =
                                EXCLUDED.generation_value,
                            generation_value_raw =
                                EXCLUDED.generation_value_raw,
                            generation_unit =
                                EXCLUDED.generation_unit,
                            unit_status =
                                EXCLUDED.unit_status,
                            source_column =
                                EXCLUDED.source_column,
                            source_cell_type =
                                EXCLUDED.source_cell_type,
                            source_row =
                                EXCLUDED.source_row,
                            metadata =
                                EXCLUDED.metadata,
                            updated_at =
                                NOW()
                        """,
                        (
                            record[
                                "station_entity_id"
                            ],
                            cell[
                                "year"
                            ],
                            cell[
                                "quarter"
                            ],
                            cell[
                                "generation_value"
                            ],
                            cell[
                                "generation_value_raw"
                            ],
                            cell[
                                "generation_unit"
                            ],
                            cell[
                                "unit_status"
                            ],
                            cell[
                                "source_column"
                            ],
                            cell[
                                "source_cell_type"
                            ],
                            SOURCE_NAME,
                            record.get(
                                "source_row"
                            ),
                            _json({
                                "unit_note":
                                    (
                                        "Workbook generation column "
                                        "header does not specify a unit; "
                                        "numeric value is preserved "
                                        "without conversion."
                                    )
                            }),
                        ),
                    )

                    generation += 1

        conn.commit()

    return {
        "contact_records":
            contacts,
        "generation_records":
            generation,
    }


# V14_5R_REGISTRY_METRICS
def sync_hydro_registry_metrics(records: list[dict], config: DWHConfig | None = None) -> dict:
    config = config or DWHConfig.from_env()
    ensure_schema(config)
    workforce_records = 0
    tariff_records = 0

    with connect(config) as conn:
        with conn.cursor() as cur:
            for record in records:
                workforce = record.get("workforce") or {}
                if workforce.get("source_has_workforce"):
                    cur.execute(
                        """
                        INSERT INTO fact_hydropower_workforce (
                            station_entity_id, female_jobs, male_jobs, total_jobs,
                            female_jobs_raw, male_jobs_raw, total_jobs_derivation,
                            source_name, source_sheet, source_row, quality_flags, metadata, updated_at
                        ) VALUES (
                            %s,%s,%s,%s,%s,%s,%s,%s,'ВИЭ+',%s,%s::jsonb,%s::jsonb,NOW()
                        )
                        ON CONFLICT (station_entity_id, source_name)
                        DO UPDATE SET
                            female_jobs=EXCLUDED.female_jobs,
                            male_jobs=EXCLUDED.male_jobs,
                            total_jobs=EXCLUDED.total_jobs,
                            female_jobs_raw=EXCLUDED.female_jobs_raw,
                            male_jobs_raw=EXCLUDED.male_jobs_raw,
                            total_jobs_derivation=EXCLUDED.total_jobs_derivation,
                            source_sheet=EXCLUDED.source_sheet,
                            source_row=EXCLUDED.source_row,
                            quality_flags=EXCLUDED.quality_flags,
                            metadata=EXCLUDED.metadata,
                            updated_at=NOW()
                        """,
                        (
                            record["station_entity_id"],
                            workforce.get("female_jobs"),
                            workforce.get("male_jobs"),
                            workforce.get("total_jobs"),
                            workforce.get("female_jobs_raw"),
                            workforce.get("male_jobs_raw"),
                            workforce.get("total_jobs_derivation"),
                            SOURCE_NAME,
                            record.get("source_row"),
                            _json(workforce.get("quality_flags") or []),
                            _json({
                                "total_jobs_is_derived": workforce.get("total_jobs") is not None,
                                "formula": "female_jobs + male_jobs" if workforce.get("total_jobs") is not None else None,
                                "semantic_status": "SOURCE_WORKPLACES_NOT_VERIFIED_EMPLOYEE_HEADCOUNT",
                                "source_columns": {
                                    "female": "Женские рабочие места",
                                    "male": "Мужские рабочие места",
                                },
                            }),
                        ),
                    )
                    workforce_records += 1

                tariff = record.get("tariff") or {}
                if tariff.get("tariff_value_raw") is not None:
                    cur.execute(
                        """
                        INSERT INTO fact_hydropower_tariff (
                            station_entity_id, tariff_value, tariff_value_raw, tariff_unit,
                            unit_status, source_column, source_name, source_sheet, source_row,
                            quality_flags, metadata, updated_at
                        ) VALUES (
                            %s,%s,%s,%s,%s,%s,%s,'ВИЭ+',%s,%s::jsonb,%s::jsonb,NOW()
                        )
                        ON CONFLICT (station_entity_id, source_name)
                        DO UPDATE SET
                            tariff_value=EXCLUDED.tariff_value,
                            tariff_value_raw=EXCLUDED.tariff_value_raw,
                            tariff_unit=EXCLUDED.tariff_unit,
                            unit_status=EXCLUDED.unit_status,
                            source_column=EXCLUDED.source_column,
                            source_sheet=EXCLUDED.source_sheet,
                            source_row=EXCLUDED.source_row,
                            quality_flags=EXCLUDED.quality_flags,
                            metadata=EXCLUDED.metadata,
                            updated_at=NOW()
                        """,
                        (
                            record["station_entity_id"],
                            tariff.get("tariff_value"),
                            tariff.get("tariff_value_raw"),
                            tariff.get("tariff_unit"),
                            tariff.get("unit_status"),
                            tariff.get("source_column"),
                            SOURCE_NAME,
                            record.get("source_row"),
                            _json(tariff.get("quality_flags") or []),
                            _json({"unit_note": "Source header does not specify tariff currency/unit; value preserved without interpretation.", "market_context_unit": "KZT/kWh", "market_context_status": "EXTERNAL_OFFICIAL_MARKET_CONTEXT_NOT_SOURCE_HEADER"}),
                        ),
                    )
                    tariff_records += 1
        conn.commit()

    return {"workforce_records": workforce_records, "tariff_records": tariff_records}


def sync_hydro_registry(records: list[dict], config: DWHConfig | None = None) -> dict:
    base = _sync_hydro_registry_v14_5r_base(records, config)
    extra = sync_hydro_registry_metrics(records, config)
    return {**base, **extra}

def main() -> None:
    config = DWHConfig.from_env()
    ensure_schema(config)

    with connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM dim_hydro_registry_contact
                WHERE source_name = %s
                """,
                (SOURCE_NAME,),
            )
            contacts = int(
                cur.fetchone()[0]
            )

            cur.execute(
                """
                SELECT COUNT(*)
                FROM fact_hydropower_generation_quarterly
                WHERE source_name = %s
                """,
                (SOURCE_NAME,),
            )
            generation = int(
                cur.fetchone()[0]
            )

    print(
        f"hydro_registry_contacts: {contacts}"
    )
    print(
        f"hydro_generation_quarters: {generation}"
    )


if __name__ == "__main__":
    main()
