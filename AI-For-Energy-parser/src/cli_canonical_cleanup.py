from __future__ import annotations

from rich.console import Console
from rich.table import Table

from src.canonical.entity_registry import EntityRegistry

console = Console()


def cleanup_entities(
    *,
    source_name: str | None = None,
):
    registry = EntityRegistry()

    stats = registry.cleanup_existing(
        source_name=source_name
    )

    registry.save()

    table = Table(
        title="Canonical entity cleanup"
    )
    table.add_column("Property")
    table.add_column("Value")

    for key, value in stats.items():
        table.add_row(
            str(key),
            str(value),
        )

    console.print(table)
