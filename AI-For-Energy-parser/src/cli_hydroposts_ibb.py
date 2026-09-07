from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from src.dwh.hydroposts_ibb import HydroPostsIBBImporter


console = Console()


def _print_stats(title: str, stats: dict) -> None:
    table = Table(title=title)
    table.add_column("Property")
    table.add_column("Value")
    for key, value in stats.items():
        if key == "assets":
            continue
        table.add_row(str(key), str(value))
    console.print(table)

    assets = stats.get("assets") or {}
    if assets:
        asset_table = Table(title="HydroPosts IBB source assets")
        asset_table.add_column("Dataset")
        asset_table.add_column("Asset")
        for key, value in assets.items():
            asset_table.add_row(str(key), str(value))
        console.print(asset_table)


def register_hydroposts_ibb_commands(app: typer.Typer) -> None:
    @app.command("inspect-hydroposts-ibb")
    def inspect_hydroposts_ibb(
        path: Path = typer.Option(
            Path("HydroPosts_IBB.zip"),
            "--path",
            help="Path to HydroPosts_IBB.zip or extracted directory.",
        ),
    ):
        stats = HydroPostsIBBImporter().preview(path)
        _print_stats("HydroPosts IBB preview", stats)

    @app.command("import-hydroposts-ibb")
    def import_hydroposts_ibb(
        path: Path = typer.Option(
            Path("HydroPosts_IBB.zip"),
            "--path",
            help="Path to HydroPosts_IBB.zip or extracted directory.",
        ),
    ):
        stats = HydroPostsIBBImporter().import_bundle(path)
        _print_stats("HydroPosts IBB DWH import", stats)
        console.print(
            "\nCanonical hydrological_station entities were also updated. "
            "Run graph-build / graph-load to publish coordinates to GraphDB."
        )
