from __future__ import annotations

from datetime import date
from pathlib import Path
import json
import subprocess

import typer
from rich.console import Console
from rich.table import Table

from src.sources.automatic.harvester import AutomaticHarvester
from src.sources.connectors.kazhydromet_water import (
    ECOLOGY_REGIONS,
    KazhydrometWaterConnector,
)
from src.dwh.kazhydromet_national import import_national_publication


console = Console()


def _window_start() -> str:
    return date(date.today().year - 2, 1, 1).isoformat()


def _window_end() -> str:
    return date.today().isoformat()


def _parse_iso_date(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise typer.BadParameter(
            f"Invalid date '{value}'. Use YYYY-MM-DD."
        ) from exc


def _regions(value: str) -> list[str] | None:
    normalized = value.strip().lower()
    if normalized == "all":
        return list(ECOLOGY_REGIONS)
    return [normalized]


def _print_resources(resources) -> None:
    table = Table(title="Kazhydromet water resources")
    table.add_column("Product")
    table.add_column("Region")
    table.add_column("Date")
    table.add_column("Format")
    table.add_column("Label")
    table.add_column("URL")

    for resource in resources:
        table.add_row(
            str(resource.metadata.get("kazhydromet_product") or ""),
            resource.region or "",
            resource.publication_date.isoformat() if resource.publication_date else "",
            resource.suspected_format or "",
            resource.label or "",
            resource.url,
        )
    console.print(table)
    console.print(f"\nFound: {len(resources)}")


def _print_harvest(results: list[dict]) -> None:
    table = Table(title="Kazhydromet water harvest")
    for column in ("Status", "Region", "Date", "Format", "Parser", "Asset", "Error"):
        table.add_column(column)
    for item in results:
        table.add_row(
            str(item.get("status") or ""),
            str(item.get("region") or ""),
            str(item.get("publication_date") or ""),
            str(item.get("format") or ""),
            str(item.get("parser") or ""),
            str(item.get("asset_id") or ""),
            str(item.get("error") or "")[:120],
        )
    console.print(table)


def register_kazhydromet_water_commands(app: typer.Typer) -> None:
    @app.command("harvest-kazhydromet-national")
    def harvest_kazhydromet_national(
        refresh: bool = typer.Option(
            True,
            "--refresh/--no-refresh",
            help="Refresh all national map stations through the official Kazhydromet Shiny application.",
        ),
        publication: Path = typer.Option(
            Path("../backend/resources/kazakhstan-national-hydroposts.geojson"),
            "--publication",
        ),
        load_dwh: bool = typer.Option(True, "--load-dwh/--no-load-dwh"),
    ):
        parser_root = Path(__file__).resolve().parents[1]
        project_root = parser_root.parent
        publication_path = publication if publication.is_absolute() else (parser_root / publication).resolve()
        if refresh:
            script = project_root / "scripts" / "harvest_kazhydromet_national.mjs"
            subprocess.run(
                ["node", str(script), f"--output={publication_path}"],
                cwd=project_root,
                check=True,
            )
        if not publication_path.is_file():
            raise typer.BadParameter(f"National publication not found: {publication_path}")
        result = (
            import_national_publication(publication_path)
            if load_dwh
            else {"publication": str(publication_path), "dwh": "skipped"}
        )
        console.print_json(json.dumps(result, ensure_ascii=False, default=str))

    @app.command("discover-kazhydromet-water")
    def discover_kazhydromet_water(
        product: str = typer.Option(
            "all",
            "--product",
            help="all | ecology | mountain-rivers | enquiry",
        ),
        region: str = typer.Option(
            "all",
            "--region",
            help="all | almaty_jetisu | zhambyl (used by ecology)",
        ),
        start_date: str = typer.Option(_window_start(), "--start-date"),
        end_date: str = typer.Option(_window_end(), "--end-date"),
        limit: int = typer.Option(50, "--limit"),
    ):
        connector = KazhydrometWaterConnector()
        resources = connector.discover(
            product=product,
            regions=_regions(region),
            start_date=_parse_iso_date(start_date),
            end_date=_parse_iso_date(end_date),
            limit=None if limit == 0 else limit,
        )
        _print_resources(resources)

    @app.command("harvest-kazhydromet-water")
    def harvest_kazhydromet_water(
        product: str = typer.Option(
            "ecology",
            "--product",
            help="ecology | mountain-rivers | enquiry | all",
        ),
        region: str = typer.Option("all", "--region"),
        start_date: str = typer.Option(_window_start(), "--start-date"),
        end_date: str = typer.Option(_window_end(), "--end-date"),
        limit: int = typer.Option(3, "--limit"),
        parse: bool = typer.Option(True, "--parse/--no-parse"),
    ):
        connector = KazhydrometWaterConnector()
        resources = connector.discover(
            product=product,
            regions=_regions(region),
            start_date=_parse_iso_date(start_date),
            end_date=_parse_iso_date(end_date),
            limit=None if limit == 0 else limit,
        )
        console.print(f"Discovered {len(resources)} resources. Starting harvest...")
        results = AutomaticHarvester().harvest(resources, parse=parse)
        _print_harvest(results)

    @app.command("probe-kazhydromet-water-sources")
    def probe_kazhydromet_water_sources(
        output_dir: Path = typer.Option(
            Path("storage/discovery/kazhydromet_water"),
            "--output-dir",
        ),
        save_html: bool = typer.Option(True, "--save-html/--no-save-html"),
    ):
        connector = KazhydrometWaterConnector(timeout=20.0)
        report = connector.probe_sources(
            output_dir=output_dir,
            save_html=save_html,
        )

        table = Table(title="Kazhydromet water source probe")
        table.add_column("Status")
        table.add_column("Source")
        table.add_column("HTTP")
        table.add_column("Type")
        table.add_column("Coordinates")
        table.add_column("Final URL")
        table.add_column("Error")

        for item in report["sources"]:
            page = item.get("page") or {}
            table.add_row(
                str(item.get("status") or ""),
                str(item.get("source_key") or ""),
                str(item.get("status_code") or ""),
                str(item.get("content_type") or ""),
                str(len(page.get("coordinate_candidates") or [])),
                str(item.get("final_url") or item.get("url") or ""),
                str(item.get("error") or "")[:100],
            )
        console.print(table)
        console.print(f"\nReport: {report['report_path']}")
