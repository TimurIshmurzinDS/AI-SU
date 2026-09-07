from __future__ import annotations

from collections import Counter

from rich.console import Console
from rich.table import Table

from src.canonical.entity_registry import EntityRegistry
from src.canonical.service import CanonicalizationService
from src.canonical.store import CanonicalStore


console = Console()


def build_asset(asset_id: str):
    facts, outputs, stats = (
        CanonicalizationService()
        .build_asset(asset_id)
    )

    table = Table(title="Canonical build summary")
    table.add_column("Property")
    table.add_column("Value")

    rows = {
        "asset": asset_id,
        "canonical_facts": len(facts),
        "created_entities":
            stats["created_entities"],
        "reused_entities":
            stats["reused_entities"],
        "skipped": stats["skipped"],
        "output": str(outputs[0]),
    }

    for key, value in rows.items():
        table.add_row(str(key), str(value))

    console.print(table)


def build_source(source_name: str):
    results = (
        CanonicalizationService()
        .build_source(source_name)
    )

    table = Table(title="Canonical fact build")

    for column in [
        "Status",
        "Region",
        "Date",
        "Facts",
        "New entities",
        "Reused",
        "Domains",
        "Asset",
    ]:
        table.add_column(column)

    for item in results:
        table.add_row(
            item["status"],
            item["region"],
            item["date"],
            str(item["facts"]),
            str(item["entities_created"]),
            str(item["entities_reused"]),
            str(item["domains"]),
            item["asset_id"],
        )

    console.print(table)


def inspect_entities(*, limit: int = 50):
    entities = EntityRegistry().all()

    table = Table(title="Canonical entities")

    for column in [
        "Entity ID",
        "Type",
        "Canonical name",
        "Region",
        "Aliases",
        "Sources",
        "Status",
    ]:
        table.add_column(column)

    for entity in entities[:limit]:
        table.add_row(
            entity.entity_id,
            entity.entity_type,
            entity.canonical_name,
            str(entity.region or ""),
            str(len(entity.aliases)),
            str(len(entity.source_refs)),
            entity.status,
        )

    console.print(table)


def inspect_facts(asset_id: str, *, limit: int = 50):
    facts = CanonicalStore().load_asset(asset_id)

    domains = Counter(
        fact.domain
        for fact in facts
    )

    console.print(
        f"\n[bold]Domains:[/bold] {dict(domains)}"
        f"\n[bold]Facts:[/bold] {len(facts)}\n"
    )

    table = Table(title="Canonical facts")

    for column in [
        "Fact ID",
        "Entity ID",
        "Domain",
        "Parameter",
        "Value",
        "Unit",
        "Date",
        "Region",
        "Sources",
    ]:
        table.add_column(column)

    for fact in facts[:limit]:
        table.add_row(
            fact.canonical_fact_id,
            fact.entity_id,
            fact.domain,
            fact.parameter,
            str(fact.value),
            str(fact.unit or ""),
            str(fact.observation_date or ""),
            str(fact.region or ""),
            str(len(fact.sources)),
        )

    console.print(table)
