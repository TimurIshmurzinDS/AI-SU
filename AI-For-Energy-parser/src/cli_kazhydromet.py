import typer
from rich.console import Console
from rich.table import Table

from src.domain.kazhydromet.service import (
    KazhydrometDomainService,
)


console = Console()


def process_one_asset(
    asset_id: str,
):
    service = (
        KazhydrometDomainService()
    )

    result, outputs = (
        service.process_asset(
            asset_id
        )
    )

    console.print(
        "\n[bold green]"
        "Kazhydromet domain extraction completed"
        "[/bold green]\n"
    )

    summary = Table(
        title="Hydrology extraction"
    )

    summary.add_column(
        "Property"
    )

    summary.add_column(
        "Value"
    )

    values = {
        "asset_id":
        result.asset_id,

        "date":
        result.publication_date,

        "region":
        result.region,

        "hydrology_rows":
        len(result.hydrology),

        "reservoir_rows":
        len(result.reservoirs),

        "warnings":
        result.warnings,

        "manifest":
        outputs["manifest"],
    }

    for key, value in (
        values.items()
    ):
        summary.add_row(
            str(key),
            str(value),
        )

    console.print(summary)

    if result.hydrology:
        table = Table(
            title="Hydrology preview"
        )

        for column in [
            "Station",
            "Level cm",
            "Δ cm",
            "Q m3/s",
            "Flags",
        ]:
            table.add_column(
                column
            )

        for item in (
            result.hydrology[:12]
        ):
            table.add_row(
                item.station_name,
                str(
                    item.water_level_cm
                ),
                str(
                    item
                    .water_level_change_cm
                ),
                str(
                    item.discharge_m3_s
                ),
                ",".join(
                    item.quality_flags
                ),
            )

        console.print(table)

    if result.reservoirs:
        table = Table(
            title="Reservoir preview"
        )

        for column in [
            "Reservoir",
            "Level m",
            "Volume mln m3",
            "Inflow",
            "Release",
        ]:
            table.add_column(
                column
            )

        for item in (
            result.reservoirs[:12]
        ):
            table.add_row(
                item.reservoir_name,
                str(
                    item.actual_level_m
                ),
                str(
                    item
                    .actual_volume_mln_m3
                ),
                str(
                    item.inflow_m3_s
                ),
                str(
                    item.release_m3_s
                ),
            )

        console.print(table)


def process_all_assets():
    service = (
        KazhydrometDomainService()
    )

    results = (
        service.process_all()
    )

    table = Table(
        title=(
            "Kazhydromet Silver build"
        )
    )

    for column in [
        "Status",
        "Region",
        "Date",
        "Hydrology",
        "Reservoirs",
        "Asset",
        "Warnings",
    ]:
        table.add_column(column)

    for item in results:
        table.add_row(
            item["status"],
            item["region"],
            item["date"],
            str(
                item[
                    "hydrology_rows"
                ]
            ),
            str(
                item[
                    "reservoir_rows"
                ]
            ),
            item["asset_id"],
            item["warnings"],
        )

    console.print(table)
