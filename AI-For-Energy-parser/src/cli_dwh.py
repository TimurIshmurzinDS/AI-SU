from __future__ import annotations

from rich.console import Console
from rich.table import Table

from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.doctor import DWHDoctor
from src.dwh.service import DWHService


console = Console()


def doctor():
    result = (
        DWHDoctor()
        .run()
    )

    table = Table(
        title="DWH doctor"
    )

    table.add_column(
        "Property"
    )
    table.add_column(
        "Value"
    )

    rows = {
        "ready":
        result.ready,

        "database":
        result.database_url_safe,

        "database_name":
        result.database_name,

        "server_version":
        result.server_version,

        "warnings":
        "; ".join(
            result.warnings
        ),
    }

    for key, value in (
        rows.items()
    ):
        table.add_row(
            str(key),
            str(
                value
                if value
                is not None
                else ""
            ),
        )

    console.print(
        table
    )


def init_schema():
    service = (
        DWHService()
    )

    service.init_schema()

    console.print(
        "[green]DWH schema initialized.[/green]"
    )


def load(
    *,
    source: str | None = None,
    asset: str | None = None,
):
    service = (
        DWHService()
    )

    if asset:
        results = [
            service.load_asset(
                asset
            )
        ]

    elif source:
        results = (
            service.load_source(
                source
            )
        )

    else:
        raise ValueError(
            "Provide source or asset."
        )

    table = Table(
        title="DWH load"
    )

    for column in [
        "Status",
        "Source",
        "Canonical",
        "Facts",
        "Entities",
        "Provenance",
        "Asset",
        "Message",
    ]:
        table.add_column(
            column
        )

    for item in results:
        table.add_row(
            item.status,
            item.source_name,
            str(
                item
                .canonical_facts
            ),
            str(
                item
                .loaded_facts
            ),
            str(
                item
                .loaded_entities
            ),
            str(
                item
                .loaded_provenance
            ),
            item.asset_id,
            item.message,
        )

    console.print(
        table
    )


def stats():
    config = (
        DWHConfig.from_env()
    )

    queries = {
        "sources":
        "SELECT COUNT(*) FROM dim_source",

        "documents":
        "SELECT COUNT(*) FROM dim_document",

        "regions":
        "SELECT COUNT(*) FROM dim_region",

        "entities":
        "SELECT COUNT(*) FROM dim_entity",

        "aliases":
        "SELECT COUNT(*) FROM bridge_entity_alias",

        "parameters":
        "SELECT COUNT(*) FROM dim_parameter",

        "observations":
        "SELECT COUNT(*) FROM fact_observation",

        "provenance":
        "SELECT COUNT(*) FROM fact_provenance",
    }

    values = {}

    with connect(
        config
    ) as conn:
        with conn.cursor() as cur:
            for key, query in (
                queries.items()
            ):
                cur.execute(
                    query
                )

                row = (
                    cur.fetchone()
                )

                values[
                    key
                ] = (
                    row[0]
                    if row
                    else 0
                )

    table = Table(
        title="DWH stats"
    )

    table.add_column(
        "Table / concept"
    )

    table.add_column(
        "Rows"
    )

    for key, value in (
        values.items()
    ):
        table.add_row(
            key,
            str(value),
        )

    console.print(
        table
    )


def inspect_observations(
    *,
    limit: int = 50,
):
    with connect(
        DWHConfig.from_env()
    ) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    f.canonical_fact_id,
                    e.canonical_name,
                    e.entity_type,
                    p.domain,
                    p.parameter_name,
                    f.value_numeric,
                    f.value_text,
                    f.unit,
                    f.observation_date,
                    r.region_name,
                    (
                        SELECT COUNT(*)
                        FROM fact_provenance fp
                        WHERE fp.canonical_fact_id =
                            f.canonical_fact_id
                    ) AS provenance_count
                FROM fact_observation f
                JOIN dim_entity e
                    ON e.entity_id = f.entity_id
                JOIN dim_parameter p
                    ON p.parameter_id = f.parameter_id
                LEFT JOIN dim_region r
                    ON r.region_id = f.region_id
                ORDER BY
                    f.observation_date DESC NULLS LAST,
                    e.canonical_name,
                    p.parameter_name
                LIMIT %s
                """,
                (
                    limit,
                ),
            )

            rows = (
                cur.fetchall()
            )

    table = Table(
        title="DWH observations"
    )

    for column in [
        "Fact",
        "Entity",
        "Type",
        "Domain",
        "Parameter",
        "Value",
        "Unit",
        "Date",
        "Region",
        "Prov.",
    ]:
        table.add_column(
            column
        )

    for row in rows:
        value = (
            row[5]
            if row[5]
            is not None
            else row[6]
        )

        table.add_row(
            str(row[0]),
            str(row[1]),
            str(row[2]),
            str(row[3]),
            str(row[4]),
            str(value),
            str(
                row[7]
                or ""
            ),
            str(
                row[8]
                or ""
            ),
            str(
                row[9]
                or ""
            ),
            str(row[10]),
        )

    console.print(
        table
    )
