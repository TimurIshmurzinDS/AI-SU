from __future__ import annotations

from pathlib import Path

from rich.console import Console
from rich.table import Table

from src.graph.service import (
    GraphService,
)


console = Console()


def _property_table(
    title: str,
    values: dict,
):
    table = Table(
        title=title
    )

    table.add_column(
        "Property"
    )

    table.add_column(
        "Value"
    )

    for key, value in (
        values.items()
    ):
        table.add_row(
            str(key),
            str(value),
        )

    console.print(
        table
    )


def build():
    result = (
        GraphService()
        .build()
    )

    _property_table(
        "Graph projection build",
        {
            "entities":
            result.entities,

            "relations":
            result.relations,

            "assertions":
            result.assertions,

            "semantic_triples":
            result.semantic_triples,

            "provenance_triples":
            result.provenance_triples,

            "predicates":
            result.predicates,

            "semantic_path":
            result.semantic_path,

            "provenance_path":
            result.provenance_path,
        },
    )


def inspect_local(
    *,
    limit: int = 30,
):
    service = GraphService()
    result = service.build()

    _property_table(
        "Local graph projection",
        {
            "entities":
            result.entities,

            "relations":
            result.relations,

            "assertions":
            result.assertions,

            "semantic_triples":
            result.semantic_triples,

            "provenance_triples":
            result.provenance_triples,

            "predicates":
            result.predicates,
        },
    )

    for label, path in [
        (
            "semantic",
            result.semantic_path,
        ),
        (
            "provenance",
            result.provenance_path,
        ),
    ]:
        console.print(
            f"\n[bold]{label} sample:[/bold]"
        )

        lines = (
            Path(path)
            .read_text(
                encoding="utf-8"
            )
            .splitlines()
        )

        for line in lines[
            :limit
        ]:
            console.print(
                line
            )


def doctor():
    _property_table(
        "GraphDB doctor",
        GraphService().doctor(),
    )


def init():
    _property_table(
        "GraphDB init",
        GraphService()
        .init_repository(),
    )


def load():
    _property_table(
        "GraphDB load",
        GraphService().load(),
    )


def stats():
    _property_table(
        "GraphDB stats",
        GraphService().stats(),
    )


def inspect_db(
    *,
    limit: int = 50,
):
    rows = (
        GraphService()
        .sample_edges(
            limit=limit
        )
    )

    table = Table(
        title="GraphDB semantic edges"
    )

    for column in [
        "Subject",
        "Predicate",
        "Object",
    ]:
        table.add_column(
            column
        )

    for row in rows:
        predicate = (
            row.get(
                "predicate",
                "",
            )
            .rsplit(
                "/",
                1,
            )[
                -1
            ]
        )

        table.add_row(
            row.get(
                "subjectLabel"
            )
            or row.get(
                "subject",
                "",
            ),
            predicate,
            row.get(
                "objectLabel"
            )
            or row.get(
                "object",
                "",
            ),
        )

    console.print(
        table
    )
