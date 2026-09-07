from __future__ import annotations

from rich.console import Console
from rich.table import Table

from src.web_semantics.registry import WebSemanticAdapterRegistry
from src.web_semantics.service import WebSemanticPreviewService
from src.web_semantics.consistency import unresolved_fact_subjects


console = Console()


def adapters():
    table = Table(
        title="Web semantic adapters"
    )

    table.add_column(
        "Name"
    )

    table.add_column(
        "Priority"
    )

    for adapter in (
        WebSemanticAdapterRegistry()
        .all()
    ):
        table.add_row(
            adapter.name,
            str(
                adapter.priority
            ),
        )

    console.print(
        table
    )


def preview(
    source: str,
):
    adapter, result, path = (
        WebSemanticPreviewService()
        .preview(
            source
        )
    )

    summary = Table(
        title="Web semantic preview"
    )

    summary.add_column(
        "Property"
    )

    summary.add_column(
        "Value"
    )

    values = {
        "source":
        result.source_name,

        "adapter":
        adapter.name,

        "url":
        result.source_url,

        "entities":
        len(
            result.entities
        ),

        "facts":
        len(
            result.facts
        ),

        "relations":
        len(
            result.relations
        ),

        "warnings":
        len(
            result.warnings
        ),

        "unresolved_subjects":
        len(
            unresolved_fact_subjects(
                result
            )
        ),

        "saved":
        str(
            path
        ),
    }

    for key, value in (
        values.items()
    ):
        summary.add_row(
            str(
                key
            ),
            str(
                value
            ),
        )

    console.print(
        summary
    )

    if result.entities:
        table = Table(
            title="Entity candidates"
        )

        table.add_column(
            "Type"
        )

        table.add_column(
            "Name"
        )

        table.add_column(
            "Confidence"
        )

        for item in (
            result.entities
        ):
            table.add_row(
                item.entity_type,
                item.canonical_name,
                f"{item.confidence:.2f}",
            )

        console.print(
            table
        )

    if result.facts:
        table = Table(
            title="Fact candidates"
        )

        for column in [
            "Subject",
            "Parameter",
            "Value",
            "Unit",
            "Date/Year",
            "Comparator",
            "Confidence",
        ]:
            table.add_column(
                column
            )

        for item in (
            result.facts
        ):
            value = (
                item.value
                if item.value
                is not None
                else (
                    item.value_text
                    or ""
                )
            )

            period = (
                str(
                    item.observed_date
                )
                if item.observed_date
                else (
                    str(
                        item.period_year
                    )
                    if item.period_year
                    else ""
                )
            )

            table.add_row(
                item.subject_name,
                item.parameter,
                str(
                    value
                ),
                str(
                    item.unit
                    or ""
                ),
                period,
                str(
                    item.comparator
                    or ""
                ),
                f"{item.confidence:.2f}",
            )

        console.print(
            table
        )

    if result.relations:
        table = Table(
            title="Relation candidates"
        )

        table.add_column(
            "Subject"
        )

        table.add_column(
            "Predicate"
        )

        table.add_column(
            "Object"
        )

        for item in (
            result.relations
        ):
            table.add_row(
                item.subject_name,
                item.predicate,
                item.object_name,
            )

        console.print(
            table
        )

    if result.warnings:
        console.print(
            "\n[bold yellow]"
            "Warnings"
            "[/bold yellow]"
        )

        for warning in (
            result.warnings
        ):
            console.print(
                "- "
                + warning
            )
